"""WP5 driver tests: scaled mint arithmetic and the setup/complete
round trip through the Rust wp5_setup binary with throwaway keys
and fake UTXOs (no network, no broadcast)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import lifecycle  # noqa: E402
import wp5  # noqa: E402

# P2WPKH scriptPubKey shape (OP_0 + 20-byte program), fake programs.
USER_SCRIPT = "0014" + "11" * 20
HP_SCRIPT = "0014" + "22" * 20
ORACLE_SECRET = (7).to_bytes(32, "big")


class ScaledMintTests(unittest.TestCase):
    def test_design_rate_reproduces_prototype_scale(self):
        # At the design rates the scaled mint is the plan's
        # US$ 100 / EUR 100 with the design collaterals.
        self.assertEqual(wp5.scaled_mint(9_000_000, "USD"),
                         (10_000, 111_111))
        mint, collateral = wp5.scaled_mint(8_333_333, "EUR")
        self.assertEqual(collateral, 120_000)
        self.assertGreaterEqual(mint, 10_000)

    def test_half_design_price_halves_the_mint(self):
        # BTC/USD ~44,775: the US$ 100 mint would need ~223k sats
        # per side (more than a wallet holds for both vaults); the
        # scaled mint fits the 111,111-sat cap instead.
        mint, collateral = wp5.scaled_mint(4_477_543, "USD")
        self.assertLessEqual(collateral, 111_111)
        self.assertLess(mint, 5_000)
        # One cent more of mint would break the cap.
        self.assertGreater(
            lifecycle.collateral_sats(4_477_543, mint + 1), 111_111)

    def test_plan_fits_the_funded_wallets(self):
        result = wp5.plan(4_477_543, 4_146_623)
        self.assertTrue(result["feasible"])
        self.assertLessEqual(result["collateral_per_wallet_sats"],
                             231_111)
        self.assertGreater(result["headroom_sats"], 0)

    def test_bad_inputs_refuse(self):
        for p0, currency in ((0, "USD"), (-1, "USD"), (True, "USD"),
                             (9_000_000, "BRL")):
            with self.assertRaises(wp5.Wp5Error):
                wp5.scaled_mint(p0, currency)


@unittest.skipUnless(wp5.RUST_BIN.exists(),
                     "wp5_setup binary not built")
class SetupCompleteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.tmp.name) / "run"
        self.created = 1_800_000_000
        self.record = wp5.setup_vault(
            self.run_dir, currency="USD", p0_cents=4_477_543,
            user_utxo=f"{'aa' * 32}:0:241111:{USER_SCRIPT}",
            hp_utxo=f"{'bb' * 32}:1:241111:{HP_SCRIPT}",
            user_change_script=USER_SCRIPT,
            hp_change_script=HP_SCRIPT,
            created_at=self.created, oracle_secret=ORACLE_SECRET)

    def tearDown(self):
        self.tmp.cleanup()

    def test_setup_record_shape(self):
        record = self.record
        self.assertEqual(record["status"], "setup-built-not-broadcast")
        self.assertLessEqual(record["collateral_sats_per_side"],
                             111_111)
        self.assertTrue(record["funding_psbt"].startswith("cHNidP"))
        self.assertEqual(len(record["funding_txid"]), 64)
        for name in ("user.key", "hp.key", "oracle-nonce-usd.key",
                     "setup-usd.bin", "state.json"):
            mode = os.stat(self.run_dir / name).st_mode
            self.assertEqual(mode & 0o077, 0, name)

    def test_record_funding_refuses_wrong_tx(self):
        # Garbage hex and a valid-but-wrong tx (the refund) both
        # refuse through verify_final_funding_tx, state untouched.
        for bad in ("00", self.record["refund_tx_hex"]):
            with self.assertRaises(wp5.Wp5Error):
                wp5.record_funding(self.run_dir, currency="USD",
                                   tx_hex=bad)
        import json
        state = json.loads((self.run_dir / "state.json").read_text())
        self.assertEqual(state["vaults"]["USD"]["status"],
                         "setup-built-not-broadcast")
        self.assertEqual(self.record["user_change_script_hex"],
                         USER_SCRIPT)

    def test_duplicate_setup_refuses(self):
        with self.assertRaises(wp5.Wp5Error):
            wp5.setup_vault(
                self.run_dir, currency="USD", p0_cents=4_477_543,
                user_utxo=f"{'aa' * 32}:0:241111:{USER_SCRIPT}",
                hp_utxo=f"{'bb' * 32}:1:241111:{HP_SCRIPT}",
                user_change_script=USER_SCRIPT,
                hp_change_script=HP_SCRIPT,
                created_at=self.created, oracle_secret=ORACLE_SECRET)

    def _mark_funding_verified(self):
        # Stand-in for record-funding (covered separately): the
        # signed funding tx was verified against the setup.
        import json
        path = self.run_dir / "state.json"
        state = json.loads(path.read_text())
        state["vaults"]["USD"]["status"] = \
            "funding-verified-awaiting-broadcast"
        path.write_text(json.dumps(state))

    def test_complete_before_funding_verified_refuses_unburned(self):
        # Attesting burns the oracle nonce for one outcome; with
        # funding never signed/verified that could strand the
        # vault. Refusal must leave the nonce usable.
        p1 = int(self.record["p0_cents"] * 1.10)
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(self.run_dir, currency="USD", p1_cents=p1,
                         oracle_secret=ORACLE_SECRET)
        self.assertFalse((self.run_dir / "used-nonces.json").exists())
        self._mark_funding_verified()
        result = wp5.complete(self.run_dir, currency="USD",
                              p1_cents=p1,
                              oracle_secret=ORACLE_SECRET)
        self.assertIn("cet_tx_hex", result["cet"])
        # Recorded: same price returns the recording, a different
        # price refuses instead of a second outcome.
        again = wp5.complete(self.run_dir, currency="USD",
                             p1_cents=p1,
                             oracle_secret=ORACLE_SECRET)
        self.assertEqual(again["cet"]["cet_txid"],
                         result["cet"]["cet_txid"])
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(self.run_dir, currency="USD",
                         p1_cents=self.record["p0_cents"],
                         oracle_secret=ORACLE_SECRET)

    def test_complete_at_plus_ten_percent(self):
        self._mark_funding_verified()
        p1 = int(self.record["p0_cents"] * 1.10)
        result = wp5.complete(self.run_dir, currency="USD",
                              p1_cents=p1,
                              oracle_secret=ORACLE_SECRET)
        payout = result["payout"]
        self.assertEqual(int(result["cet"]["user_sats"]),
                         payout["user_sats"])
        self.assertEqual(int(result["cet"]["hp_sats"]),
                         payout["hp_sats"] - wp5.CET_FEE_SATS)
        # 154 vB signed (witness-discounted), so raw bytes exceed it.
        self.assertGreater(len(result["cet"]["cet_tx_hex"]), 154 * 2)

    def test_floor_settlement_refuses_before_the_burn(self):
        self._mark_funding_verified()
        p1 = self.record["p0_cents"] // 2
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(self.run_dir, currency="USD", p1_cents=p1,
                         oracle_secret=ORACLE_SECRET)
        # The nonce was not burned: a later in-grid completion
        # still works.
        result = wp5.complete(
            self.run_dir, currency="USD",
            p1_cents=self.record["p0_cents"],
            oracle_secret=ORACLE_SECRET)
        self.assertIn("cet_tx_hex", result["cet"])


if __name__ == "__main__":
    unittest.main()
