# Offline tests for slice A10's producer half
# (threshold_round.py): stress-TWAP selection -> v2 round ->
# FROST signature from actual DKG key shares, judged by the
# independent attestation_v2 validator and consumed by the
# existing booking ledger. One oracle set per class: four DKGs
# in pure Python are the slow part. Spot venue names are derived
# from oracle's own source tables, never re-typed here.

import copy
import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import attestation_v2  # noqa: E402
import booking  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402

from prototype.oracle import threshold_dlc as td  # noqa: E402
from prototype.oracle import threshold_round as tr  # noqa: E402

NOW = 1_796_990_000
USD = 100
BASE = 90_000 * USD
VAULT_ID_HEX = hashlib.sha256(b"sfd threshold round test vault").hexdigest()

SPOTS = dict(
    btc_usd_spot_prices=dict(zip(oracle.BTC_SOURCES[1:],
                                 (90_010.0, 89_990.0, 90_000.0))),
    btc_eur_spot_prices=dict(zip(oracle.BTC_EUR_SOURCES,
                                 (83_340.0, 83_330.0, 83_333.33))),
    eur_usd_prices=dict(zip(oracle.EUR_SOURCES,
                            (1.0855, 1.0800, 1.0801))),
    ecb_date="2026-12-10")


def calm():
    return stress_twap.select_attested_price(
        BASE, 92_000 * USD, 91_000 * USD, None, BASE)


def crash():
    # Second crash hour (the attestation_v2 worked example):
    # stress window and circuit breaker both fire.
    return stress_twap.select_attested_price(
        63_000 * USD, 44_100 * USD, 53_550 * USD, 4_646_250,
        76_500 * USD)


class ThresholdRoundTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = td.make_oracle_set(
            event_id="sfd-a10-test", vault_id_hex=VAULT_ID_HEX,
            currency="USD", maturity=NOW + 604_800, now=NOW - 3_600)
        cls.anns = {t: ev.announcement
                    for t, ev in cls.events.items()}

    def produce(self, **overrides):
        kwargs = dict(
            selection=calm(), tier="normal",
            signer_ids=[2, 3, 5, 6, 7], purpose="settlement",
            stress_fired=False, breaker_active=False,
            twap_end=NOW, now=NOW, **SPOTS)
        kwargs.update(overrides)
        return tr.produce_signed_round_v2(self.events, **kwargs)

    def test_normal_five_shares_sign_a_valid_round(self):
        signed, halts = self.produce()
        self.assertEqual(halts, [])
        self.assertEqual(signed["twap_window_seconds"], 3600)
        self.assertEqual(signed["btc_usd_twap_cents"], 91_000 * USD)
        self.assertEqual(signed["oracle_set_id"],
                         td.oracle_set_id(self.anns))
        self.assertNotIn("signer_count", signed)
        verdict = attestation_v2.validate_round_v2(
            signed, tr.tier_pubkeys(self.events),
            purpose="settlement", stress_fired=False,
            breaker_active=False, now=NOW)
        self.assertTrue(verdict.ok, verdict.failures)
        self.assertEqual(verdict.tier, "normal")
        # The event nonces stay unburned: a price round is not the
        # one CET attestation.
        self.assertFalse(any(p.burned for ev in self.events.values()
                             for p in ev.participants.values()))
        # Tampering with the signed price breaks the aggregate.
        forged = copy.deepcopy(signed)
        forged["btc_usd_twap_cents"] += 100 * USD
        self.assertFalse(attestation_v2.validate_round_v2(
            forged, tr.tier_pubkeys(self.events),
            purpose="settlement", stress_fired=False,
            breaker_active=False, now=NOW).ok)

    def test_stress_six_shares_sign_900s_and_book(self):
        sel = crash()
        self.assertTrue(sel.stress and sel.breaker_active)
        signed, halts = self.produce(
            selection=sel, tier="stress",
            signer_ids=[1, 2, 4, 5, 6, 7],
            stress_fired=True, breaker_active=True)
        self.assertEqual(halts, [])
        self.assertEqual(signed["twap_window_seconds"], 900)
        self.assertEqual(signed["btc_usd_twap_cents"],
                         sel.attested_price_cents)
        # The interface the booking front consumes: pin the set,
        # book the round, replay refused. Engine booking itself
        # is another front; the ledger shape is proved here.
        ledger = booking.BookingLedger()
        ledger.pin_vault(VAULT_ID_HEX, "USD",
                         td.oracle_set_id(self.anns),
                         tr.tier_pubkeys(self.events))
        result = ledger.book(
            signed, vault_id=VAULT_ID_HEX, purpose="settlement",
            stress_fired=True, breaker_active=True, now=NOW)
        self.assertTrue(result.booked, result.failures)
        self.assertEqual((result.tier, result.window_seconds),
                         ("stress", 900))
        replay = ledger.book(
            signed, vault_id=VAULT_ID_HEX, purpose="roll_check",
            stress_fired=True, breaker_active=True, now=NOW)
        self.assertFalse(replay.booked)

    def test_amm_rate_300s_round_signs(self):
        end = NOW - (NOW % 60)
        sel = stress_twap.select_amm_rate(
            [(end - 300 + 60 * i, 91_000 * USD) for i in range(6)])
        signed, halts = self.produce(
            selection=sel, purpose="amm_rate", twap_end=end)
        self.assertEqual(halts, [])
        self.assertEqual(signed["twap_window_seconds"], 300)

    def test_policy_refusals_before_signing(self):
        sel = crash()
        with self.assertRaises(tr.ThresholdRoundError):
            self.produce(selection=sel, tier="normal",
                         stress_fired=True, breaker_active=True)
        with self.assertRaises(tr.ThresholdRoundError):
            # Keeper reading disagreeing with the selection's own.
            self.produce(selection=sel, tier="stress",
                         signer_ids=[1, 2, 3, 4, 5, 6],
                         stress_fired=False, breaker_active=True)
        with self.assertRaises(td.ThresholdDlcError):
            # Five stress operators are not a stress quorum.
            self.produce(selection=sel, tier="stress",
                         signer_ids=[1, 2, 3, 4, 5],
                         stress_fired=True, breaker_active=True)

    def test_foreign_or_presigned_round_never_signed(self):
        unsigned, halts = attestation_v2.build_round_v2(
            selection=calm(), twap_end=NOW, threshold_tier="normal",
            oracle_set_id="ab" * 32, now=NOW, **SPOTS)
        self.assertEqual(halts, [])
        with self.assertRaises(tr.ThresholdRoundError):
            tr.sign_round_v2(self.events, "normal", [1, 2, 3, 4, 5],
                             unsigned)
        unsigned["oracle_set_id"] = td.oracle_set_id(self.anns)
        unsigned["signature"] = "00" * 64
        with self.assertRaises(tr.ThresholdRoundError):
            tr.sign_round_v2(self.events, "normal", [1, 2, 3, 4, 5],
                             unsigned)

    def test_tier_is_not_a_cross_protocol_signing_oracle(self):
        event = self.events["normal"]
        with self.assertRaises(td.ThresholdDlcError):
            td.sign_tier_message(event, [1, 2, 3, 4, 5], b"\x11" * 32)
        with self.assertRaises(td.ThresholdDlcError):
            td.sign_tier_message(
                event, [1, 2, 3, 4, 5],
                td.announcement_signing_bytes(event.announcement))

    def test_builder_halts_return_unsigned(self):
        signed, halts = self.produce(btc_usd_spot_prices={})
        self.assertIsNone(signed)
        self.assertTrue(halts)


if __name__ == "__main__":
    unittest.main()
