# Offline tests for the SFD Phase 2 engine consuming the SATBRL
# oracle leg (engine.py + brl_leg.py, WHITEPAPER.md section 3.5):
# mint/redeem execute at the live BTC/BRL spot median, gap-settle,
# roll and roll-check bind to the PTAX-derived settlement price.
#
# Every expected amount is a hand-computed literal, never the
# engine/lifecycle formula run backwards. Design rates: BTC/USD
# 90,000.00 x PTAX USD/BRL 5.68 = R$ 511,200.00 settlement fix
# (51,120,000 centavos). Live spot median R$ 513,000.00
# (51,300,000 centavos) is 180,000/51,120,000 = 35.21 bps from
# the fix -- inside the 50 bps halt, far enough that the two
# prices are distinguishable in every assertion. Vault mint is
# R$ 10,000.00 SATBRL = 1,000,000 centavos (section 3.5 vault):
#   collateral/side at live P0 = floor(1,000,000 x 10^8 /
#     51,300,000) = floor(1,949,317.79...) = 1,949,317 sats
#   total = 3,898,634 sats; mint fee 0.10% = floor(1,949.317)
#     = 1,949 sats.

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

NOW = 1_796_990_000  # 2026-12-11, the design-round clock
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
MINT_CENTS = 1_000_000      # R$ 10,000.00 SATBRL
SETTLEMENT_CENTS = 51_120_000   # 90,000.00 x 5.68, in centavos
LIVE_CENTS = 51_300_000         # live spot median, in centavos
COLLATERAL = 1_949_317
TOTAL_SATS = 3_898_634


def calm(price_usd):
    cents = price_usd * USD
    return stress_twap.select_attested_price(
        cents, cents, cents, None, cents)


def signed_brl(price_usd=90_000, live_brl=513_000.0, **overrides):
    """Signed v2 round carrying a brl_leg at the design rates
    (or a scaled crash price), live median `live_brl`."""
    scale = price_usd / 90_000
    kwargs = dict(
        selection=calm(price_usd), twap_end=NOW,
        btc_usd_spot_prices={
            "coinbase": price_usd + 10.0, "kraken": price_usd - 10.0,
            "bitstamp": float(price_usd)},
        btc_eur_spot_prices={
            "coinbase": 83_340.0 * scale, "kraken": 83_330.0 * scale,
            "bitstamp": 83_333.33 * scale},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date="2026-12-10", threshold_tier="normal",
        oracle_set_id=ORACLE_SET_ID, now=NOW,
        ptax_buy_usd_brl_micro=5_679_660,
        ptax_sell_usd_brl_micro=5_680_340, ptax_date="2026-12-11",
        btc_brl_spot_prices={"venue_a": live_brl - 100.0,
                             "venue_b": live_brl,
                             "venue_c": live_brl + 100.0})
    kwargs.update(overrides)
    rnd, halts = attestation_v2.build_round_v2(**kwargs)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS["normal"])


def signed_no_brl(**overrides):
    kwargs = dict(ptax_buy_usd_brl_micro=None,
                  ptax_sell_usd_brl_micro=None, ptax_date=None,
                  btc_brl_spot_prices=None)
    kwargs.update(overrides)
    return signed_brl(**kwargs)


def opened(currency="BRL", vault_id="vault-brl", eng=None):
    eng = eng if eng is not None else engine.Engine()
    eng.open_vault(vault_id, currency=currency,
                   mint_cents=MINT_CENTS, user_pubkey=USER_KEY,
                   hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                   tier_pubkeys=TIER_PUBKEYS)
    return eng


def minted_brl():
    eng = opened()
    result = eng.mint("vault-brl", signed_brl(), stress_fired=False,
                      breaker_active=False, now=NOW)
    assert result.applied, result.failures
    return eng


class EngineBrlTest(unittest.TestCase):
    def test_open_brl_vault_and_unknown_currency_refused(self):
        eng = opened()
        self.assertEqual(eng.vault("vault-brl")["currency"], "BRL")
        self.assertEqual(eng.vault("vault-brl")["status"], "unminted")
        with self.assertRaises(engine.EngineError):
            opened(currency="JPY", vault_id="vault-jpy", eng=eng)
        self.assertIsNone(eng.vault("vault-jpy"))

    def test_mint_prices_p0_at_live_not_settlement(self):
        eng = opened()
        rnd = signed_brl()
        self.assertEqual(
            rnd["brl_leg"]["settlement_btc_brl_cents"],
            SETTLEMENT_CENTS)
        self.assertEqual(
            rnd["brl_leg"]["mint_redeem_btc_brl_cents"], LIVE_CENTS)
        result = eng.mint("vault-brl", rnd, stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        # P0 is the live price; at the settlement fix collateral
        # would be floor(10^14 / 51,120,000) = 1,956,181 sats.
        self.assertEqual(entry["p0_cents"], LIVE_CENTS)
        self.assertEqual(entry["collateral_sats_per_side"],
                         COLLATERAL)
        self.assertEqual(entry["total_sats"], TOTAL_SATS)
        self.assertEqual(entry["mint_fee_sats"], 1_949)
        self.assertEqual(entry["issued_cents"], MINT_CENTS)
        self.assertEqual(eng.supply_cents("BRL"), MINT_CENTS)
        self.assertEqual(eng.vault("vault-brl")["p0_cents"],
                         LIVE_CENTS)

    def test_redeem_prices_at_live_not_settlement(self):
        eng = minted_brl()
        result = eng.redeem("vault-brl",
                            signed_brl(twap_end=NOW - 60),
                            stress_fired=False,
                            breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        # Live price = P0 exactly: CET step 100 (10,000 bps),
        # CET price 51,300,000. User share rounds half-up:
        # 10^14 / 51,300,000 = 1,949,317.79... -> 1,949,318;
        # HP keeps 3,898,634 - 1,949,318 = 1,949,316. Redeem
        # fee 0.10% = 1,949; net 1,947,369. (At the settlement
        # fix the CET would be step 99 -- see the roll test.)
        self.assertEqual(entry["p1_cents"], LIVE_CENTS)
        self.assertEqual(entry["cet_step"], 100)
        self.assertEqual(entry["cet_price_cents"], LIVE_CENTS)
        self.assertEqual(entry["user_sats"], 1_949_318)
        self.assertEqual(entry["hp_sats"], 1_949_316)
        self.assertEqual(entry["redeem_fee_sats"], 1_949)
        self.assertEqual(entry["user_net_sats"], 1_947_369)
        self.assertEqual(entry["burned_cents"], MINT_CENTS)
        self.assertEqual(eng.supply_cents("BRL"), 0)
        self.assertEqual(eng.vault("vault-brl")["status"],
                         "settled")

    def test_roll_check_records_settlement_price(self):
        eng = minted_brl()
        result = eng.roll_check(
            "vault-brl", signed_brl(twap_end=NOW - 60),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        # The price a roll would bind to: the PTAX fix, not
        # the live median. 51,120,000 vs P0 51,300,000 is
        # within +-30% and unmatured: not due.
        self.assertEqual(result.entry["price_cents"],
                         SETTLEMENT_CENTS)
        self.assertFalse(result.entry["roll_due"])
        self.assertEqual(eng.supply_cents("BRL"), MINT_CENTS)

    def test_roll_prices_closing_and_reopening_at_settlement(self):
        eng = minted_brl()
        later = NOW + lifecycle.MATURITY_SECONDS
        result = eng.roll(
            "vault-brl", "vault-brl-2",
            signed_brl(twap_end=later, now=later,
                       ecb_date="2026-12-17",
                       ptax_date="2026-12-17"),
            stress_fired=False, breaker_active=False, now=later)
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        # Closing CET binds to the settlement fix 51,120,000:
        # 51,120,000/51,300,000 = 9,965 bps -> nearest grid
        # step 99 (9,950 bps), CET price 51,300,000 x 0.995
        # = 51,043,500. User = round(10^14 / 51,043,500)
        # = round(1,959,112.6...) = 1,959,113; HP = 3,898,634
        # - 1,959,113 = 1,939,521. Successor reopens at the
        # fix: collateral floor(10^14 / 51,120,000)
        # = 1,956,181/side. User excess 1,959,113 - 1,956,181
        # = 2,932; HP top-up 1,956,181 - 1,939,521 = 16,660.
        # Would-be fees 0.10%: 1,959 and 1,956.
        self.assertEqual(entry["p1_cents"], SETTLEMENT_CENTS)
        self.assertEqual(entry["cet_step"], 99)
        self.assertEqual(entry["cet_price_cents"], 51_043_500)
        self.assertEqual(entry["user_sats"], 1_959_113)
        self.assertEqual(entry["hp_sats"], 1_939_521)
        self.assertEqual(entry["new_collateral_sats_per_side"],
                         1_956_181)
        self.assertEqual(entry["new_total_sats"], 3_912_362)
        self.assertEqual(entry["user_top_up_sats"], 0)
        self.assertEqual(entry["user_excess_sats"], 2_932)
        self.assertEqual(entry["hp_top_up_sats"], 16_660)
        self.assertEqual(entry["hp_excess_sats"], 0)
        self.assertEqual(entry["would_be_redeem_fee_sats"], 1_959)
        self.assertEqual(entry["would_be_mint_fee_sats"], 1_956)
        successor = eng.vault("vault-brl-2")
        self.assertEqual(successor["currency"], "BRL")
        self.assertEqual(successor["p0_cents"], SETTLEMENT_CENTS)
        self.assertEqual(successor["status"], "open")
        self.assertEqual(eng.vault("vault-brl")["status"], "rolled")
        self.assertEqual(eng.supply_cents("BRL"), MINT_CENTS)

    def test_gap_settle_below_floor_on_settlement_price(self):
        eng = minted_brl()
        # BTC/USD 40,000 x PTAX 5.68 = R$ 227,200.00 fix
        # (22,720,000 centavos), strictly below the CET floor
        # 0.5 x P0 = 25,650,000; live median R$ 228,000.00
        # (22,800,000) is 35.21 bps away and must NOT be the
        # recorded price. Whole collateral to the user side.
        result = eng.gap_settle(
            "vault-brl",
            signed_brl(price_usd=40_000, live_brl=228_000.0,
                       twap_end=NOW - 60),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        self.assertEqual(entry["p0_cents"], LIVE_CENTS)
        self.assertEqual(entry["p1_cents"], 22_720_000)
        self.assertEqual(entry["total_sats"], TOTAL_SATS)
        self.assertEqual(entry["user_sats"], TOTAL_SATS)
        self.assertEqual(entry["hp_sats"], 0)
        self.assertEqual(entry["burned_cents"], MINT_CENTS)
        self.assertEqual(eng.supply_cents("BRL"), 0)
        self.assertEqual(eng.vault("vault-brl")["status"],
                         "gap_settled")

    def test_brl_round_without_leg_refused_before_booking(self):
        eng = opened()
        rnd = signed_no_brl()
        self.assertNotIn("brl_leg", rnd)
        before = len(eng.booking_ledger)
        journal_before = len(eng.journal)
        with self.assertRaises(engine.EngineError):
            eng.mint("vault-brl", rnd, stress_fired=False,
                     breaker_active=False, now=NOW)
        # Nothing booked, nothing journaled: the round is not
        # burned and still mints a USD vault in the same engine.
        self.assertEqual(len(eng.booking_ledger), before)
        self.assertEqual(len(eng.journal), journal_before)
        self.assertEqual(eng.supply_cents("BRL"), 0)
        opened(currency="USD", vault_id="vault-usd", eng=eng)
        result = eng.mint("vault-usd", rnd, stress_fired=False,
                          breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(eng.supply_cents("USD"), MINT_CENTS)

    def test_malformed_leg_refused_before_booking(self):
        eng = minted_brl()
        for mutate in (
                lambda leg: leg.update(
                    mint_redeem_btc_brl_cents=0),
                lambda leg: leg.update(
                    settlement_btc_brl_cents=-1),
                lambda leg: leg.update(kind="sfd_brl_leg_v2"),
                # Legacy single-micro leg (side unrecorded):
                # refuses before booking, never reinterpreted.
                lambda leg: leg.update(ptax_usd_brl_micro=5_680_000),
                lambda leg: leg.pop("ptax_sell_usd_brl_micro")):
            rnd = signed_brl(twap_end=NOW - 60)
            mutate(rnd["brl_leg"])
            before = len(eng.booking_ledger)
            with self.assertRaises(engine.EngineError):
                eng.redeem("vault-brl", rnd, stress_fired=False,
                           breaker_active=False, now=NOW)
            self.assertEqual(len(eng.booking_ledger), before)
            self.assertEqual(eng.vault("vault-brl")["status"],
                             "open")
        # The settlement single-use survived: a clean round pays.
        result = eng.redeem("vault-brl",
                            signed_brl(twap_end=NOW - 120),
                            stress_fired=False,
                            breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)

    def test_replay_roundtrip_and_forged_amount_rejected(self):
        eng = minted_brl()
        later = NOW + lifecycle.MATURITY_SECONDS
        eng.roll("vault-brl", "vault-brl-2",
                 signed_brl(twap_end=later, now=later,
                            ecb_date="2026-12-17",
                            ptax_date="2026-12-17"),
                 stress_fired=False, breaker_active=False,
                 now=later)
        loaded = engine.Engine.from_dict(
            copy.deepcopy(eng.to_dict()))
        self.assertEqual(loaded.vault("vault-brl")["status"],
                         "rolled")
        self.assertEqual(loaded.vault("vault-brl-2")["p0_cents"],
                         SETTLEMENT_CENTS)
        self.assertEqual(loaded.supply_cents("BRL"), MINT_CENTS)
        # Forge the HP top-up and recompute the journal chain:
        # replay recomputes from the consumed round's
        # settlement price and still refuses.
        data = copy.deepcopy(eng.to_dict())
        data["journal"][-1]["hp_top_up_sats"] += 1
        prev = engine.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = engine._entry_hash(entry)
            prev = entry["entry_hash"]
        with self.assertRaises(engine.EngineError):
            engine.Engine.from_dict(data)


if __name__ == "__main__":
    unittest.main()
