# SFD v1.0 slice A10, consumer half: the engine consuming rounds
# actually produced by threshold_round.produce_signed_round_v2 --
# FROST aggregates from DKG key shares (5-of-7 normal, 6-of-7
# stress), never a whole test secret. test_engine.py proves the
# engine against whole-secret rounds; this file proves the same
# transitions, and the same fail-closed refusals with no state
# change, when nobody ever held a tier key.
#
# Honest limit (the remaining A10 bit): round signing still runs
# in one process holding all seven operators (TierEvent).
# tier_operator.py signs announcements over transport with
# per-operator state; a v2-round signing session there (attempts,
# fresh nonces, equivocation, persistence) is not built, so this
# file does not claim operator independence or transport.
# Emulated engine, offline. No real funds, no mainnet.

import copy
import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import booking  # noqa: E402
import engine  # noqa: E402
import lifecycle  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402

from prototype.oracle import threshold_dlc as td  # noqa: E402
from prototype.oracle import threshold_round as tr  # noqa: E402

NOW = 1_796_990_000
USD = 100
BASE = 90_000 * USD
MINT_CENTS = 10_000
VAULT_HEX = hashlib.sha256(b"sfd a10 engine test vault").hexdigest()
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
HP_KEY = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113bce036f9")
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
    return stress_twap.select_attested_price(
        63_000 * USD, 44_100 * USD, 53_550 * USD, 4_646_250,
        76_500 * USD)


class EngineThresholdRoundTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = td.make_oracle_set(
            event_id="sfd-a10-engine", vault_id_hex=VAULT_HEX,
            currency="USD", maturity=NOW + 604_800, now=NOW - 3_600)
        cls.set_id, cls.pubkeys = tr.pin_terms(cls.events)

    def produce(self, **overrides):
        kwargs = dict(selection=calm(), tier="normal",
                      signer_ids=[2, 3, 5, 6, 7], purpose="mint",
                      stress_fired=False, breaker_active=False,
                      twap_end=NOW, now=NOW, **SPOTS)
        kwargs.update(overrides)
        signed, halts = tr.produce_signed_round_v2(self.events, **kwargs)
        self.assertEqual(halts, [])
        return signed

    def opened(self):
        eng = engine.Engine()
        eng.open_vault("vault-1", currency="USD",
                       mint_cents=MINT_CENTS, user_pubkey=USER_KEY,
                       hp_pubkey=HP_KEY, oracle_set_id=self.set_id,
                       tier_pubkeys=self.pubkeys)
        return eng

    def minted(self):
        eng = self.opened()
        result = eng.mint("vault-1", self.produce(), stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        return eng

    def snapshot(self, eng):
        return (eng.supply_cents("USD"), eng.fees_sats,
                eng.vault("vault-1")["status"], len(eng.journal))

    def test_pin_terms_one_set(self):
        anns = {t: ev.announcement for t, ev in self.events.items()}
        self.assertEqual(self.set_id, td.oracle_set_id(anns))
        self.assertEqual(self.pubkeys, tr.tier_pubkeys(self.events))
        self.assertNotEqual(self.pubkeys["normal"], self.pubkeys["stress"])

    def test_frost_mint_then_stress_redeem_conserves(self):
        eng = self.opened()
        rnd = self.produce()
        result = eng.mint("vault-1", rnd, stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        self.assertEqual(entry["p0_cents"], rnd["btc_usd_twap_cents"])
        self.assertEqual(entry["round_hash"], booking.round_hash(rnd))
        coll = lifecycle.collateral_sats(entry["p0_cents"], MINT_CENTS)
        self.assertEqual(entry["total_sats"], 2 * coll)
        self.assertEqual(eng.supply_cents("USD"), MINT_CENTS)

        # Breaker redeem: only the 6-of-7 stress round pays.
        stress = self.produce(selection=crash(), tier="stress",
                              signer_ids=[1, 2, 4, 5, 6, 7],
                              purpose="settlement", stress_fired=True,
                              breaker_active=True)
        self.assertEqual(stress["twap_window_seconds"], 900)
        paid = eng.redeem("vault-1", stress, stress_fired=True,
                          breaker_active=True, now=NOW)
        self.assertTrue(paid.applied, paid.failures)
        self.assertEqual(paid.entry["user_sats"] + paid.entry["hp_sats"],
                         2 * coll)
        self.assertEqual(eng.supply_cents("USD"), 0)
        self.assertEqual(eng.vault("vault-1")["status"], "settled")
        # Journal re-derivation re-judges the FROST rounds too.
        restored = engine.Engine.from_dict(eng.to_dict())
        self.assertEqual(restored.journal, eng.journal)
        self.assertEqual(restored.vault("vault-1")["status"], "settled")

    def test_roll_check_and_replay_refused(self):
        eng = self.minted()
        check = self.produce(purpose="roll_check", twap_end=NOW - 60)
        result = eng.roll_check("vault-1", check, stress_fired=False,
                                breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        before = self.snapshot(eng)
        replay = eng.redeem("vault-1", copy.deepcopy(check),
                            stress_fired=False, breaker_active=False,
                            now=NOW)
        self.assertFalse(replay.applied)
        self.assertEqual(self.snapshot(eng), before)

    def test_tamper_stale_wrong_tier_fail_closed(self):
        eng = self.minted()
        good = self.produce(purpose="settlement", twap_end=NOW - 60)
        before = self.snapshot(eng)

        forged_price = copy.deepcopy(good)
        forged_price["btc_usd_twap_cents"] += 100 * USD
        forged_sig = copy.deepcopy(good)
        forged_sig["signature"] = (
            ("0" if good["signature"][0] != "0" else "1")
            + good["signature"][1:])
        relabelled = copy.deepcopy(good)
        relabelled["threshold_tier"] = "stress"
        for name, rnd, kw in (
                ("tampered price", forged_price, {}),
                ("tampered signature", forged_sig, {}),
                ("relabelled tier", relabelled, {}),
                ("stale", good, {"now": NOW + 601}),
                # Genuine normal-tier round, breaker context: the
                # 5-of-7 aggregate must not settle.
                ("normal tier in breaker", good,
                 {"breaker_active": True})):
            args = dict(stress_fired=False, breaker_active=False, now=NOW)
            args.update(kw)
            result = eng.redeem("vault-1", rnd, **args)
            self.assertFalse(result.applied, name)
            self.assertTrue(result.failures, name)
            self.assertEqual(self.snapshot(eng), before, name)
        # Refusals burned nothing: the genuine round still settles.
        paid = eng.redeem("vault-1", good, stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertTrue(paid.applied, paid.failures)


if __name__ == "__main__":
    unittest.main()
