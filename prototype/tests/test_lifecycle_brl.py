# Offline tests for the SFD Phase 2 lifecycle/Rust currency
# widening (lifecycle.py + cli.py, WHITEPAPER.md section 3.5):
# BRL joins lifecycle.CURRENCIES (tag 0x42, terms.rs
# Currency::Brl), an attested mint's P0 is the round brl_leg's
# live BTC/BRL spot median, settle/roll bind to the PTAX-derived
# settlement price, and a BRL transition against a leg-less or
# malformed-leg round refuses before anything is journaled.
#
# Every expected amount is a hand-computed literal, never the
# lifecycle formula run backwards. Design rates: BTC/USD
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
# Settle/roll at the fix from that mint:
#   exact user = round-half-up(10^14 / 51,120,000)
#     = round-half-up(1,956,181.64...) = 1,956,182 sats,
#     exact HP = 3,898,634 - 1,956,182 = 1,942,452.
#   CET grid: fix/P0 = 51,120,000/51,300,000 = 284/285
#     = 9,964.91 bps -> nearest 0.5% step is step 99 (9,950 bps,
#     price 51,300,000 x 0.995 = 51,043,500 centavos);
#     CET user = round-half-up(10^14 / 51,043,500)
#     = round-half-up(1,959,113.14...) = 1,959,113,
#     CET HP = 3,898,634 - 1,959,113 = 1,939,521,
#     grid deviation = 1,959,113 - 1,956,182 = 2,931 sats.
#   redeem fee 0.10% of CET user = floor(1,959.113) = 1,959,
#     user net = 1,959,113 - 1,959 = 1,957,154.
#   roll successor collateral at the fix
#     = floor(10^14 / 51,120,000) = 1,956,181 sats/side;
#     HP top-up = 1,956,181 - 1,939,521 = 16,660,
#     user excess = 1,959,113 - 1,956,181 = 2,932.

import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import lifecycle  # noqa: E402
import oracle  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

SECRET = (9).to_bytes(32, "big")
PUBKEY = pubkey_from_secret(SECRET)
NOW = 1_796_990_000  # 2026-12-11, the design-round clock
# Compressed pubkeys of secrets 1 and 2 (same fixtures as sfd-vault).
USER_PK = bytes.fromhex(
    "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798")
HP_PK = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")

MINT_CENTS = 1_000_000          # R$ 10,000.00 SATBRL
SETTLEMENT_CENTS = 51_120_000   # 90,000.00 x 5.68, in centavos
LIVE_CENTS = 51_300_000         # live spot median, in centavos
COLLATERAL = 1_949_317
TOTAL_SATS = 3_898_634


def signed_round(now=NOW, btc_usd=90_000.0, live_brl=513_000.0,
                 ecb_date="2026-12-10", ptax_date="2026-12-11",
                 with_brl=True):
    """Clean signed v1 round at the design rates (or a scaled
    BTC/USD with the live BRL median given), with or without the
    brl_leg."""
    btc_eur = btc_usd / 1.08
    kwargs = {}
    if with_brl:
        kwargs = dict(
            ptax_buy_usd_brl_micro=5_679_660,
            ptax_sell_usd_brl_micro=5_680_340, ptax_date=ptax_date,
            btc_brl_spot_prices={"venue_a": live_brl - 100.0,
                                 "venue_b": live_brl,
                                 "venue_c": live_brl + 100.0})
    rnd, halts = oracle.build_round(
        btc_usd_twap=btc_usd, twap_start=now - 3600, twap_end=now,
        btc_usd_spot_prices={"coinbase": btc_usd, "kraken": btc_usd,
                             "bitstamp": btc_usd},
        btc_eur_spot_prices={"coinbase": btc_eur, "kraken": btc_eur,
                             "bitstamp": btc_eur},
        eur_usd_prices={"ecb": 1.08, "kraken": 1.08,
                        "bitstamp": 1.08},
        ecb_date=ecb_date, now=now, **kwargs)
    assert not halts, halts
    return oracle.sign_round(rnd, SECRET)


class LifecycleBrlTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.jsonl"
        self.ledger = lifecycle.Ledger(self.path)
        self.ledger.pin_oracle(PUBKEY)

    def tearDown(self):
        self.tmp.cleanup()

    def mint_brl_attested(self):
        return lifecycle.mint(
            self.ledger, currency="BRL", p0_cents=LIVE_CENTS,
            mint_cents=MINT_CENTS, user_pubkey=USER_PK,
            hp_pubkey=HP_PK, created_at=NOW,
            attestation=signed_round(), oracle_pubkey=PUBKEY, now=NOW)

    def assert_ledger_unchanged(self, entries_before, bytes_before):
        self.assertEqual(len(self.ledger.entries), entries_before)
        self.assertEqual(self.path.read_bytes(), bytes_before)

    def snapshot(self):
        return len(self.ledger.entries), self.path.read_bytes()

    def test_currency_set_and_vault_id_cross_language_literal(self):
        self.assertEqual(lifecycle.CURRENCIES,
                         {"USD": 0x55, "EUR": 0x45, "BRL": 0x42})
        # Cross-language pinned vector: sha256(user || hp || 0x42
        # || 51,300,000 || 1,000,000 || 1,700,000,000), integers
        # big-endian u64. The same literal is pinned in Rust
        # (terms.rs satbrl_prototype) and oracle/dlc.vault_id
        # agrees; a tag drift on any side breaks this.
        self.assertEqual(
            lifecycle.vault_id_hex(USER_PK, HP_PK, "BRL", LIVE_CENTS,
                                   MINT_CENTS, 1_700_000_000),
            "fa601e61f604e028dbf18d47602d496d6088526733d73a2dc4d0348869e0040b")

    def test_attested_mint_p0_is_live_spot_not_ptax_fix(self):
        rnd = signed_round()
        self.assertEqual(rnd["brl_leg"]["settlement_btc_brl_cents"],
                         SETTLEMENT_CENTS)
        self.assertEqual(rnd["brl_leg"]["mint_redeem_btc_brl_cents"],
                         LIVE_CENTS)
        # P0 at the PTAX fix is refused: mint executes at the live
        # quote (section 3.5), the fix only fixes what is owed.
        before = self.snapshot()
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.mint(
                self.ledger, currency="BRL",
                p0_cents=SETTLEMENT_CENTS, mint_cents=MINT_CENTS,
                user_pubkey=USER_PK, hp_pubkey=HP_PK, created_at=NOW,
                attestation=rnd, oracle_pubkey=PUBKEY, now=NOW)
        self.assert_ledger_unchanged(*before)
        entry = self.mint_brl_attested()
        self.assertEqual(entry["currency"], "BRL")
        self.assertEqual(entry["p0_cents"], LIVE_CENTS)
        self.assertEqual(entry["p0_source"], "oracle-attestation")
        self.assertEqual(entry["collateral_sats_per_side"], COLLATERAL)
        self.assertEqual(entry["total_sats"], TOTAL_SATS)
        self.assertEqual(entry["mint_fee_sats"], 1_949)
        self.assertEqual(entry["maturity"], NOW + 604_800)
        self.assertEqual(self.ledger.mint_record_mismatches(), [])

    def test_settle_at_ptax_fix_exact_sats(self):
        vault = self.mint_brl_attested()
        entry = lifecycle.settle(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(), oracle_pubkey=PUBKEY, now=NOW)
        s = entry["settlement"]
        # The fix, not the live median the mint bound to.
        self.assertEqual(s["attested_price_cents"], SETTLEMENT_CENTS)
        self.assertEqual(s["cet_step"], 99)
        self.assertEqual(s["cet_price_cents"], 51_043_500)
        self.assertEqual((s["user_sats"], s["hp_sats"]),
                         (1_959_113, 1_939_521))
        self.assertEqual((s["exact_user_sats"], s["exact_hp_sats"]),
                         (1_956_182, 1_942_452))
        self.assertEqual(s["grid_deviation_sats"], 2_931)
        self.assertEqual(s["redeem_fee_sats"], 1_959)
        self.assertEqual(s["user_net_sats"], 1_957_154)
        self.assertEqual(entry["currency"], "BRL")
        state = self.ledger.vaults()[vault["vault_id"]]
        self.assertEqual(state["status"], "settled")
        # Replay re-derives the BRL close from the recorded price.
        reloaded = lifecycle.Ledger(self.path)
        self.assertEqual(reloaded.mint_record_mismatches(), [])
        self.assertEqual(reloaded.close_record_mismatches(), [])
        self.assertEqual(
            reloaded.vaults()[vault["vault_id"]]["status"], "settled")

    def test_roll_at_maturity_reopens_at_ptax_fix(self):
        vault = self.mint_brl_attested()
        roll_now = NOW + 604_800  # 2026-12-18, maturity
        entry = lifecycle.roll(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(now=roll_now,
                                     ecb_date="2026-12-17",
                                     ptax_date="2026-12-18"),
            oracle_pubkey=PUBKEY, now=roll_now)
        s = entry["settlement"]
        self.assertEqual(s["attested_price_cents"], SETTLEMENT_CENTS)
        self.assertEqual((s["user_sats"], s["hp_sats"]),
                         (1_959_113, 1_939_521))
        # Successor reopens at the fix, not the live median.
        self.assertEqual(entry["new_p0_cents"], SETTLEMENT_CENTS)
        self.assertEqual(entry["new_collateral_sats_per_side"],
                         1_956_181)
        self.assertEqual(entry["hp_top_up_sats"], 16_660)
        self.assertEqual(entry["hp_excess_sats"], 0)
        self.assertEqual(entry["user_top_up_sats"], 0)
        self.assertEqual(entry["user_excess_sats"], 2_932)
        successor = self.ledger.vaults()[entry["new_vault_id"]]
        self.assertEqual(successor["status"], "open")
        self.assertEqual(successor["currency"], "BRL")
        self.assertEqual(successor["p0_cents"], SETTLEMENT_CENTS)
        self.assertEqual(successor["rolled_from"], vault["vault_id"])
        reloaded = lifecycle.Ledger(self.path)
        self.assertEqual(reloaded.mint_record_mismatches(), [])
        self.assertEqual(reloaded.close_record_mismatches(), [])

    def test_roll_minus_30pct_trigger_binds_to_fix(self):
        # BTC/USD 63,000 (-30%): PTAX fix = 63,000 x 5.68
        # = R$ 357,840.00 = 35,784,000 centavos, at/below the
        # 0.70 x 51,300,000 = 35,910,000 trigger. Live median
        # R$ 358,500.00 is 660/357,840 = 18.44 bps from the fix.
        # Hand math: fix/P0 = 6,975.44 bps -> step 40 (7,000 bps,
        # CET price 35,910,000); exact user
        # = round-half-up(10^14/35,784,000) = 2,794,545, exact HP
        # = 3,898,634 - 2,794,545 = 1,104,089; CET user
        # = round-half-up(10^14/35,910,000) = 2,784,740, CET HP
        # = 1,113,894; successor collateral
        # = floor(10^14/35,784,000) = 2,794,545; HP top-up
        # = 2,794,545 - 1,113,894 = 1,680,651; user top-up
        # = 2,794,545 - 2,784,740 = 9,805.
        vault = self.mint_brl_attested()
        entry = lifecycle.roll(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(btc_usd=63_000.0,
                                     live_brl=358_500.0),
            oracle_pubkey=PUBKEY, now=NOW)
        s = entry["settlement"]
        self.assertEqual(s["attested_price_cents"], 35_784_000)
        self.assertEqual(s["cet_step"], 40)
        self.assertEqual(s["cet_price_cents"], 35_910_000)
        self.assertEqual((s["user_sats"], s["hp_sats"]),
                         (2_784_740, 1_113_894))
        self.assertEqual((s["exact_user_sats"], s["exact_hp_sats"]),
                         (2_794_545, 1_104_089))
        self.assertEqual(entry["new_p0_cents"], 35_784_000)
        self.assertEqual(entry["new_collateral_sats_per_side"],
                         2_794_545)
        self.assertEqual(entry["hp_top_up_sats"], 1_680_651)
        self.assertEqual(entry["user_top_up_sats"], 9_805)
        self.assertEqual(entry["hp_excess_sats"], 0)
        self.assertEqual(entry["user_excess_sats"], 0)

    def test_brl_transitions_without_leg_refused_nothing_journaled(self):
        # Attested mint against a leg-less (valid Phase 1 shape)
        # round: no BRL price exists in it, never the USD/EUR leg.
        before = self.snapshot()
        with self.assertRaises(lifecycle.LifecycleError) as ctx:
            lifecycle.mint(
                self.ledger, currency="BRL", p0_cents=LIVE_CENTS,
                mint_cents=MINT_CENTS, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW,
                attestation=signed_round(with_brl=False),
                oracle_pubkey=PUBKEY, now=NOW)
        self.assertIn("brl_leg", str(ctx.exception))
        self.assert_ledger_unchanged(*before)

        vault = self.mint_brl_attested()
        before = self.snapshot()
        for transition in (lifecycle.settle, lifecycle.roll):
            with self.assertRaises(lifecycle.LifecycleError) as ctx:
                transition(
                    self.ledger, vault_id=vault["vault_id"],
                    attestation=signed_round(with_brl=False),
                    oracle_pubkey=PUBKEY, now=NOW)
            self.assertIn("brl_leg", str(ctx.exception))
            self.assert_ledger_unchanged(*before)
        self.assertEqual(
            self.ledger.vaults()[vault["vault_id"]]["status"], "open")
        # The vault is not burned: a legged round still settles it.
        entry = lifecycle.settle(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(), oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(entry["settlement"]["attested_price_cents"],
                         SETTLEMENT_CENTS)

    def test_malformed_leg_refused_nothing_journaled(self):
        vault = self.mint_brl_attested()
        good = signed_round()
        malformed = []
        tampered = copy.deepcopy(good)
        tampered["brl_leg"]["settlement_btc_brl_cents"] += 1
        malformed.append(tampered)  # signature no longer covers it
        wrong_kind = copy.deepcopy(good)
        wrong_kind["brl_leg"]["kind"] = "not_a_brl_leg"
        malformed.append(oracle.sign_round(wrong_kind, SECRET))
        string_leg = copy.deepcopy(good)
        string_leg["brl_leg"] = "BRL"
        malformed.append(oracle.sign_round(string_leg, SECRET))
        bool_price = copy.deepcopy(good)
        bool_price["brl_leg"]["mint_redeem_btc_brl_cents"] = True
        malformed.append(oracle.sign_round(bool_price, SECRET))
        legacy = copy.deepcopy(good)
        legacy["brl_leg"]["ptax_usd_brl_micro"] = 5_680_000
        malformed.append(oracle.sign_round(legacy, SECRET))
        before = self.snapshot()
        for rnd in malformed:
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.settle(
                    self.ledger, vault_id=vault["vault_id"],
                    attestation=rnd, oracle_pubkey=PUBKEY, now=NOW)
            self.assert_ledger_unchanged(*before)
        self.assertEqual(
            self.ledger.vaults()[vault["vault_id"]]["status"], "open")

    def test_operator_fixture_mint_brl_labelled_then_settles(self):
        # The fixture contract is unchanged for BRL: caller-supplied
        # P0, labelled operator-asserted, never attested.
        entry = lifecycle.mint(
            self.ledger, currency="BRL", p0_cents=LIVE_CENTS,
            mint_cents=MINT_CENTS, user_pubkey=USER_PK,
            hp_pubkey=HP_PK, created_at=NOW - 86_400)
        self.assertEqual(entry["p0_source"],
                         "operator-asserted-fixture")
        self.assertEqual(entry["collateral_sats_per_side"], COLLATERAL)
        settled = lifecycle.settle(
            self.ledger, vault_id=entry["vault_id"],
            attestation=signed_round(), oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(settled["settlement"]["user_sats"], 1_959_113)

    def test_cross_check_stays_usd_eur_and_ignores_brl_close(self):
        # WP6 pair check is USD/EUR-only explicitly: a BRL close in
        # the same ledger neither counts as a leg nor refuses the
        # comparison. Implied cross 9,000,000/8,333,333
        # = 1.08000004 vs attested 1.08 -> 0 bps deviation.
        rnd = signed_round()
        for currency, p0, mint_cents in (
                ("USD", 9_000_000, 10_000),
                ("EUR", 8_333_333, 10_000),
                ("BRL", LIVE_CENTS, MINT_CENTS)):
            vault = lifecycle.mint(
                self.ledger, currency=currency, p0_cents=p0,
                mint_cents=mint_cents, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW - 86_400)
            lifecycle.settle(
                self.ledger, vault_id=vault["vault_id"],
                attestation=rnd, oracle_pubkey=PUBKEY, now=NOW)
        result = lifecycle.cross_check(self.ledger)
        self.assertEqual(result["btc_usd_cents"], 9_000_000)
        self.assertEqual(result["btc_eur_cents"], 8_333_333)
        self.assertEqual(result["eur_usd_micro"], 1_080_000)
        self.assertEqual(result["implied_cross_micro"], 1_080_000)
        self.assertEqual(result["deviation_bps"], 0)
        self.assertTrue(result["within_tolerance"])

    def test_unknown_currency_still_refused(self):
        before = self.snapshot()
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.mint(
                self.ledger, currency="JPY", p0_cents=LIVE_CENTS,
                mint_cents=MINT_CENTS, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.mint(
                self.ledger, currency="JPY", p0_cents=LIVE_CENTS,
                mint_cents=MINT_CENTS, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW,
                attestation=signed_round(), oracle_pubkey=PUBKEY,
                now=NOW)
        self.assert_ledger_unchanged(*before)


if __name__ == "__main__":
    unittest.main()
