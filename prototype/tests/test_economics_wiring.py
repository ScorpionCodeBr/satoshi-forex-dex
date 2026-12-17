# Offline B10 wiring tests: signed spot, bonded-capacity funding
# in the insurance journal, capped mining pass-through, M8, and
# registry-checked replay. Emulation only: labelled fake chain
# view, test keys, no real funds, no network.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import attestation_v2  # noqa: E402
import economics_wiring as ew  # noqa: E402
import funding_curve  # noqa: E402
import hp_capacity as hc  # noqa: E402
import insurance  # noqa: E402
import lifecycle  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

NOW = 1_796_990_000
MATURITY = NOW + lifecycle.MATURITY_SECONDS
SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s) for t, s in TIER_SECRETS.items()}
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
HP_SECRET = (7).to_bytes(32, "big")
HP_XONLY = pubkey_from_secret(HP_SECRET).hex()
HP_KEY = bytes.fromhex("02" + HP_XONLY)
BASE = 90_000_00
MINT = 10_000_00          # 10,000 notional
CAPACITY = 10_500_00      # 95.23% utilisation after one mint


def _venues(leg, price, count=3):
    names = sorted(attestation_v2.LEG_SOURCES[leg])
    chosen = (["ecb"] + [n for n in names if n != "ecb"])[:count] \
        if leg == "eur_usd" else names[:count]
    return {n: price for n in chosen}


def signed(price=BASE, spot_usd=90_000.0, epoch=NOW, spot=True,
           tier="normal"):
    selection = stress_twap.select_attested_price(
        price, price, price, None, price)
    ecb = datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()
    rnd, halts = attestation_v2.build_round_v2(
        selection=selection, twap_end=epoch,
        btc_usd_spot_prices=_venues("btc_usd_spot", spot_usd),
        btc_eur_spot_prices=_venues("btc_eur_spot", spot_usd / 1.0801),
        eur_usd_prices=_venues("eur_usd", 1.0801),
        ecb_date=ecb, threshold_tier=tier, oracle_set_id=SET_ID,
        now=epoch, include_signed_spot=spot)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


class FakeChain:
    def __init__(self):
        self.utxos = {("cd" * 32, 0): {
            "sats": 10 ** 9, "owner_pubkey": HP_XONLY,
            "confirmations": 10, "spent": False}}

    def __call__(self, txid, vout):
        return self.utxos.get((txid, vout))


def motor(capacity=CAPACITY, valid_until=NOW + 10 * 365 * 86_400,
          register=True):
    m = ew.WiredMotor(FakeChain())
    if register:
        m.register_capacity(hc.sign_commitment(HP_SECRET, {
            "hp_pubkey": HP_XONLY, "currency": "USD",
            "leverage_class": "2x", "capacity_cents": capacity,
            "bond_txid": "cd" * 32, "bond_vout": 0,
            "valid_from": NOW - 86_400, "valid_until": valid_until,
            "sequence": 1, "mining_cap_sat_vb": 20}),
            now=NOW, price_cents_per_btc=BASE)
    m.open_vault("v1", currency="USD", mint_cents=MINT,
                 user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
                 oracle_set_id=SET_ID, tier_pubkeys=TIER_PUBKEYS)
    return m


def minted(**kw):
    m = motor(**kw)
    r = m.mint("v1", signed(), stress_fired=False,
               breaker_active=False, now=NOW)
    assert r.applied, r.failures
    return m


class TestSignedSpot(unittest.TestCase):
    def test_spot_signed_and_tamper_fails(self):
        rnd = signed(spot_usd=85_500.0)
        self.assertEqual(rnd["btc_usd_spot_cents"], 85_500_00)
        verdict = attestation_v2.validate_round_v2(
            rnd, TIER_PUBKEYS, purpose="mint", stress_fired=False,
            breaker_active=False, now=NOW)
        self.assertTrue(verdict.ok, verdict.failures)
        rnd["btc_usd_spot_cents"] = BASE
        verdict = attestation_v2.validate_round_v2(
            rnd, TIER_PUBKEYS, purpose="mint", stress_fired=False,
            breaker_active=False, now=NOW)
        self.assertFalse(verdict.ok)

    def test_legacy_spotless_still_validates_but_motor_refuses(self):
        rnd = signed(spot=False)
        self.assertTrue(attestation_v2.validate_round_v2(
            rnd, TIER_PUBKEYS, purpose="mint", stress_fired=False,
            breaker_active=False, now=NOW).ok)
        with self.assertRaises(ew.WiringError):
            motor().mint("v1", rnd, stress_fired=False,
                         breaker_active=False, now=NOW)

    def test_half_spot_pair_refused(self):
        rnd = signed()
        del rnd["btc_eur_spot_cents"]
        self.assertFalse(attestation_v2.validate_round_v2(
            rnd, TIER_PUBKEYS, purpose="mint", stress_fired=False,
            breaker_active=False, now=NOW).ok)


class TestMintAndM8(unittest.TestCase):
    def test_no_capacity_no_mint(self):
        with self.assertRaises(hc.CapacityError):
            motor(register=False).mint(
                "v1", signed(), stress_fired=False,
                breaker_active=False, now=NOW)

    def test_divergence_over_ten_percent_pauses_unburned(self):
        m = motor()
        with self.assertRaises(ew.WiringError):
            m.mint("v1", signed(spot_usd=79_000.0), stress_fired=False,
                   breaker_active=False, now=NOW)
        self.assertIsNone(m.registry.reservation("v1"))
        self.assertTrue(m.mint("v1", signed(), stress_fired=False,
                               breaker_active=False, now=NOW).applied)

    def test_m8_claws_back_to_fund(self):
        m = motor()
        before = m.keeper.fund_sats("USD")
        r = m.mint("v1", signed(spot_usd=85_500.0), stress_fired=False,
                   breaker_active=False, now=NOW)
        self.assertTrue(r.applied, r.failures)
        entry = [e for e in m.keeper.journal
                 if e["kind"] == "divergence_fee"][0]
        self.assertEqual((entry["divergence_bps"], entry["fee_bps"]),
                         (500, 400))
        coll = lifecycle.collateral_sats(BASE, MINT)
        self.assertEqual(entry["holder_pays_sats"], coll * 400 // 10_000)
        self.assertGreater(m.keeper.fund_sats("USD"), before)

    def test_inside_band_no_m8_and_class_mismatch_refused(self):
        # v1 is pinned 2x at open; restating 1.5x at mint refuses
        # (1.5x itself is wired: test_leverage_class_1_5x.py).
        m = minted()
        self.assertEqual([e for e in m.keeper.journal
                          if e["kind"] == "divergence_fee"], [])
        with self.assertRaises(ew.WiringError):
            motor().mint("v1", signed(), stress_fired=False,
                         breaker_active=False, now=NOW,
                         leverage_class="1.5x")


class TestFundingRollRedeem(unittest.TestCase):
    def test_kink_rate_above_governance_bound_without_widening_it(self):
        m = minted()
        entry = m.accrue_funding("v1", MATURITY)
        self.assertEqual(entry["utilisation_bps"],
                         MINT * 10_000 // CAPACITY)
        self.assertEqual(entry["rate_bps"], 985)
        expected, _ = insurance.stability_accrual(
            lifecycle.collateral_sats(BASE, MINT), 985,
            lifecycle.MATURITY_SECONDS)
        self.assertEqual(entry["amount_sats"], expected)
        self.assertGreater(expected, 0)
        with self.assertRaises(insurance.InsuranceError):
            m.keeper.accrue("v1", MATURITY, rate_bps=985)

    def test_expired_offers_grandfather_at_cap_not_free(self):
        m = minted(valid_until=NOW + 86_400)
        entry = m.accrue_funding("v1", MATURITY)
        self.assertEqual((entry["utilisation_bps"], entry["rate_bps"]),
                         (10_000, 1_200))

    def test_roll_settles_funding_and_caps_surcharge(self):
        m = minted()
        r = m.roll("v1", "v2", signed(epoch=MATURITY),
                   stress_fired=False, breaker_active=False,
                   now=MATURITY, actual_fee_rate_sat_vb=100)
        self.assertTrue(r.applied, r.failures)
        kinds = [e["kind"] for e in m.keeper.journal]
        self.assertIn("funding_settlement", kinds)
        settle = [e for e in m.keeper.journal
                  if e["kind"] == "funding_settlement"][0]
        self.assertEqual(settle["fund_sats"]
                         + settle["hp_claimable_sats"],
                         settle["holder_pays_sats"])
        surcharges = [e for e in m.keeper.journal
                      if e["kind"] == "mining_surcharge"]
        self.assertEqual(len(surcharges), 2)
        for e in surcharges:
            self.assertEqual(e["holder_reimburses_hp_sats"],
                             e["vsize_vb"] * 20)       # cap, not 100
            self.assertEqual(e["hp_bears_above_cap_sats"],
                             e["vsize_vb"] * 80)
            self.assertEqual(e["holder_reimburses_hp_sats"]
                             + e["hp_bears_above_cap_sats"],
                             e["miner_fee_sats"])
        self.assertIsNotNone(m.registry.reservation("v2"))
        self.assertIsNone(m.registry.reservation("v1"))
        # Legacy accrual journaled by the keeper transition charged 0.
        legacy = [e for e in m.keeper.journal if e["kind"] == "accrual"]
        self.assertTrue(all(e["amount_sats"] == 0 for e in legacy))

    def test_redeem_m8_surcharge_release_and_replay(self):
        m = minted()
        m.roll("v1", "v2", signed(epoch=MATURITY), stress_fired=False,
               breaker_active=False, now=MATURITY,
               actual_fee_rate_sat_vb=100)
        later = MATURITY + 86_400
        r = m.redeem("v2", signed(spot_usd=94_500.0, epoch=later),
                     stress_fired=False, breaker_active=False,
                     now=later, actual_fee_rate_sat_vb=10)
        self.assertTrue(r.applied, r.failures)
        self.assertIsNone(m.registry.reservation("v2"))
        m8 = [e for e in m.keeper.journal
              if e["kind"] == "divergence_fee"]
        self.assertEqual(len(m8), 1)
        self.assertEqual(m8[0]["transition"], "redeem")
        loaded = ew.WiredMotor.from_dict(m.to_dict(), FakeChain())
        self.assertEqual(loaded.keeper.fund_sats("USD"),
                         m.keeper.fund_sats("USD"))
        self.assertEqual(loaded.journal, m.journal)

    def test_forged_capacity_fails_registry_replay(self):
        m = minted()
        m.accrue_funding("v1", MATURITY)
        data = m.to_dict()
        entry = data["journal"][-1]
        entry["capacity_cents"] *= 10
        entry["entry_hash"] = ew._hash(entry)
        with self.assertRaises(ew.WiringError):
            ew.WiredMotor.from_dict(data, FakeChain())

    def test_gap_exit_frees_reservation_charges_nothing_extra(self):
        m = minted()
        r = m.gap_settle("v1", signed(price=36_000_00, spot_usd=36_000.0,
                                      epoch=NOW + 86_400),
                         stress_fired=False, breaker_active=False,
                         now=NOW + 86_400)
        self.assertTrue(r.applied, r.failures)
        self.assertIsNone(m.registry.reservation("v1"))
        kinds = [e["kind"] for e in m.keeper.journal]
        self.assertNotIn("mining_surcharge", kinds)
        self.assertNotIn("divergence_fee", kinds)
        ew.WiredMotor.from_dict(m.to_dict(), FakeChain())

    def test_booking_rejection_releases_reservation(self):
        m = motor()
        r = m.mint("v1", signed(), stress_fired=False,
                   breaker_active=True, now=NOW)
        self.assertFalse(r.applied)
        self.assertIsNone(m.registry.reservation("v1"))

    def test_divergence_truncates_toward_zero(self):
        self.assertEqual(funding_curve.signed_divergence_bps(3, 4),
                         -3_333)
        self.assertEqual(funding_curve.signed_divergence_bps(BASE,
                                                             85_500_00),
                         500)


if __name__ == "__main__":
    unittest.main()
