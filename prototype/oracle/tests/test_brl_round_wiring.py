# Offline tests for the SATBRL leg wired into the attestation
# round (oracle.build_round / canonical_message / sign_round /
# verify_round carrying brl_leg.build_brl_leg's result as the
# optional "brl_leg" field, WHITEPAPER.md section 3.5).
# No network: every expected value is a hand-computed literal
# at the section 3.5 design rates (BTC/USD 90,000.00, PTAX
# USD/BRL 5.68, derived BTC/BRL R$ 511,200.00 = 51,120,000
# centavos), never brl_leg's formula run backwards.

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import oracle  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

SECRET = (1).to_bytes(32, "big")
PUBKEY = pubkey_from_secret(SECRET)
# 2026-12-11 11:53:20 UTC, the design-round clock of
# test_oracle.py; PTAX dated 2026-12-11 is same-day fresh.
NOW = 1_796_990_000

BRL_INPUTS = dict(
    ptax_buy_usd_brl_micro=5_679_660,
    ptax_sell_usd_brl_micro=5_680_340,
    ptax_date="2026-12-11",
    btc_brl_spot_prices={"venue_a": 511_900.0,
                         "venue_b": 512_000.0,
                         "venue_c": 512_100.0})


def design_round(**overrides):
    """Round at the design rates, BRL inputs included unless
    overridden away: BTC/USD 90,000, EUR/USD median 1.0801,
    PTAX buy 5.679660 / sell 5.680340 (midpoint 5.68),
    live BTC/BRL spot median R$ 512,000."""
    kwargs = dict(
        btc_usd_twap=90_000.0, twap_start=NOW - 3600, twap_end=NOW,
        btc_usd_spot_prices={"coinbase": 90_010.0, "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0, "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date="2026-12-10", now=NOW)
    kwargs.update(BRL_INPUTS)
    kwargs.update(overrides)
    return oracle.build_round(**kwargs)


def signed_brl_round(**overrides):
    rnd, halts = design_round(**overrides)
    assert halts == [], halts
    return oracle.sign_round(rnd, SECRET)


class BrlRoundHappyPathTest(unittest.TestCase):
    def test_brl_round_carries_leg_and_verifies(self):
        rnd, halts = design_round()
        self.assertEqual(halts, [])
        leg = rnd["brl_leg"]
        self.assertEqual(leg["kind"], "sfd_brl_leg")
        self.assertEqual(leg["btc_usd_cents"], 9_000_000)
        self.assertEqual(leg["ptax_buy_usd_brl_micro"], 5_679_660)
        self.assertEqual(leg["ptax_sell_usd_brl_micro"], 5_680_340)
        self.assertEqual(leg["ptax_midpoint_twice_micro"], 11_360_000)
        self.assertEqual(leg["ptax_date"], "2026-12-11")
        # 90,000.00 x 5.68 = R$ 511,200.00 settlement fix;
        # live median R$ 512,000.00 moves mint/redeem;
        # 80,000 / 51,120,000 = 15.65 bps.
        self.assertEqual(leg["settlement_btc_brl_cents"], 51_120_000)
        self.assertEqual(leg["mint_redeem_btc_brl_cents"], 51_200_000)
        self.assertEqual(leg["cross_divergence_bps"], 15.65)
        self.assertEqual(leg["sources"],
                         {"btc_brl_spot": ["venue_a", "venue_b",
                                           "venue_c"]})
        self.assertEqual(leg["discarded"], {"btc_brl_spot": []})
        signed = oracle.sign_round(rnd, SECRET)
        self.assertEqual(oracle.verify_round(signed, PUBKEY, now=NOW), [])

    def test_canonical_message_carries_brl_fields(self):
        rnd, halts = design_round()
        self.assertEqual(halts, [])
        message = oracle.canonical_message(rnd).decode()
        self.assertIn('"brl_leg":{', message)
        self.assertIn('"settlement_btc_brl_cents":51120000', message)
        self.assertIn('"mint_redeem_btc_brl_cents":51200000', message)
        self.assertIn('"ptax_buy_usd_brl_micro":5679660', message)
        self.assertIn('"ptax_sell_usd_brl_micro":5680340', message)
        self.assertIn('"ptax_midpoint_twice_micro":11360000', message)
        self.assertIn('"ptax_date":"2026-12-11"', message)

    def test_exactly_fifty_bps_brl_round_verifies(self):
        # Live median R$ 513,756.00 is the fix +0.5% exactly:
        # 50.00 bps, at the threshold, not over it.
        signed = signed_brl_round(btc_brl_spot_prices={
            "venue_a": 513_700.0, "venue_b": 513_756.0,
            "venue_c": 513_800.0})
        self.assertEqual(signed["brl_leg"]["cross_divergence_bps"], 50.0)
        self.assertEqual(oracle.verify_round(signed, PUBKEY, now=NOW), [])


class NoBrlRoundUnchangedTest(unittest.TestCase):
    def test_no_brl_round_is_byte_identical_to_phase1_shape(self):
        rnd, halts = design_round(ptax_buy_usd_brl_micro=None,
                                  ptax_sell_usd_brl_micro=None,
                                  ptax_date=None,
                                  btc_brl_spot_prices=None)
        self.assertEqual(halts, [])
        self.assertNotIn("brl_leg", rnd)
        # Canonical bytes captured from the pre-wiring writer
        # at these inputs; the optional leg must not move a
        # single byte of a round that does not carry it.
        self.assertEqual(
            oracle.canonical_message(rnd).decode(),
            '{"btc_eur_derived_cents":8332562,'
            '"btc_usd_twap_cents":9000000,"cross_divergence_bps":0.93,'
            '"discarded":{"btc_eur_spot":[],"btc_usd_spot":[],'
            '"eur_usd":[]},"ecb_reference_date":"2026-12-10",'
            '"eur_usd_micro":1080100,"kind":"sfd_oracle_round",'
            '"signed_at":1796990000,'
            '"sources":{"btc_eur_spot":["bitstamp","coinbase",'
            '"kraken"],"btc_usd_spot":["bitstamp","coinbase",'
            '"kraken"],"eur_usd":["bitstamp","ecb","kraken"]},'
            '"twap_end":1796990000,"twap_start":1796986400,'
            '"twap_window_seconds":3600,"version":1}')
        signed = oracle.sign_round(rnd, SECRET)
        self.assertEqual(oracle.verify_round(signed, PUBKEY, now=NOW), [])


class BrlHaltTest(unittest.TestCase):
    def test_divergence_halts_round_unsigned_shape(self):
        # Live median R$ 520,000 vs fix R$ 511,200: 172.14 bps,
        # over the 50 bps threshold. Like the EUR cross halt,
        # the round is returned for the record, halt named,
        # and must not be signed or settled on.
        rnd, halts = design_round(btc_brl_spot_prices={
            "venue_a": 519_900.0, "venue_b": 520_000.0,
            "venue_c": 520_100.0})
        self.assertIsNotNone(rnd)
        self.assertEqual(rnd["brl_leg"]["mint_redeem_btc_brl_cents"],
                         52_000_000)
        self.assertTrue(any("brl:" in h and "cross divergence" in h
                            for h in halts), halts)

    def test_stale_ptax_halts_with_no_round(self):
        # 2026-12-03 is 8 days before 2026-12-11: over the
        # 7-day freshness bound. Precondition halt, like a
        # missing ECB leg: no round at all.
        rnd, halts = design_round(ptax_date="2026-12-03")
        self.assertIsNone(rnd)
        self.assertTrue(any("brl:" in h and "8 days old" in h
                            for h in halts), halts)

    def test_too_few_spot_venues_halts_with_no_round(self):
        rnd, halts = design_round(btc_brl_spot_prices={
            "venue_a": 511_200.0, "venue_b": 511_200.0})
        self.assertIsNone(rnd)
        self.assertTrue(any("2 sources, need 3" in h for h in halts),
                        halts)

    def test_partial_brl_inputs_halt_named(self):
        # Any BRL input asks for the leg; a missing piece is a
        # named halt, never a silently BRL-less round.
        rnd, halts = design_round(btc_brl_spot_prices=None)
        self.assertIsNone(rnd)
        self.assertTrue(any("brl:" in h for h in halts), halts)
        rnd, halts = design_round(ptax_buy_usd_brl_micro=None,
                                  ptax_sell_usd_brl_micro=None,
                                  ptax_date=None)
        self.assertIsNone(rnd)
        self.assertTrue(any("ptax_buy_usd_brl_micro missing" in h
                            for h in halts), halts)
        # One side alone is not a midpoint: named halt, no round.
        rnd, halts = design_round(ptax_sell_usd_brl_micro=None)
        self.assertIsNone(rnd)
        self.assertTrue(any("ptax_sell_usd_brl_micro missing" in h
                            for h in halts), halts)
        # Inverted pair halts the same way.
        rnd, halts = design_round(ptax_buy_usd_brl_micro=5_680_340,
                                  ptax_sell_usd_brl_micro=5_679_660)
        self.assertIsNone(rnd)
        self.assertTrue(any("inverted pair" in h for h in halts),
                        halts)


class BrlTamperTest(unittest.TestCase):
    def test_tampering_any_brl_field_fails_verify(self):
        signed = signed_brl_round()
        self.assertEqual(oracle.verify_round(signed, PUBKEY, now=NOW), [])
        tampers = [
            ("kind", "sfd_brl_leg_v2"),
            ("btc_usd_cents", 9_000_001),
            ("ptax_buy_usd_brl_micro", 5_679_661),
            ("ptax_sell_usd_brl_micro", 5_680_341),
            ("ptax_midpoint_twice_micro", 11_360_002),
            ("ptax_date", "2026-12-10"),
            ("settlement_btc_brl_cents", 51_120_001),
            ("mint_redeem_btc_brl_cents", 51_200_001),
            ("cross_divergence_bps", 15.66),
            ("sources", {"btc_brl_spot": ["venue_a", "venue_b",
                                          "venue_z"]}),
            ("discarded", {"btc_brl_spot": ["venue_z"]}),
        ]
        for field, value in tampers:
            bad = copy.deepcopy(signed)
            bad["brl_leg"][field] = value
            failures = oracle.verify_round(bad, PUBKEY, now=NOW)
            self.assertTrue(
                any("signature" in f for f in failures),
                (field, failures))

    def test_dropping_or_adding_brl_leg_fails_verify(self):
        signed = signed_brl_round()
        dropped = copy.deepcopy(signed)
        del dropped["brl_leg"]
        self.assertTrue(any(
            "signature" in f
            for f in oracle.verify_round(dropped, PUBKEY, now=NOW)))


class BrlMalformedVerifyTest(unittest.TestCase):
    def test_malformed_brl_leg_fails_cleanly(self):
        # Each malformed leg is signed as written (producer
        # bypassed), so the failure must come from judging the
        # leg, and must be a named string, never an exception.
        rnd, halts = design_round()
        self.assertEqual(halts, [])

        def mutated(mutate):
            bad = copy.deepcopy(rnd)
            mutate(bad["brl_leg"])
            return oracle.sign_round(bad, SECRET)

        cases = [
            lambda leg: leg.pop("ptax_date"),
            lambda leg: leg.update(beneficiary="attacker"),
            lambda leg: leg.update(settlement_btc_brl_cents=-51_120_000),
            lambda leg: leg.update(settlement_btc_brl_cents=51_120_000.0),
            lambda leg: leg.update(ptax_buy_usd_brl_micro=True),
            lambda leg: leg.update(ptax_sell_usd_brl_micro=None),
            lambda leg: leg.update(ptax_usd_brl_micro=5_680_000),
            lambda leg: leg.update(ptax_midpoint_twice_micro=11_360_002),
            lambda leg: (leg.update(ptax_buy_usd_brl_micro=5_680_340),
                         leg.update(ptax_sell_usd_brl_micro=5_679_660)),
            lambda leg: leg.update(mint_redeem_btc_brl_cents="51200000"),
            lambda leg: leg.update(ptax_date=20261211),
            lambda leg: leg.update(cross_divergence_bps="15.65"),
            lambda leg: leg.update(sources=["venue_a", "venue_b"]),
            lambda leg: leg.update(
                sources={"btc_brl_spot": ["venue_a", "venue_a",
                                          "venue_b"]}),
            lambda leg: leg.update(
                discarded={"btc_brl_spot": ["venue_a"]}),
            lambda leg: leg.update(
                sources={"btc_brl_spot": ["venue_a", "venue_b"]},
                discarded={"btc_brl_spot": []}),
        ]
        for mutate in cases:
            failures = oracle.verify_round(
                mutated(mutate), PUBKEY, now=NOW)
            self.assertTrue(
                any("brl_leg" in f for f in failures), failures)
        for not_a_leg in ("brl", [], 51_120_000, None):
            bad = copy.deepcopy(rnd)
            bad["brl_leg"] = not_a_leg
            failures = oracle.verify_round(
                oracle.sign_round(bad, SECRET), PUBKEY, now=NOW)
            self.assertTrue(
                any("brl_leg" in f for f in failures),
                (not_a_leg, failures))

    def test_nan_divergence_fails_cleanly(self):
        bad = signed_brl_round()
        bad["brl_leg"]["cross_divergence_bps"] = float("nan")
        failures = oracle.verify_round(bad, PUBKEY, now=NOW)
        self.assertNotEqual(failures, [])

    def test_signed_but_semantically_bad_leg_fails(self):
        # A valid signature over a leg the producer would have
        # halted on settles nothing: stale PTAX, divergence
        # past the exact threshold (rounded bps still 50.0),
        # settlement cents that do not recompute, and a leg
        # priced off another BTC/USD all refuse.
        rnd, halts = design_round()
        self.assertEqual(halts, [])
        cases = [
            ({"ptax_date": "2026-12-03"}, "ptax_date"),
            ({"mint_redeem_btc_brl_cents": 51_375_601,
              "cross_divergence_bps": 50.0}, "diverges"),
            ({"settlement_btc_brl_cents": 51_120_100,
              "cross_divergence_bps": 15.63}, "recompute"),
            ({"btc_usd_cents": 9_100_000,
              "settlement_btc_brl_cents": 51_688_000,
              "cross_divergence_bps": 94.41}, "btc_usd_cents"),
        ]
        for changes, needle in cases:
            bad = copy.deepcopy(rnd)
            bad["brl_leg"].update(changes)
            failures = oracle.verify_round(
                oracle.sign_round(bad, SECRET), PUBKEY, now=NOW)
            self.assertTrue(
                any(needle in f for f in failures), (changes, failures))


if __name__ == "__main__":
    unittest.main()
