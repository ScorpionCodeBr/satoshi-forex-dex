# Offline tests for the SFD Phase 2 emulated mint/redeem engine
# (engine.py): a transition applies iff its booking booked, priced
# by the booked round; refusals change no balance; the journal
# re-derives on load and every booked entry must be consumed.

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import attestation_v2  # noqa: E402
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
# Compressed party keys: generator multiples via lifecycle's own
# curve check would need EC math; use known-valid points (2G, 3G).
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
HP_KEY = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113bce036f9")

USD = 100
BASE = 90_000 * USD
MINT_CENTS = 10_000  # SATUSD 100.00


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


def opened(currency="USD", vault_id="vault-1"):
    eng = engine.Engine()
    eng.open_vault(vault_id, currency=currency, mint_cents=MINT_CENTS,
                   user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
                   oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    return eng


def minted():
    eng = opened()
    result = eng.mint("vault-1", signed(), stress_fired=False,
                      breaker_active=False, now=NOW)
    assert result.applied, result.failures
    return eng


class EngineTest(unittest.TestCase):
    def test_mint_books_issues_and_prices_from_round(self):
        eng = opened()
        rnd = signed()
        result = eng.mint("vault-1", rnd, stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        self.assertEqual(entry["p0_cents"],
                         rnd["btc_usd_twap_cents"])
        coll = lifecycle.collateral_sats(entry["p0_cents"], MINT_CENTS)
        self.assertEqual(entry["collateral_sats_per_side"], coll)
        self.assertEqual(entry["total_sats"], 2 * coll)
        self.assertEqual(entry["mint_fee_sats"],
                         lifecycle.fee_sats(coll,
                                            lifecycle.MINT_FEE_BPS))
        self.assertEqual(eng.supply_cents("USD"), MINT_CENTS)
        self.assertEqual(eng.fees_sats, entry["mint_fee_sats"])
        self.assertEqual(eng.vault("vault-1")["status"], "open")
        self.assertEqual(entry["maturity"],
                         NOW + lifecycle.MATURITY_SECONDS)

    def test_breaker_mint_rejected_issues_nothing_then_books(self):
        eng = opened()
        rnd = signed(selection(breaker=True))
        result = eng.mint("vault-1", rnd, stress_fired=False,
                          breaker_active=True, now=NOW)
        self.assertFalse(result.applied)
        self.assertTrue(any("paused" in f for f in result.failures))
        self.assertIsNone(result.journal_seq)
        self.assertEqual(eng.supply_cents("USD"), 0)
        self.assertEqual(eng.vault("vault-1")["status"], "unminted")
        # Rejection burned nothing: same round books after pause.
        retry = eng.mint("vault-1", rnd, stress_fired=False,
                         breaker_active=False, now=NOW)
        self.assertTrue(retry.applied, retry.failures)
        self.assertEqual(eng.supply_cents("USD"), MINT_CENTS)

    def test_redeem_pays_cet_split_burns_supply(self):
        eng = minted()
        state = eng.vault("vault-1")
        rnd = signed(twap_end=NOW - 60)
        result = eng.redeem("vault-1", rnd, stress_fired=False,
                            breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        cet = lifecycle.cet_for_price(state["p0_cents"], MINT_CENTS,
                                      state["total_sats"],
                                      rnd["btc_usd_twap_cents"])
        entry = result.entry
        self.assertEqual(entry["cet_step"], cet["step"])
        self.assertEqual(entry["user_sats"], cet["user_sats"])
        self.assertEqual(entry["hp_sats"], cet["hp_sats"])
        self.assertEqual(entry["user_sats"] + entry["hp_sats"],
                         state["total_sats"])
        fee = lifecycle.fee_sats(cet["user_sats"],
                                 lifecycle.REDEEM_FEE_BPS)
        self.assertEqual(entry["user_net_sats"],
                         cet["user_sats"] - fee)
        self.assertEqual(eng.supply_cents("USD"), 0)
        settled = eng.vault("vault-1")
        self.assertEqual(settled["status"], "settled")
        self.assertEqual(settled["user_sats"], entry["user_net_sats"])
        self.assertEqual(settled["hp_sats"], cet["hp_sats"])

    def test_breaker_normal_redeem_refused_stress_redeem_pays(self):
        eng = minted()
        normal = signed(selection(stress=True, breaker=True))
        refused = eng.redeem("vault-1", normal, stress_fired=True,
                             breaker_active=True, now=NOW)
        self.assertFalse(refused.applied)
        self.assertTrue(any("6-of-7" in f for f in refused.failures))
        self.assertEqual(eng.vault("vault-1")["status"], "open")
        self.assertEqual(eng.supply_cents("USD"), MINT_CENTS)
        stress = signed(selection(stress=True, breaker=True),
                        tier="stress")
        paid = eng.redeem("vault-1", stress, stress_fired=True,
                          breaker_active=True, now=NOW)
        self.assertTrue(paid.applied, paid.failures)
        self.assertEqual(eng.vault("vault-1")["status"], "settled")

    def test_redeem_unminted_raises_and_books_nothing(self):
        eng = opened()
        before = len(eng.booking_ledger)
        with self.assertRaises(engine.EngineError):
            eng.redeem("vault-1", signed(), stress_fired=False,
                       breaker_active=False, now=NOW)
        self.assertEqual(len(eng.booking_ledger), before)

    def test_out_of_range_redeem_raises_round_not_burned(self):
        eng = minted()  # P0 = 90,000
        # Calm selection attesting 200,000: above the 2.0x CET cap.
        high = stress_twap.select_attested_price(
            200_000 * USD, 201_000 * USD, 200_000 * USD, None,
            200_000 * USD)
        before = len(eng.booking_ledger)
        with self.assertRaises(engine.EngineError):
            eng.redeem("vault-1", signed(high), stress_fired=False,
                       breaker_active=False, now=NOW)
        self.assertEqual(len(eng.booking_ledger), before)
        self.assertEqual(eng.vault("vault-1")["status"], "open")

    def test_roll_check_records_due_and_moves_nothing(self):
        eng = minted()
        supply_before = eng.supply_cents("USD")
        result = eng.roll_check(
            "vault-1", signed(selection(stress=True), twap_end=NOW - 60),
            stress_fired=True, breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        # 76,500 vs P0 90,000 is -15%: not due, not matured.
        self.assertFalse(result.entry["roll_due"])
        self.assertEqual(eng.supply_cents("USD"), supply_before)
        self.assertEqual(eng.vault("vault-1")["status"], "open")

    def test_round_replay_across_vaults_rejected(self):
        eng = minted()
        eng.open_vault("vault-2", currency="USD",
                       mint_cents=MINT_CENTS, user_pubkey=USER_KEY,
                       hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                       tier_pubkeys=TIER_PUBKEYS)
        # The exact round that minted vault-1 cannot mint vault-2.
        mint_round = eng.booking_ledger.entries[1]["round"]
        result = eng.mint("vault-2", mint_round, stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertFalse(result.applied)
        self.assertTrue(any("already booked" in f
                            for f in result.failures))
        self.assertEqual(eng.supply_cents("USD"), MINT_CENTS)

    def test_double_redeem_refused_before_booking(self):
        eng = minted()
        eng.redeem("vault-1", signed(twap_end=NOW - 60),
                   stress_fired=False, breaker_active=False, now=NOW)
        before = len(eng.booking_ledger)
        with self.assertRaises(engine.EngineError):
            eng.redeem("vault-1", signed(twap_end=NOW - 120),
                       stress_fired=False, breaker_active=False,
                       now=NOW)
        self.assertEqual(len(eng.booking_ledger), before)

    def test_eur_vault_prices_on_derived_cross(self):
        eng = opened(currency="EUR")
        rnd = signed()
        result = eng.mint("vault-1", rnd, stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["p0_cents"],
                         rnd["btc_eur_derived_cents"])
        self.assertEqual(eng.supply_cents("EUR"), MINT_CENTS)

    def test_roundtrip_and_tamper_refusal(self):
        eng = minted()
        eng.redeem("vault-1", signed(twap_end=NOW - 60),
                   stress_fired=False, breaker_active=False, now=NOW)
        loaded = engine.Engine.from_dict(copy.deepcopy(eng.to_dict()))
        self.assertEqual(loaded.supply_cents("USD"), 0)
        self.assertEqual(loaded.fees_sats, eng.fees_sats)
        self.assertEqual(loaded.vault("vault-1")["status"], "settled")
        # Inflate the payout and recompute the journal chain: the
        # amount still fails to re-derive from the booked round.
        data = copy.deepcopy(eng.to_dict())
        data["journal"][-1]["user_sats"] += 1
        data["journal"][-1]["user_net_sats"] += 1
        prev = engine.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = engine._entry_hash(entry)
            prev = entry["entry_hash"]
        with self.assertRaises(engine.EngineError):
            engine.Engine.from_dict(data)

    def test_unconsumed_booked_entry_refuses_load(self):
        eng = minted()
        data = copy.deepcopy(eng.to_dict())
        # Book a roll_check directly on the ledger, bypassing the
        # engine: booked but never consumed by the journal.
        eng.booking_ledger.book(
            signed(twap_end=NOW - 60), vault_id="vault-1",
            purpose="roll_check", stress_fired=False,
            breaker_active=False, now=NOW)
        data = eng.to_dict()
        with self.assertRaises(engine.EngineError):
            engine.Engine.from_dict(data)


if __name__ == "__main__":
    unittest.main()
