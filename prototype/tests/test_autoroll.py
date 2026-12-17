# Offline tests for the SFD Phase 2 emulated auto-roll keeper
# (autoroll.py): watch an open vault, flag due on the +-30%
# trigger or maturity from a booked roll_check, settle on a
# fresh round into the deterministic successor, unwatch a
# lineage (open, due, or stranded settled/rolled) and
# re-watch it fresh, refusals and pre-check outcomes recorded
# without burning rounds, and the journal re-derives on load.
#
# Rounds are built and signed exactly as in test_engine.py
# (attestation_v2.build_round_v2 + oracle.sign_round under the
# tier keys): no signing shortcut bypasses validation. A calm
# selection attests exactly the price named, so trigger prices
# are exact (-30% of 90,000 is 63,000; +30% is 117,000).

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import attestation_v2  # noqa: E402
import autoroll  # noqa: E402
import engine  # noqa: E402
import lifecycle  # noqa: E402
import oracle  # noqa: E402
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
MINT_CENTS = 10_000  # SATUSD 100.00
MATURITY = NOW + lifecycle.MATURITY_SECONDS


def signed(price_cents=BASE, tier="normal", twap_end=NOW, now=NOW,
           ecb_date="2026-12-10"):
    """A calm signed round attesting exactly price_cents."""
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None, price_cents)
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


def make_keeper(vault_id="vault-1"):
    eng = engine.Engine()
    eng.open_vault(vault_id, currency="USD", mint_cents=MINT_CENTS,
                   user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
                   oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    minted = eng.mint(vault_id, signed(twap_end=NOW - 300),
                      stress_fired=False, breaker_active=False,
                      now=NOW)
    assert minted.applied, minted.failures
    keeper = autoroll.AutoRollKeeper(eng)
    keeper.watch(vault_id)
    return keeper


def step(keeper, vault_id, rnd, **overrides):
    kwargs = dict(stress_fired=False, breaker_active=False, now=NOW)
    kwargs.update(overrides)
    return keeper.step(vault_id, rnd, **kwargs)


def flagged_due(keeper, price_cents=63_000 * USD):
    """Step a trigger round; the lineage is flagged due."""
    result = step(keeper, "vault-1",
                  signed(price_cents, twap_end=NOW - 60))
    assert result.action == autoroll.ACTION_DUE_FLAGGED, result
    return result


class AutoRollTest(unittest.TestCase):
    def test_not_due_check_moves_nothing(self):
        keeper = make_keeper()
        before = keeper.engine.vault("vault-1")
        result = step(keeper, "vault-1", signed(twap_end=NOW - 60))
        self.assertEqual(result.action,
                         autoroll.ACTION_CHECKED_NOT_DUE)
        self.assertFalse(result.due)
        self.assertFalse(keeper.is_due("vault-1"))
        self.assertEqual(result.price_cents, BASE)
        self.assertEqual(result.watched_vault_id, "vault-1")
        self.assertIsNone(result.successor_vault_id)
        after = keeper.engine.vault("vault-1")
        self.assertEqual(after["status"], "open")
        self.assertEqual(after["user_sats"], before["user_sats"])
        self.assertEqual(after["hp_sats"], before["hp_sats"])
        self.assertEqual(keeper.engine.supply_cents("USD"),
                         MINT_CENTS)
        self.assertIsNone(keeper.engine.vault("vault-1#r1"))

    def test_trigger_flags_then_fresh_round_rolls_exact(self):
        for price in (63_000 * USD, 117_000 * USD):
            with self.subTest(price=price):
                keeper = make_keeper()
                before = keeper.engine.vault("vault-1")
                flagged = flagged_due(keeper, price)
                self.assertTrue(flagged.due)
                self.assertEqual(flagged.entry["due_reason"],
                                 "trigger")
                # Flagging settles nothing: vault still open.
                self.assertEqual(
                    keeper.engine.vault("vault-1")["status"],
                    "open")
                supply_before = keeper.engine.supply_cents("USD")
                result = step(keeper, "vault-1",
                              signed(price, twap_end=NOW - 120))
                self.assertEqual(result.action,
                                 autoroll.ACTION_ROLLED)
                self.assertEqual(result.watched_vault_id,
                                 "vault-1#r1")
                self.assertEqual(result.successor_vault_id,
                                 "vault-1#r1")
                self.assertEqual(result.generation, 1)
                self.assertFalse(result.due)
                cet = lifecycle.cet_for_price(
                    before["p0_cents"], MINT_CENTS,
                    before["total_sats"], price)
                new_coll = lifecycle.collateral_sats(price,
                                                     MINT_CENTS)
                self.assertEqual(result.user_top_up_sats,
                                 max(0, new_coll - cet["user_sats"]))
                self.assertEqual(result.user_excess_sats,
                                 max(0, cet["user_sats"] - new_coll))
                self.assertEqual(result.hp_top_up_sats,
                                 max(0, new_coll - cet["hp_sats"]))
                self.assertEqual(result.hp_excess_sats,
                                 max(0, cet["hp_sats"] - new_coll))
                self.assertEqual(
                    before["total_sats"] + result.user_top_up_sats
                    + result.hp_top_up_sats,
                    2 * new_coll + result.user_excess_sats
                    + result.hp_excess_sats)
                # Supply unchanged across the auto-roll.
                self.assertEqual(keeper.engine.supply_cents("USD"),
                                 supply_before)
                self.assertEqual(
                    keeper.engine.vault("vault-1")["status"],
                    "rolled")
                successor = keeper.engine.vault("vault-1#r1")
                self.assertEqual(successor["status"], "open")
                self.assertEqual(successor["p0_cents"], price)
                self.assertEqual(keeper.watched(), {
                    "vault-1#r1": {"root_id": "vault-1",
                                   "generation": 1, "due": False}})

    def test_maturity_flags_and_rolls_inside_band(self):
        keeper = make_keeper()
        flagged = step(
            keeper, "vault-1",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"),
            now=MATURITY)
        self.assertEqual(flagged.action,
                         autoroll.ACTION_DUE_FLAGGED)
        self.assertEqual(flagged.entry["due_reason"], "maturity")
        self.assertEqual(flagged.price_cents, BASE)
        result = step(
            keeper, "vault-1",
            signed(twap_end=MATURITY, now=MATURITY + 60,
                   ecb_date="2026-12-17"),
            now=MATURITY + 60)
        self.assertEqual(result.action, autoroll.ACTION_ROLLED)
        self.assertEqual(result.watched_vault_id, "vault-1#r1")
        self.assertEqual(
            keeper.engine.vault("vault-1#r1")["maturity"],
            MATURITY + 60 + lifecycle.MATURITY_SECONDS)
        self.assertEqual(keeper.engine.supply_cents("USD"),
                         MINT_CENTS)

    def test_due_lapses_on_reversion_round_reusable(self):
        keeper = make_keeper()
        flagged_due(keeper)
        reverted = signed(twap_end=NOW - 120)
        booking_before = len(keeper.engine.booking_ledger)
        result = step(keeper, "vault-1", reverted)
        self.assertEqual(result.action,
                         autoroll.ACTION_DUE_LAPSED)
        self.assertFalse(result.due)
        self.assertIsNone(result.booking_seq)
        self.assertEqual(len(keeper.engine.booking_ledger),
                         booking_before)
        self.assertEqual(keeper.engine.vault("vault-1")["status"],
                         "open")
        # The lapsed round was not burned: it books as a check.
        retry = step(keeper, "vault-1", reverted)
        self.assertEqual(retry.action,
                         autoroll.ACTION_CHECKED_NOT_DUE)
        self.assertIsNotNone(retry.booking_seq)

    def test_matured_due_does_not_lapse(self):
        keeper = make_keeper()
        flagged_due(keeper)
        # Price back inside the band, but signed at maturity:
        # due by maturity, so it rolls instead of lapsing.
        result = step(
            keeper, "vault-1",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"),
            now=MATURITY)
        self.assertEqual(result.action, autoroll.ACTION_ROLLED)
        self.assertEqual(result.entry["due_reason"], "maturity")

    def test_breaker_normal_roll_refused_then_stress_rolls(self):
        keeper = make_keeper()
        flagged_due(keeper)
        refused = step(keeper, "vault-1",
                       signed(63_000 * USD, twap_end=NOW - 120),
                       breaker_active=True)
        self.assertEqual(refused.action,
                         autoroll.ACTION_ROLL_REFUSED)
        self.assertTrue(any("6-of-7" in f
                            for f in refused.failures))
        self.assertTrue(refused.due)
        self.assertTrue(keeper.is_due("vault-1"))
        self.assertEqual(keeper.engine.vault("vault-1")["status"],
                         "open")
        self.assertIsNone(keeper.engine.vault("vault-1#r1"))
        result = step(keeper, "vault-1",
                      signed(63_000 * USD, tier="stress",
                             twap_end=NOW - 180),
                      breaker_active=True)
        self.assertEqual(result.action, autoroll.ACTION_ROLLED)
        self.assertEqual(result.watched_vault_id, "vault-1#r1")

    def test_check_round_cannot_settle_replay_refused(self):
        keeper = make_keeper()
        check_round = signed(63_000 * USD, twap_end=NOW - 60)
        flagged = step(keeper, "vault-1", check_round)
        self.assertEqual(flagged.action,
                         autoroll.ACTION_DUE_FLAGGED)
        refused = step(keeper, "vault-1", check_round)
        self.assertEqual(refused.action,
                         autoroll.ACTION_ROLL_REFUSED)
        self.assertTrue(any("already booked" in f
                            for f in refused.failures))
        self.assertTrue(keeper.is_due("vault-1"))
        self.assertEqual(keeper.engine.vault("vault-1")["status"],
                         "open")
        result = step(keeper, "vault-1",
                      signed(63_000 * USD, twap_end=NOW - 120))
        self.assertEqual(result.action, autoroll.ACTION_ROLLED)

    def test_successor_auto_watched_rolls_again(self):
        keeper = make_keeper()
        flagged_due(keeper)
        first = step(keeper, "vault-1",
                     signed(63_000 * USD, twap_end=NOW - 120))
        self.assertEqual(first.action, autoroll.ACTION_ROLLED)
        # Successor P0 is 63,000; -30% of it is 44,100.
        flagged = step(keeper, "vault-1#r1",
                       signed(44_100 * USD, twap_end=NOW - 180))
        self.assertEqual(flagged.action,
                         autoroll.ACTION_DUE_FLAGGED)
        self.assertEqual(flagged.generation, 1)
        second = step(keeper, "vault-1#r1",
                      signed(44_100 * USD, twap_end=NOW - 240))
        self.assertEqual(second.action, autoroll.ACTION_ROLLED)
        self.assertEqual(second.watched_vault_id, "vault-1#r2")
        self.assertEqual(second.generation, 2)
        self.assertEqual(keeper.engine.supply_cents("USD"),
                         MINT_CENTS)
        # The settled generation is no longer steppable.
        with self.assertRaises(autoroll.AutoRollError):
            step(keeper, "vault-1#r1", signed(twap_end=NOW - 300))

    def test_successor_collision_refuses_before_booking(self):
        keeper = make_keeper()
        flagged_due(keeper)
        keeper.engine.open_vault(
            "vault-1#r1", currency="USD", mint_cents=MINT_CENTS,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
        booking_before = len(keeper.engine.booking_ledger)
        result = step(keeper, "vault-1",
                      signed(63_000 * USD, twap_end=NOW - 120))
        self.assertEqual(result.action,
                         autoroll.ACTION_ROLL_REFUSED)
        self.assertTrue(any("already exists" in f
                            for f in result.failures))
        self.assertIsNone(result.booking_seq)
        self.assertEqual(len(keeper.engine.booking_ledger),
                         booking_before)
        self.assertTrue(keeper.is_due("vault-1"))
        self.assertEqual(keeper.engine.vault("vault-1")["status"],
                         "open")

    def test_out_of_cet_range_blocked_then_in_range_rolls(self):
        keeper = make_keeper()
        flagged_due(keeper)
        # 40,000 is below the 0.5x CET floor of P0 90,000.
        blocked_round = signed(40_000 * USD, twap_end=NOW - 120)
        booking_before = len(keeper.engine.booking_ledger)
        blocked = step(keeper, "vault-1", blocked_round)
        self.assertEqual(blocked.action,
                         autoroll.ACTION_BLOCKED_OUT_OF_RANGE)
        self.assertTrue(blocked.due)
        self.assertIsNone(blocked.booking_seq)
        self.assertEqual(len(keeper.engine.booking_ledger),
                         booking_before)
        result = step(keeper, "vault-1",
                      signed(63_000 * USD, twap_end=NOW - 180))
        self.assertEqual(result.action, autoroll.ACTION_ROLLED)
        # The blocked round was not burned: against the
        # successor (P0 63,000) it books as a due check.
        check = step(keeper, "vault-1#r1", blocked_round)
        self.assertEqual(check.action,
                         autoroll.ACTION_DUE_FLAGGED)

    def test_check_refused_during_breaker_flag_stays_clear(self):
        keeper = make_keeper()
        refused = step(keeper, "vault-1",
                       signed(63_000 * USD, twap_end=NOW - 60),
                       breaker_active=True)
        self.assertEqual(refused.action,
                         autoroll.ACTION_CHECK_REFUSED)
        self.assertTrue(any("6-of-7" in f
                            for f in refused.failures))
        self.assertFalse(keeper.is_due("vault-1"))
        # The refusal burned nothing: the same round flags due
        # once the breaker clears.
        retry = step(keeper, "vault-1",
                     signed(63_000 * USD, twap_end=NOW - 60))
        self.assertEqual(retry.action,
                         autoroll.ACTION_DUE_FLAGGED)

    def test_malformed_round_judged_by_booking(self):
        keeper = make_keeper()
        refused = step(keeper, "vault-1", {"bogus": 1})
        self.assertEqual(refused.action,
                         autoroll.ACTION_CHECK_REFUSED)
        self.assertFalse(keeper.is_due("vault-1"))
        flagged_due(keeper)
        refused = step(keeper, "vault-1", {"bogus": 2})
        self.assertEqual(refused.action,
                         autoroll.ACTION_ROLL_REFUSED)
        self.assertTrue(keeper.is_due("vault-1"))

    def test_watch_refusals(self):
        eng = engine.Engine()
        keeper = autoroll.AutoRollKeeper(eng)
        with self.assertRaises(autoroll.AutoRollError):
            keeper.watch("no-such-vault")
        eng.open_vault("unminted", currency="USD",
                       mint_cents=MINT_CENTS, user_pubkey=USER_KEY,
                       hp_pubkey=HP_KEY,
                       oracle_set_id=ORACLE_SET_ID,
                       tier_pubkeys=TIER_PUBKEYS)
        with self.assertRaises(autoroll.AutoRollError):
            keeper.watch("unminted")
        keeper = make_keeper()
        with self.assertRaises(autoroll.AutoRollError):
            keeper.watch("vault-1")  # duplicate
        # Settled (closed) vault cannot be watched.
        eng = keeper.engine
        eng.open_vault("vault-2", currency="USD",
                       mint_cents=MINT_CENTS, user_pubkey=USER_KEY,
                       hp_pubkey=HP_KEY,
                       oracle_set_id=ORACLE_SET_ID,
                       tier_pubkeys=TIER_PUBKEYS)
        eng.mint("vault-2", signed(twap_end=NOW - 300),
                 stress_fired=False, breaker_active=False, now=NOW)
        eng.redeem("vault-2", signed(twap_end=NOW - 360),
                   stress_fired=False, breaker_active=False, now=NOW)
        with self.assertRaises(autoroll.AutoRollError):
            keeper.watch("vault-2")
        with self.assertRaises(autoroll.AutoRollError):
            step(keeper, "vault-2", signed(twap_end=NOW - 420))

    def exercised(self):
        keeper = make_keeper()
        step(keeper, "vault-1", signed(twap_end=NOW - 60))
        flagged_due(keeper)
        step(keeper, "vault-1",
             signed(63_000 * USD, twap_end=NOW - 120),
             breaker_active=True)  # roll_refused
        step(keeper, "vault-1", signed(twap_end=NOW - 180))  # lapsed
        flagged = step(keeper, "vault-1",
                       signed(63_000 * USD, twap_end=NOW - 240))
        assert flagged.action == autoroll.ACTION_DUE_FLAGGED
        rolled = step(keeper, "vault-1",
                      signed(63_000 * USD, twap_end=NOW - 300))
        assert rolled.action == autoroll.ACTION_ROLLED, rolled
        return keeper

    def test_roundtrip_preserves_state_and_stepping_continues(self):
        keeper = self.exercised()
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.watched(), keeper.watched())
        self.assertFalse(loaded.is_due("vault-1#r1"))
        # Stepping continues on the loaded keeper.
        flagged = step(loaded, "vault-1#r1",
                       signed(44_100 * USD, twap_end=NOW - 360))
        self.assertEqual(flagged.action,
                         autoroll.ACTION_DUE_FLAGGED)
        reloaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(loaded.to_dict()))
        self.assertTrue(reloaded.is_due("vault-1#r1"))
        rolled = step(reloaded, "vault-1#r1",
                      signed(44_100 * USD, twap_end=NOW - 420))
        self.assertEqual(rolled.action, autoroll.ACTION_ROLLED)
        self.assertEqual(rolled.watched_vault_id, "vault-1#r2")

    def rechain(self, data):
        prev = autoroll.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = autoroll._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_tamper_fails_load_even_rechained(self):
        keeper = self.exercised()
        # Journal: watch, checked_not_due, due_flagged,
        # roll_refused, due_lapsed, due_flagged, rolled.
        self.assertEqual(
            [e["kind"] if e["kind"] == "watch" else e["action"]
             for e in keeper.journal],
            ["watch", "checked_not_due", "due_flagged",
             "roll_refused", "due_lapsed", "due_flagged",
             "rolled"])
        for index, field, value in (
                (2, "due_after", False),          # flipped flag
                (2, "action", "checked_not_due"),  # forged action
                (4, "due_after", True),           # lapsed flag
                (6, "hp_top_up_sats",
                 keeper.journal[6]["hp_top_up_sats"] + 1),
                (6, "user_excess_sats",
                 keeper.journal[6]["user_excess_sats"] + 1),
                (6, "successor_vault_id", "vault-1#r9"),
                (6, "watched_vault_id_after", "vault-1#r9"),
                (6, "generation_after", 7),
                (6, "action", "roll_refused"),
                (0, "p0_cents", BASE + 1)):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            with self.assertRaises(autoroll.AutoRollError,
                                   msg=f"{index} {field}"):
                autoroll.AutoRollKeeper.from_dict(
                    self.rechain(data))


class UnwatchTest(unittest.TestCase):
    def rechain(self, data):
        prev = autoroll.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = autoroll._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_unwatch_open_vault_journal_shape(self):
        keeper = make_keeper()
        step(keeper, "vault-1", signed(twap_end=NOW - 60))
        engine_before = keeper.engine.to_dict()
        entry = keeper.unwatch("vault-1")
        self.assertEqual(set(entry), autoroll._UNWATCH_FIELDS)
        self.assertEqual(entry["kind"], "unwatch")
        self.assertEqual(entry["vault_id"], "vault-1")
        self.assertEqual(entry["root_id"], "vault-1")
        self.assertEqual(entry["generation"], 0)
        self.assertFalse(entry["due_before"])
        self.assertEqual(entry["currency"], "USD")
        self.assertEqual(entry["mint_cents"], MINT_CENTS)
        self.assertEqual(entry["p0_cents"], BASE)
        self.assertEqual(entry["maturity"], MATURITY)
        self.assertEqual(entry["vault_status"], "open")
        self.assertEqual(entry["engine_journal_len"],
                         len(engine_before["journal"]))
        self.assertEqual(entry["booking_len"],
                         len(engine_before["booking"]["entries"]))
        self.assertEqual(keeper.watched(), {})
        # Unwatch moves nothing in the engine.
        self.assertEqual(keeper.engine.to_dict(), engine_before)
        self.assertEqual(keeper.engine.vault("vault-1")["status"],
                         "open")
        # Afterwards the vault is unwatched for step/is_due.
        with self.assertRaises(autoroll.AutoRollError):
            keeper.is_due("vault-1")
        with self.assertRaises(autoroll.AutoRollError):
            step(keeper, "vault-1", signed(twap_end=NOW - 120))
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.watched(), {})

    def test_unwatch_refusals_mutate_nothing(self):
        keeper = make_keeper()
        journal_before = keeper.journal
        for bad in ("no-such-vault", None, 42, b"vault-1"):
            with self.assertRaises(autoroll.AutoRollError,
                                   msg=repr(bad)):
                keeper.unwatch(bad)
        self.assertEqual(keeper.journal, journal_before)
        self.assertEqual(keeper.watched(), {
            "vault-1": {"root_id": "vault-1", "generation": 0,
                        "due": False}})
        keeper.unwatch("vault-1")
        journal_before = keeper.journal
        with self.assertRaises(autoroll.AutoRollError):
            keeper.unwatch("vault-1")  # already unwatched
        self.assertEqual(keeper.journal, journal_before)
        self.assertEqual(keeper.watched(), {})

    def test_unwatch_while_due_discards_flag(self):
        keeper = make_keeper()
        flagged_due(keeper)
        entry = keeper.unwatch("vault-1")
        self.assertTrue(entry["due_before"])
        self.assertEqual(entry["vault_status"], "open")
        # The due vault did not auto-roll and no successor
        # was created: discarding the flag is recorded, and
        # rolling again is the caller's choice.
        self.assertEqual(keeper.engine.vault("vault-1")["status"],
                         "open")
        self.assertIsNone(keeper.engine.vault("vault-1#r1"))
        # Re-watching starts a fresh lineage, not due.
        keeper.watch("vault-1")
        self.assertFalse(keeper.is_due("vault-1"))
        flagged = step(keeper, "vault-1",
                       signed(63_000 * USD, twap_end=NOW - 120))
        self.assertEqual(flagged.action,
                         autoroll.ACTION_DUE_FLAGGED)
        self.assertEqual(flagged.generation, 0)
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertTrue(loaded.is_due("vault-1"))

    def test_unwatch_stranded_redeemed_vault(self):
        keeper = make_keeper()
        redeemed = keeper.engine.redeem(
            "vault-1", signed(twap_end=NOW - 60),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(redeemed.applied, redeemed.failures)
        # The stranded watch cannot step, but unwatch cleans
        # it up and records the settled status.
        with self.assertRaises(autoroll.AutoRollError):
            step(keeper, "vault-1", signed(twap_end=NOW - 120))
        entry = keeper.unwatch("vault-1")
        self.assertEqual(entry["vault_status"], "settled")
        self.assertEqual(keeper.watched(), {})
        with self.assertRaises(autoroll.AutoRollError):
            keeper.watch("vault-1")  # settled stays unwatched
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.watched(), {})

    def test_unwatch_stranded_bypass_rolled_vault(self):
        keeper = make_keeper()
        flagged_due(keeper)
        rolled = keeper.engine.roll(
            "vault-1", "manual-1",
            signed(63_000 * USD, twap_end=NOW - 120),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(rolled.applied, rolled.failures)
        with self.assertRaises(autoroll.AutoRollError):
            step(keeper, "vault-1",
                 signed(63_000 * USD, twap_end=NOW - 180))
        entry = keeper.unwatch("vault-1")
        self.assertEqual(entry["vault_status"], "rolled")
        self.assertTrue(entry["due_before"])
        self.assertEqual(keeper.watched(), {})
        # The bypass successor was never watched.
        with self.assertRaises(autoroll.AutoRollError):
            keeper.is_due("manual-1")
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_rewatch_after_unwatch_step_rolls(self):
        keeper = make_keeper()
        keeper.unwatch("vault-1")
        entry = keeper.watch("vault-1")
        self.assertEqual(entry["root_id"], "vault-1")
        self.assertEqual(entry["generation"], 0)
        flagged_due(keeper)
        result = step(keeper, "vault-1",
                      signed(63_000 * USD, twap_end=NOW - 120))
        self.assertEqual(result.action, autoroll.ACTION_ROLLED)
        self.assertEqual(result.watched_vault_id, "vault-1#r1")
        self.assertEqual(result.generation, 1)
        self.assertEqual(keeper.engine.supply_cents("USD"),
                         MINT_CENTS)
        # Unwatching the successor lineage records its
        # root/generation, and the whole journal reloads.
        entry = keeper.unwatch("vault-1#r1")
        self.assertEqual(entry["root_id"], "vault-1")
        self.assertEqual(entry["generation"], 1)
        self.assertEqual(entry["p0_cents"], 63_000 * USD)
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.watched(), {})

    def test_rewatch_successor_collision_refuses_at_step(self):
        keeper = make_keeper()
        keeper.unwatch("vault-1")
        # A foreign vault takes the name the fresh lineage
        # would derive for its successor.
        keeper.engine.open_vault(
            "vault-1#r1", currency="USD", mint_cents=MINT_CENTS,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
        keeper.watch("vault-1")
        flagged_due(keeper)
        booking_before = len(keeper.engine.booking_ledger)
        result = step(keeper, "vault-1",
                      signed(63_000 * USD, twap_end=NOW - 120))
        # Refused at the step pre-check, not corrupted: flag
        # stays due, round not burned, vault still open.
        self.assertEqual(result.action,
                         autoroll.ACTION_ROLL_REFUSED)
        self.assertTrue(any("already exists" in f
                            for f in result.failures))
        self.assertIsNone(result.booking_seq)
        self.assertEqual(len(keeper.engine.booking_ledger),
                         booking_before)
        self.assertTrue(keeper.is_due("vault-1"))
        self.assertEqual(keeper.engine.vault("vault-1")["status"],
                         "open")
        entry = keeper.unwatch("vault-1")
        self.assertTrue(entry["due_before"])
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_forged_unwatch_fails_load_even_rechained(self):
        keeper = make_keeper()
        flagged_due(keeper)
        redeemed = keeper.engine.redeem(
            "vault-1", signed(63_000 * USD, twap_end=NOW - 120),
            stress_fired=False, breaker_active=False, now=NOW)
        assert redeemed.applied, redeemed.failures
        keeper.unwatch("vault-1")
        # Journal: watch, due_flagged, unwatch (due, settled).
        self.assertEqual([e["kind"] for e in keeper.journal],
                         ["watch", "step", "unwatch"])
        index = 2
        for field, value in (
                ("vault_id", "vault-9"),
                ("root_id", "vault-9"),
                ("generation", 1),
                ("due_before", False),
                ("vault_status", "open"),
                ("currency", "EUR"),
                ("mint_cents", MINT_CENTS + 1),
                ("p0_cents", BASE + 1),
                ("maturity", MATURITY + 1)):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            with self.assertRaises(autoroll.AutoRollError,
                                   msg=field):
                autoroll.AutoRollKeeper.from_dict(
                    self.rechain(data))

    def test_stored_unwatch_of_unwatched_fails_load(self):
        keeper = make_keeper()
        keeper.unwatch("vault-1")
        # A second, hash-valid unwatch of the now-unwatched
        # vault is not a journal a live keeper produces.
        data = copy.deepcopy(keeper.to_dict())
        duplicate = copy.deepcopy(data["journal"][-1])
        duplicate["seq"] = len(data["journal"])
        data["journal"].append(duplicate)
        with self.assertRaises(autoroll.AutoRollError):
            autoroll.AutoRollKeeper.from_dict(self.rechain(data))
        # Nor is an unwatch with no preceding watch.
        data = copy.deepcopy(keeper.to_dict())
        data["journal"] = [data["journal"][-1]]
        data["journal"][0]["seq"] = 0
        with self.assertRaises(autoroll.AutoRollError):
            autoroll.AutoRollKeeper.from_dict(self.rechain(data))


class StrictnessRegressionTest(unittest.TestCase):
    """Defects found by scripts/verify_autoroll_properties.py
    (Phase 3 preparation, tenth part)."""

    def rechain(self, data):
        prev = autoroll.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = autoroll._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_malformed_context_refuses_on_every_path(self):
        # Due pre-check paths (lapse/blocked/collision) used
        # to journal malformed context verbatim instead of
        # refusing atomically as the check path did.
        setups = []
        setups.append((make_keeper(), signed(twap_end=NOW - 60)))
        keeper = make_keeper()
        flagged_due(keeper)
        setups.append((keeper, signed(twap_end=NOW - 120)))
        keeper = make_keeper()
        flagged_due(keeper)
        setups.append((keeper,
                       signed(40_000 * USD, twap_end=NOW - 120)))
        keeper = make_keeper()
        flagged_due(keeper)
        keeper.engine.open_vault(
            "vault-1#r1", currency="USD", mint_cents=MINT_CENTS,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
        setups.append((keeper,
                       signed(63_000 * USD, twap_end=NOW - 120)))
        for keeper, rnd in setups:
            for kw in (dict(now=float(NOW)), dict(now="now"),
                       dict(now=True), dict(now=-1),
                       dict(stress_fired=1),
                       dict(breaker_active=None)):
                journal_before = keeper.journal
                watched_before = keeper.watched()
                booking_before = len(keeper.engine.booking_ledger)
                with self.assertRaises(autoroll.AutoRollError,
                                       msg=repr(kw)):
                    step(keeper, "vault-1", copy.deepcopy(rnd),
                         **kw)
                self.assertEqual(keeper.journal, journal_before)
                self.assertEqual(keeper.watched(), watched_before)
                self.assertEqual(
                    len(keeper.engine.booking_ledger),
                    booking_before)

    def test_float_version_and_type_flip_forgeries_refused(self):
        keeper = make_keeper()
        step(keeper, "vault-1", signed(twap_end=NOW - 60))
        data = copy.deepcopy(keeper.to_dict())
        data["version"] = 1.0
        with self.assertRaises(autoroll.AutoRollError):
            autoroll.AutoRollKeeper.from_dict(data)
        # Equal-valued type flips, rechained, are forgeries:
        # float seq, 0 for false, float p0, 0 for stress flag.
        for index, field, value in (
                (0, "seq", 0.0),
                (0, "due_after", 0),
                (0, "generation", False),
                (0, "p0_cents", float(BASE)),
                (1, "stress_fired", 0),
                (1, "now", float(NOW)),
                (1, "price_cents", float(BASE))):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            with self.assertRaises(autoroll.AutoRollError,
                                   msg=f"{index} {field}"):
                autoroll.AutoRollKeeper.from_dict(
                    self.rechain(data))

    def test_rechained_precheck_context_forgery_refused(self):
        # A due_lapsed entry consumes no booking, so its
        # stored context must be shape-checked on load: float
        # now and 0-for-false readings are forgeries.
        keeper = make_keeper()
        flagged_due(keeper)
        lapsed = step(keeper, "vault-1", signed(twap_end=NOW - 120))
        assert lapsed.action == "due_lapsed", lapsed
        index = len(keeper.journal) - 1
        for field, value in (("now", float(NOW)),
                             ("stress_fired", 0),
                             ("breaker_active", 0)):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            with self.assertRaises(autoroll.AutoRollError,
                                   msg=field):
                autoroll.AutoRollKeeper.from_dict(
                    self.rechain(data))

    def test_roll_fn_garbage_outcome_raises_autoroll_error(self):
        # A malformed RollOutcome used to leak AttributeError/
        # TypeError/KeyError instead of AutoRollError.
        for fn in (lambda *a, **k: None,
                   lambda *a, **k: autoroll.RollOutcome(
                       True, (), 0, 0, None),
                   lambda *a, **k: autoroll.RollOutcome(
                       "yes", (), 0, 0, {}),
                   lambda *a, **k: autoroll.RollOutcome(
                       False, "nope", 0, None, None)):
            eng = engine.Engine()
            eng.open_vault("vault-1", currency="USD",
                           mint_cents=MINT_CENTS,
                           user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
                           oracle_set_id=ORACLE_SET_ID,
                           tier_pubkeys=TIER_PUBKEYS)
            eng.mint("vault-1", signed(twap_end=NOW - 300),
                     stress_fired=False, breaker_active=False,
                     now=NOW)
            keeper = autoroll.AutoRollKeeper(eng, roll_fn=fn)
            keeper.watch("vault-1")
            flagged_due(keeper)
            journal_before = keeper.journal
            with self.assertRaises(autoroll.AutoRollError):
                step(keeper, "vault-1",
                     signed(63_000 * USD, twap_end=NOW - 120))
            self.assertEqual(keeper.journal, journal_before)
            self.assertTrue(keeper.is_due("vault-1"))


if __name__ == "__main__":
    unittest.main()
