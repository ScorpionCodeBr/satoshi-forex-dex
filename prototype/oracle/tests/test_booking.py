# Offline tests for the SFD Phase 2 stress-tier booking rule
# (booking.py). Pure module, no network: rounds are built and
# signed exactly as in test_attestation_v2.py, then booked (or
# refused) against a pinned vault in the keeper ledger.

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import attestation_v2  # noqa: E402
import booking  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
# Test-only tier keys: in Phase 2 these are FROST group keys; the
# verification equation is the same BIP 340 check.
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s) for t, s in TIER_SECRETS.items()}

USD = 100
BASE = 90_000 * USD


def selection(stress=False, breaker=False):
    """Stress-TWAP selection at the design base (same worked
    examples as test_attestation_v2.py)."""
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
    """One signed v2 round at NOW. Distinct rounds for replay /
    single-use tests come from twap_end=NOW-60: still inside the
    600s freshness bound at booked_at=NOW, different hash."""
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


def ledger_with_vault(vault_id="vault-1"):
    ledger = booking.BookingLedger()
    ledger.pin_vault(vault_id, "SATEUR", ORACLE_SET_ID, TIER_PUBKEYS)
    return ledger


def book(ledger, rnd, vault_id="vault-1", purpose="settlement",
         stress=False, breaker=False, now=NOW):
    return ledger.book(rnd, vault_id=vault_id, purpose=purpose,
                       stress_fired=stress, breaker_active=breaker,
                       now=now)


class BookingRuleTest(unittest.TestCase):
    def test_normal_settlement_books(self):
        ledger = ledger_with_vault()
        result = book(ledger, signed())
        self.assertTrue(result.booked, result.failures)
        self.assertEqual(result.failures, ())
        self.assertEqual(result.tier, "normal")
        self.assertEqual(result.window_seconds, 3600)
        entry = ledger.entries[-1]
        self.assertEqual(entry["seq"], result.seq)
        self.assertEqual(entry["entry_hash"], result.entry_hash)
        self.assertEqual(entry["outcome"], "booked")
        self.assertEqual(entry["round_hash"], result.round_hash)

    def test_breaker_normal_tier_settlement_rejected_and_recorded(self):
        # The core stress-tier rule: the refusal is audit
        # evidence in the chain, not a silently dropped attempt.
        ledger = ledger_with_vault()
        rnd = signed(selection(stress=True, breaker=True))
        result = book(ledger, rnd, stress=True, breaker=True)
        self.assertFalse(result.booked)
        self.assertTrue(any("6-of-7" in f for f in result.failures))
        entry = ledger.entries[-1]
        self.assertEqual(entry["kind"], "booking")
        self.assertEqual(entry["outcome"], "rejected")
        self.assertEqual(entry["tier"], "normal")
        self.assertTrue(entry["breaker_active"])
        self.assertEqual(entry["failures"], list(result.failures))
        self.assertEqual(entry["round"], rnd)

    def test_breaker_stress_tier_settlement_books(self):
        ledger = ledger_with_vault()
        rnd = signed(selection(stress=True, breaker=True),
                     tier="stress")
        result = book(ledger, rnd, stress=True, breaker=True)
        self.assertTrue(result.booked, result.failures)
        self.assertEqual(result.tier, "stress")
        self.assertEqual(result.window_seconds, 900)

    def test_breaker_mint_rejected_at_both_tiers(self):
        ledger = ledger_with_vault()
        for tier in ("normal", "stress"):
            rnd = signed(selection(breaker=True), tier=tier)
            result = book(ledger, rnd, purpose="mint", breaker=True)
            self.assertFalse(result.booked, tier)
            self.assertTrue(any("paused" in f
                                for f in result.failures), tier)
        # Both refusals recorded; neither consumed the mint.
        self.assertEqual([e["outcome"] for e in ledger.entries[1:]],
                         ["rejected", "rejected"])

    def test_oracle_set_id_mismatch_rejected(self):
        # A perfectly signed round for a different oracle set
        # still does not book against this vault's pin.
        ledger = ledger_with_vault()
        rnd = signed(oracle_set_id="cd" * 32)
        result = book(ledger, rnd)
        self.assertFalse(result.booked)
        self.assertTrue(any("oracle_set_id" in f
                            for f in result.failures))
        self.assertEqual(ledger.entries[-1]["outcome"], "rejected")

    def test_stress_window_mismatch_rejected_via_validator(self):
        # Calm-hour 3600s round presented in a stress hour: the
        # lagged window must not book (DECISIONS.md section 3).
        ledger = ledger_with_vault()
        result = book(ledger, signed(), stress=True)
        self.assertFalse(result.booked)
        self.assertTrue(any("900" in f for f in result.failures))

    def test_round_books_once_replay_refused(self):
        ledger = ledger_with_vault()
        ledger.pin_vault("vault-2", "SATUSD", ORACLE_SET_ID,
                         TIER_PUBKEYS)
        rnd = signed()
        self.assertTrue(book(ledger, rnd, purpose="roll_check").booked)
        # Same vault, same purpose.
        again = book(ledger, rnd, purpose="roll_check")
        self.assertFalse(again.booked)
        self.assertTrue(any("replay" in f for f in again.failures))
        # Different purpose, different vault: still one booking.
        other = book(ledger, rnd, vault_id="vault-2",
                     purpose="settlement")
        self.assertFalse(other.booked)
        self.assertTrue(any("replay" in f for f in other.failures))

    def test_mint_and_settlement_book_at_most_once_per_vault(self):
        ledger = ledger_with_vault()
        self.assertTrue(book(ledger, signed()).booked)
        second = book(ledger, signed(twap_end=NOW - 60))
        self.assertFalse(second.booked)
        self.assertTrue(any("at most once" in f
                            for f in second.failures))
        ledger.pin_vault("vault-2", "SATUSD", ORACLE_SET_ID,
                         TIER_PUBKEYS)
        self.assertTrue(book(ledger, signed(twap_end=NOW - 120),
                             vault_id="vault-2",
                             purpose="mint").booked)
        second_mint = book(ledger, signed(twap_end=NOW - 180),
                           vault_id="vault-2", purpose="mint")
        self.assertFalse(second_mint.booked)
        self.assertTrue(any("at most once" in f
                            for f in second_mint.failures))

    def test_roll_check_books_repeatedly_with_distinct_rounds(self):
        ledger = ledger_with_vault()
        first = book(ledger, signed(), purpose="roll_check")
        second = book(ledger, signed(twap_end=NOW - 60),
                      purpose="roll_check")
        self.assertTrue(first.booked, first.failures)
        self.assertTrue(second.booked, second.failures)
        self.assertNotEqual(first.round_hash, second.round_hash)


class PinTest(unittest.TestCase):
    def test_unknown_vault_raises_and_records_nothing(self):
        ledger = booking.BookingLedger()
        with self.assertRaises(booking.BookingError):
            book(ledger, signed())
        self.assertEqual(len(ledger), 0)

    def test_repin_conflict_refused_identical_idempotent(self):
        ledger = ledger_with_vault()
        seq = ledger.pin_vault("vault-1", "SATEUR", ORACLE_SET_ID,
                               {t: k.hex()
                                for t, k in TIER_PUBKEYS.items()})
        self.assertEqual(seq, 0)
        self.assertEqual(len(ledger), 1)  # no second pin entry
        with self.assertRaises(booking.BookingError):
            ledger.pin_vault("vault-1", "SATEUR", "cd" * 32,
                             TIER_PUBKEYS)
        # Malformed pins fail closed and record nothing.
        for bad in (dict(oracle_set_id="XYZ"),
                    dict(tier_pubkeys={"normal": TIER_PUBKEYS["normal"]}),
                    dict(tier_pubkeys={"normal": TIER_PUBKEYS["normal"],
                                       "stress": TIER_PUBKEYS["normal"]}),
                    dict(currency="")):
            kwargs = dict(vault_id="vault-9", currency="SATEUR",
                          oracle_set_id=ORACLE_SET_ID,
                          tier_pubkeys=TIER_PUBKEYS)
            kwargs.update(bad)
            with self.assertRaises(booking.BookingError, msg=str(bad)):
                ledger.pin_vault(**kwargs)
        self.assertEqual(len(ledger), 1)


class PersistenceTest(unittest.TestCase):
    def test_round_trip_preserves_state_and_continues_chain(self):
        ledger = ledger_with_vault()
        settled = signed()
        self.assertTrue(book(ledger, settled).booked)
        loaded = booking.BookingLedger.from_dict(ledger.to_dict())
        self.assertEqual(loaded.entries, ledger.entries)
        # Replay and single-use state survive the round trip.
        self.assertFalse(book(loaded, settled,
                              purpose="roll_check").booked)
        # The chain continues from the loaded head.
        before = loaded.entries[-1]
        result = book(loaded, signed(twap_end=NOW - 60),
                      purpose="roll_check")
        self.assertTrue(result.booked, result.failures)
        entry = loaded.entries[-1]
        self.assertEqual(entry["seq"], before["seq"] + 1)
        self.assertEqual(entry["prev_hash"], before["entry_hash"])
        # And the extended ledger still loads clean.
        booking.BookingLedger.from_dict(loaded.to_dict())

    def test_tampered_entry_fails_from_dict(self):
        ledger = ledger_with_vault()
        rnd = signed(selection(stress=True, breaker=True))
        self.assertFalse(book(ledger, rnd, stress=True,
                              breaker=True).booked)
        # Forged label: flip the breaker refusal to "booked" and
        # recompute the entry hash, so only re-evaluation of the
        # stored round can catch it -- and it must.
        data = ledger.to_dict()
        entry = data["entries"][-1]
        entry["outcome"] = "booked"
        entry["failures"] = []
        entry["entry_hash"] = booking._entry_hash(entry)
        with self.assertRaises(booking.BookingError):
            booking.BookingLedger.from_dict(data)
        # Plain tampering (tier flip, no hash fix) also refuses,
        # as does dropping an entry from the middle.
        data = ledger.to_dict()
        data["entries"][-1]["tier"] = "stress"
        with self.assertRaises(booking.BookingError):
            booking.BookingLedger.from_dict(data)
        data = copy.deepcopy(ledger.to_dict())
        del data["entries"][0]
        with self.assertRaises(booking.BookingError):
            booking.BookingLedger.from_dict(data)


if __name__ == "__main__":
    unittest.main()
