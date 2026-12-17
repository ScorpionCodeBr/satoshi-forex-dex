# Offline tests for the SFD Phase 2 attestation format v2
# (attestation_v2.py). Pure module, no network, not wired into
# Phase 1 signing: a v2 round must fail v1 verification and the
# reverse, so the formats cannot be confused.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import attestation_v2  # noqa: E402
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
    """Stress-TWAP selection at the design base. The -30% crash
    hour attests $66,375 over 900s (stress_twap worked example)."""
    if stress and breaker:
        # Second crash hour: 1-hour TWAP $53,550 is -30% against
        # the previous hour's $76,500, so the breaker fires too.
        return stress_twap.select_attested_price(
            63_000 * USD, 44_100 * USD, 53_550 * USD, 4_646_250,
            76_500 * USD)
    if stress:
        return stress_twap.select_attested_price(
            BASE, 63_000 * USD, 76_500 * USD, 66_375 * USD, BASE)
    return stress_twap.select_attested_price(
        BASE, 92_000 * USD, 91_000 * USD, None,
        70_000 * USD if breaker else BASE)


def amm_selection(stress=False, breaker=False):
    # amm_rate attests the 5-minute TWAP (whitepaper section 5):
    # same attested price as the hourly selection, produced by
    # the real 300s selector over a flat grid window. (This
    # fixture used to forge it by replacing the hourly
    # selection's window with 300; selections are spec-shaped
    # values now and refuse that.)
    price = selection(stress, breaker).attested_price_cents
    end = NOW - (NOW % 60)
    return stress_twap.select_amm_rate(
        [(end - 300 + 60 * i, price) for i in range(6)])


def build(sel=None, tier="normal", **overrides):
    sel = sel if sel is not None else selection()
    kwargs = dict(
        selection=sel,
        # A selection that carries bounds signs its own end
        # (NOW is off the amm_rate minute grid); the hourly
        # selection carries none and keeps NOW.
        twap_end=getattr(sel, "twap_end", NOW),
        btc_usd_spot_prices={"coinbase": 90_010.0, "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0, "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date="2026-12-10", threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=NOW)
    kwargs.update(overrides)
    return attestation_v2.build_round_v2(**kwargs)


def signed(sel=None, tier="normal", sign_tier=None, **overrides):
    rnd, halts = build(sel, tier, **overrides)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[sign_tier or tier])


def validate(rnd, purpose="settlement", stress=False, breaker=False,
             now=NOW):
    return attestation_v2.validate_round_v2(
        rnd, TIER_PUBKEYS, purpose=purpose, stress_fired=stress,
        breaker_active=breaker, now=now)


class NormalRoundTest(unittest.TestCase):
    def test_normal_round_builds_signs_and_validates(self):
        rnd = signed()
        self.assertEqual(rnd["version"], 2)
        self.assertEqual(rnd["twap_window_seconds"], 3600)
        self.assertEqual(rnd["btc_usd_twap_cents"], 91_000 * USD)
        verdict = validate(rnd)
        self.assertTrue(verdict.ok, verdict.failures)
        self.assertEqual(verdict.tier, "normal")
        self.assertEqual(verdict.window_seconds, 3600)

    def test_v2_round_fails_v1_verification(self):
        # Format confusion must be impossible in both directions.
        failures = oracle.verify_round(
            signed(), TIER_PUBKEYS["normal"], now=NOW)
        self.assertTrue(failures)

    def test_v1_round_fails_v2_validation(self):
        rnd, halts = oracle.build_round(
            btc_usd_twap=90_000.0, twap_start=NOW - 3600, twap_end=NOW,
            btc_usd_spot_prices={"coinbase": 90_010.0, "kraken": 89_990.0,
                                 "bitstamp": 90_000.0},
            btc_eur_spot_prices={"coinbase": 83_340.0, "kraken": 83_330.0,
                                 "bitstamp": 83_333.33},
            eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                            "bitstamp": 1.0801},
            ecb_date="2026-12-10", now=NOW)
        self.assertEqual(halts, [])
        verdict = validate(oracle.sign_round(rnd, TIER_SECRETS["normal"]))
        self.assertFalse(verdict.ok)


class StressWindowTest(unittest.TestCase):
    def test_first_crash_hour_900s_normal_tier_validates(self):
        # Stress without breaker: shortened window, 5-of-7 is
        # enough (the two 20% triggers are independent).
        sel = selection(stress=True)
        self.assertTrue(sel.stress)
        self.assertFalse(sel.breaker_active)
        rnd = signed(sel)
        self.assertEqual(rnd["twap_window_seconds"], 900)
        self.assertEqual(rnd["btc_usd_twap_cents"], 66_375 * USD)
        self.assertEqual(rnd["twap_start"], NOW - 900)
        # Derived cross recomputes off the shortened BTC/USD leg.
        self.assertEqual(
            rnd["btc_eur_derived_cents"],
            oracle.derived_btc_eur_cents(66_375 * USD, rnd["eur_usd_micro"]))
        verdict = validate(rnd, stress=True)
        self.assertTrue(verdict.ok, verdict.failures)

    def test_900s_in_calm_hour_refuses(self):
        verdict = validate(signed(selection(stress=True)), stress=False)
        self.assertFalse(verdict.ok)
        self.assertTrue(any("900" in f for f in verdict.failures))

    def test_3600s_in_stress_hour_refuses(self):
        # The lagged window in a stress hour is the loss the
        # decision removes; signing it anyway must not book.
        verdict = validate(signed(), stress=True)
        self.assertFalse(verdict.ok)

    def test_roll_check_and_mint_share_the_window_rule(self):
        rnd = signed(selection(stress=True))
        for purpose in ("roll_check", "mint"):
            verdict = validate(rnd, purpose=purpose, stress=True)
            self.assertTrue(verdict.ok, (purpose, verdict.failures))


class AmmRateWindowTest(unittest.TestCase):
    """Whitepaper section 5: AMM re-centring uses a 5-minute
    TWAP; settlement/roll keep the 1-hour (900s stress) rule."""

    def test_builder_accepts_300s_selection_spanning_300(self):
        rnd, halts = build(amm_selection())
        self.assertEqual(halts, [])
        self.assertEqual(rnd["twap_window_seconds"], 300)
        self.assertEqual(rnd["twap_end"] - rnd["twap_start"], 300)
        self.assertEqual(attestation_v2.AMM_RATE_WINDOW_SECONDS, 300)

    def test_300s_amm_rate_validates_calm_and_stress_fired(self):
        calm = validate(signed(amm_selection()), purpose="amm_rate")
        self.assertTrue(calm.ok, calm.failures)
        self.assertEqual(calm.tier, "normal")
        self.assertEqual(calm.window_seconds, 300)
        # Stress fired does not change the amm_rate window; the
        # breaker still raises the tier (existing rule).
        stress = validate(
            signed(amm_selection(stress=True, breaker=True),
                   tier="stress"),
            purpose="amm_rate", stress=True, breaker=True)
        self.assertTrue(stress.ok, stress.failures)
        self.assertEqual(stress.tier, "stress")

    def test_3600s_and_900s_amm_rate_refuse(self):
        for sel, stress in ((selection(), False),
                            (selection(stress=True), True)):
            verdict = validate(signed(sel), purpose="amm_rate",
                               stress=stress)
            self.assertFalse(verdict.ok, sel.window_seconds)
            self.assertTrue(any("5-minute" in f and "300" in f
                                for f in verdict.failures),
                            verdict.failures)

    def test_settlement_and_mint_window_rule_unchanged(self):
        # 3600s calm settlement still validates; a 300s round
        # presented for settlement or mint refuses.
        self.assertTrue(validate(signed()).ok)
        for purpose in ("settlement", "mint", "roll_check"):
            verdict = validate(signed(amm_selection()),
                               purpose=purpose)
            self.assertFalse(verdict.ok, purpose)
            self.assertTrue(any("3600" in f
                                for f in verdict.failures),
                            (purpose, verdict.failures))


class BreakerTierTest(unittest.TestCase):
    def test_breaker_settlement_requires_stress_tier(self):
        sel = selection(stress=True, breaker=True)
        self.assertTrue(sel.breaker_active)
        normal = validate(signed(sel), stress=True, breaker=True)
        self.assertFalse(normal.ok)
        self.assertTrue(any("6-of-7" in f for f in normal.failures))
        stress = validate(signed(sel, tier="stress"),
                          stress=True, breaker=True)
        self.assertTrue(stress.ok, stress.failures)
        self.assertEqual(stress.tier, "stress")

    def test_breaker_amm_rate_requires_stress_tier(self):
        # The AMM centre moves on amm_rate rounds; during a
        # breaker that is stress-tier-only, like settlement,
        # and the failure names the purpose.
        sel = amm_selection(stress=True, breaker=True)
        normal = validate(signed(sel), purpose="amm_rate",
                          stress=True, breaker=True)
        self.assertFalse(normal.ok)
        self.assertTrue(any("amm_rate" in f and "6-of-7" in f
                            for f in normal.failures))
        stress = validate(signed(sel, tier="stress"),
                          purpose="amm_rate", stress=True,
                          breaker=True)
        self.assertTrue(stress.ok, stress.failures)
        # Outside a breaker the normal tier centres the pool.
        calm = validate(signed(amm_selection()), purpose="amm_rate")
        self.assertTrue(calm.ok, calm.failures)

    def test_breaker_pauses_mint_at_any_tier(self):
        sel = selection(breaker=True)
        for tier in ("normal", "stress"):
            verdict = validate(signed(sel, tier=tier), purpose="mint",
                               breaker=True)
            self.assertFalse(verdict.ok, tier)
            self.assertTrue(any("paused" in f for f in verdict.failures))

    def test_stress_tier_outside_breaker_is_accepted(self):
        verdict = validate(signed(tier="stress"))
        self.assertTrue(verdict.ok, verdict.failures)
        self.assertEqual(verdict.tier, "stress")


class TierProofTest(unittest.TestCase):
    def test_claimed_tier_must_match_verifying_key(self):
        # Label says stress, normal key signed: the label proves
        # nothing, the key decides.
        rnd = signed(tier="stress", sign_tier="normal")
        verdict = validate(rnd)
        self.assertFalse(verdict.ok)
        self.assertTrue(any("claimed" in f for f in verdict.failures))

    def test_signer_count_field_rejected(self):
        rnd = signed()
        rnd["signer_count"] = 7
        rnd = oracle.sign_round(rnd, TIER_SECRETS["normal"])
        verdict = validate(rnd)
        self.assertFalse(verdict.ok)

    def test_unknown_tier_and_bad_set_id_refuse(self):
        rnd, halts = build(tier="fallback")
        self.assertIsNone(rnd)
        self.assertTrue(any("threshold_tier" in h for h in halts))
        rnd, halts = build(oracle_set_id="XYZ")
        self.assertIsNone(rnd)
        self.assertTrue(any("oracle_set_id" in h for h in halts))


class RoundIntegrityTest(unittest.TestCase):
    def test_tampered_derived_cross_refuses(self):
        rnd = signed()
        rnd["btc_eur_derived_cents"] += 1
        rnd = oracle.sign_round(rnd, TIER_SECRETS["normal"])
        self.assertFalse(validate(rnd).ok)

    def test_stale_window_refuses(self):
        self.assertFalse(validate(signed(), now=NOW + 601).ok)

    def test_cross_divergence_halts_unsigned(self):
        rnd, halts = build(btc_eur_spot_prices={
            "coinbase": 80_000.0, "kraken": 80_010.0,
            "bitstamp": 79_990.0})
        self.assertTrue(any("divergence" in h for h in halts), halts)

    def test_missing_ecb_halts_unsigned(self):
        rnd, halts = build(eur_usd_prices={"kraken": 1.0800,
                                           "bitstamp": 1.0801})
        self.assertIsNone(rnd)
        self.assertTrue(any("ECB" in h for h in halts))

    def test_bad_context_refuses(self):
        rnd = signed()
        verdict = attestation_v2.validate_round_v2(
            rnd, TIER_PUBKEYS, purpose="redeem", stress_fired=False,
            breaker_active=False, now=NOW)
        self.assertFalse(verdict.ok)
        verdict = attestation_v2.validate_round_v2(
            rnd, TIER_PUBKEYS, purpose="settlement", stress_fired=1,
            breaker_active=False, now=NOW)
        self.assertFalse(verdict.ok)


class TwapEndBoundsTest(unittest.TestCase):
    """The signed window must be the window the price was
    computed over. An amm_rate selection carries its validated
    bounds (stress_twap.AmmRateSelection), so the builder must
    refuse to sign that price under any other twap_end; and
    twap_end itself is a strict epoch int, never coerced."""

    def test_amm_price_cannot_be_signed_under_another_window(self):
        sel = amm_selection()
        for forged in (sel.twap_end - 300, NOW, sel.twap_end + 60):
            # NOW is 20s past the minute grid, so it is not the
            # selection's end either -- the old builder signed
            # exactly this mismatch in this file's fixtures.
            self.assertNotEqual(forged, sel.twap_end)
            rnd, halts = build(sel, twap_end=forged)
            self.assertIsNone(rnd, forged)
            self.assertTrue(any("twap_end" in h for h in halts), halts)

    def test_matching_amm_bounds_build_and_validate(self):
        sel = amm_selection()
        rnd, halts = build(sel, twap_end=sel.twap_end)
        self.assertEqual(halts, [])
        self.assertEqual((rnd["twap_start"], rnd["twap_end"]),
                         (sel.twap_start, sel.twap_end))
        verdict = validate(oracle.sign_round(rnd, TIER_SECRETS["normal"]),
                           purpose="amm_rate")
        self.assertTrue(verdict.ok, verdict.failures)

    def test_carried_bounds_that_do_not_span_the_window_halt(self):
        # A duck-typed selection whose bounds span 299s under a
        # 300s label is not signed just because its end matches.
        from types import SimpleNamespace
        sel = amm_selection()
        forged = SimpleNamespace(
            attested_price_cents=sel.attested_price_cents,
            window_seconds=300, twap_start=sel.twap_end - 299,
            twap_end=sel.twap_end)
        rnd, halts = build(forged, twap_end=sel.twap_end)
        self.assertIsNone(rnd)
        self.assertTrue(any("twap" in h for h in halts), halts)

    def test_twap_end_is_a_strict_int_never_coerced(self):
        class Epoch(int):
            pass
        for bad in (True, float(NOW), NOW + 0.5, str(NOW), None,
                    Epoch(NOW)):
            for sel in (selection(), amm_selection()):
                rnd, halts = build(sel, twap_end=bad)
                self.assertIsNone(rnd, (bad, sel.window_seconds))
                self.assertTrue(any("twap_end" in h for h in halts),
                                (bad, halts))

    def test_huge_twap_end_halts_without_crashing(self):
        # 10**5000 exceeds the int-to-string digit limit; the
        # halt message must stay bounded, not raise.
        rnd, halts = build(twap_end=10 ** 5000)
        self.assertIsNone(rnd)
        self.assertTrue(halts)
        self.assertTrue(all(len(h) < 300 for h in halts), halts)

    def test_window_that_has_not_closed_halts(self):
        # validate_round_v2 refuses twap_end in the future and
        # signed_at before twap_end; the builder signs at now,
        # so it must not produce that round in the first place.
        rnd, halts = build(twap_end=NOW + 60)
        self.assertIsNone(rnd)
        self.assertTrue(any("future" in h or "closed" in h
                            for h in halts), halts)
        rnd, halts = build(twap_end=NOW)
        self.assertEqual(halts, [])

    def test_stress_selection_without_bounds_still_builds(self):
        # Honest limit: StressTwapSelection carries no bounds, so
        # the builder can only judge twap_end's type and that the
        # window has closed -- which hour the hourly price came
        # from stays the caller's responsibility.
        sel = selection(stress=True)
        self.assertFalse(hasattr(sel, "twap_end"))
        rnd, halts = build(sel, twap_end=NOW)
        self.assertEqual(halts, [])
        self.assertEqual((rnd["twap_start"], rnd["twap_end"]),
                         (NOW - 900, NOW))


if __name__ == "__main__":
    unittest.main()
