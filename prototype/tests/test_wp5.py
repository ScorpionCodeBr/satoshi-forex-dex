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


def _ready_read(*args, **kwargs):
    """Stand-in bound chain read: UTXO confirmed/unspent/exact."""
    return {"ready": True}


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

    def test_brl_design_rate_reproduces_prototype_scale(self):
        # SATBRL at the section 3.5 design rate BTC/BRL
        # R$ 511,200 = 51,120,000 centavos, same R$ 100
        # prototype scale as US$ 100 / EUR 100: collateral
        # floor(10,000 * 1e8 / 51,120,000)
        # = floor(19,561.81...) = 19,561 sats per side, the
        # BRL cap. One centavo more of mint would need
        # floor(10,001 * 1e8 / 51,120,000) = 19,563 sats.
        self.assertEqual(wp5.COLLATERAL_CAP_SATS["BRL"], 19_561)
        self.assertEqual(wp5.scaled_mint(51_120_000, "BRL"),
                         (10_000, 19_561))
        self.assertEqual(
            lifecycle.collateral_sats(51_120_000, 10_001), 19_563)

    def test_brl_moved_rate_scales_inside_the_cap(self):
        # Live spot median R$ 513,000 (51,300,000 centavos, the
        # price a mint executes at): the largest mint inside
        # the 19,561-sat cap is 10,035 centavos --
        # floor(10,035 * 1e8 / 51,300,000) = floor(19,561.40...)
        # = 19,561, while 10,036 needs 19,563. At half the
        # design rate (25,560,000) the mint halves to 5,000
        # centavos at the same 19,561 sats.
        self.assertEqual(wp5.scaled_mint(51_300_000, "BRL"),
                         (10_035, 19_561))
        self.assertEqual(
            lifecycle.collateral_sats(51_300_000, 10_036), 19_563)
        self.assertEqual(wp5.scaled_mint(25_560_000, "BRL"),
                         (5_000, 19_561))

    def test_plan_brl_leg_totals_and_fee_budget(self):
        # Design rates, all three vaults at the 100-unit scale:
        # per wallet 111,111 + 120,000 + 19,561 = 250,672 sats
        # of collateral and 3 * (200 + 200 + 100) = 1,500 of
        # fees, against the funded 241,111-sat wallets -- the
        # BRL cap was not in the faucet sizing, so the plan
        # reports the 11,061-sat per-wallet shortfall instead
        # of calling the three-vault plan feasible.
        result = wp5.plan(9_000_000, 8_333_333, 51_120_000)
        self.assertEqual(result["vaults"]["BRL"], {
            "p0_cents": 51_120_000,
            "mint_cents": 10_000,
            "collateral_sats_per_side": 19_561,
            "total_sats": 39_122,
            "p0_price_source": "live-btc-brl-spot-median",
        })
        self.assertEqual(result["collateral_per_wallet_sats"],
                         250_672)
        self.assertEqual(result["fee_budget_sats"], 1_500)
        self.assertEqual(result["headroom_sats"], -11_061)
        self.assertEqual(
            result["additional_sats_needed_per_wallet"], 11_061)
        self.assertFalse(result["feasible"])
        # Without the BRL leg the two-vault plan is unchanged:
        # 231,111 collateral + 1,000 fees, 9,000 headroom.
        two = wp5.plan(9_000_000, 8_333_333)
        self.assertNotIn("BRL", two["vaults"])
        self.assertEqual(two["collateral_per_wallet_sats"],
                         231_111)
        self.assertEqual(two["fee_budget_sats"], 1_000)
        self.assertEqual(two["headroom_sats"], 9_000)
        self.assertEqual(
            two["additional_sats_needed_per_wallet"], 0)
        self.assertTrue(two["feasible"])
        with self.assertRaises(wp5.Wp5Error):
            wp5.plan(9_000_000, 8_333_333, 0)

    def test_bad_inputs_refuse(self):
        for p0, currency in ((0, "USD"), (-1, "USD"), (True, "USD"),
                             (0, "BRL"), (51_120_000, "brl"),
                             (9_000_000, "JPY")):
            with self.assertRaises(wp5.Wp5Error):
                wp5.scaled_mint(p0, currency)


def _wp5_bin_state():
    """(fresh, reason) for the Rust wp5_setup binary.

    Existence alone is not evidence: a binary built before the
    current Rust sources would let these 24 round-trip tests pass
    (or fail) against code that is no longer in the tree, silently.
    Fresh means present and no older than every Rust source and
    Cargo manifest under prototype/. In a clean clone the sources
    carry checkout time and any later build is fresh; touching a
    source after building makes the binary stale until rebuilt.
    """
    binary = wp5.RUST_BIN
    if not binary.exists():
        return False, ("wp5_setup binary not built; build it with "
                       "(cd prototype && cargo build --offline) "
                       "or these round-trip tests do not run")
    proto = Path(__file__).resolve().parent.parent
    sources = [s for s in proto.rglob("*.rs")
               if "target" not in s.parts]
    sources += [s for s in proto.rglob("Cargo.toml")
                if "target" not in s.parts]
    newest = max((s.stat().st_mtime for s in sources), default=0)
    if binary.stat().st_mtime < newest:
        return False, ("wp5_setup binary is STALE (older than the "
                       "current Rust sources); rebuild with "
                       "(cd prototype && cargo build --offline) -- "
                       "refusing to test old code as if it were "
                       "the tree")
    return True, ""


_WP5_FRESH, _WP5_REASON = _wp5_bin_state()


class Wp5BinaryGateTests(unittest.TestCase):
    def test_required_binary_is_fresh(self):
        # Acceptance runs set SFD_REQUIRE_WP5_BIN=1 so a missing or
        # stale binary is a loud failure, never 24 quiet skips.
        if os.environ.get("SFD_REQUIRE_WP5_BIN") != "1":
            self.skipTest("SFD_REQUIRE_WP5_BIN not set")
        self.assertTrue(_WP5_FRESH, _WP5_REASON)


@unittest.skipUnless(_WP5_FRESH, _WP5_REASON)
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
            created_at=self.created, oracle_secret=ORACLE_SECRET, tx_status_fn=_ready_read)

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

    def test_failed_setup_cleans_up_and_retry_works(self):
        # A setup the Rust builder refuses (UTXO below collateral
        # + fee share) used to strand its oracle nonce and
        # announcement: the exclusive writes then killed every
        # retry with a raw FileExistsError and the vault could
        # never be built. Failure now removes the three per-vault
        # files it created (nothing recorded/broadcast yet), so
        # fixing the input and retrying succeeds with a fresh
        # nonce; party keys are reused.
        import json
        with self.assertRaises(wp5.Wp5Error):
            wp5.setup_vault(
                self.run_dir, currency="EUR", p0_cents=4_146_623,
                user_utxo=f"{'cc' * 32}:0:1000:{USER_SCRIPT}",
                hp_utxo=f"{'dd' * 32}:1:241111:{HP_SCRIPT}",
                user_change_script=USER_SCRIPT,
                hp_change_script=HP_SCRIPT,
                created_at=self.created, oracle_secret=ORACLE_SECRET, tx_status_fn=_ready_read)
        for name in ("oracle-nonce-eur.key", "announcement-eur.json",
                     "setup-eur.bin"):
            self.assertFalse((self.run_dir / name).exists(), name)
        state = json.loads((self.run_dir / "state.json").read_text())
        self.assertNotIn("EUR", state["vaults"])
        record = wp5.setup_vault(
            self.run_dir, currency="EUR", p0_cents=4_146_623,
            user_utxo=f"{'cc' * 32}:0:241111:{USER_SCRIPT}",
            hp_utxo=f"{'dd' * 32}:1:241111:{HP_SCRIPT}",
            user_change_script=USER_SCRIPT,
            hp_change_script=HP_SCRIPT,
            created_at=self.created, oracle_secret=ORACLE_SECRET, tx_status_fn=_ready_read)
        self.assertEqual(record["status"],
                         "setup-built-not-broadcast")
        # Orphans from an interrupted/older run (files, no vault
        # in state) refuse by name instead of a raw
        # FileExistsError, and are never silently overwritten --
        # that announcement may already have been shared.
        orphan_dir = Path(self.tmp.name) / "orphan-run"
        orphan_dir.mkdir()
        (orphan_dir / "oracle-nonce-usd.key").write_text("00\n")
        with self.assertRaisesRegex(wp5.Wp5Error, "orphaned"):
            wp5.setup_vault(
                orphan_dir, currency="USD", p0_cents=4_477_543,
                user_utxo=f"{'aa' * 32}:0:241111:{USER_SCRIPT}",
                hp_utxo=f"{'bb' * 32}:1:241111:{HP_SCRIPT}",
                user_change_script=USER_SCRIPT,
                hp_change_script=HP_SCRIPT,
                created_at=self.created, oracle_secret=ORACLE_SECRET, tx_status_fn=_ready_read)
        self.assertEqual(
            (orphan_dir / "oracle-nonce-usd.key").read_text(), "00\n")

    def test_duplicate_setup_refuses(self):
        with self.assertRaises(wp5.Wp5Error):
            wp5.setup_vault(
                self.run_dir, currency="USD", p0_cents=4_477_543,
                user_utxo=f"{'aa' * 32}:0:241111:{USER_SCRIPT}",
                hp_utxo=f"{'bb' * 32}:1:241111:{HP_SCRIPT}",
                user_change_script=USER_SCRIPT,
                hp_change_script=HP_SCRIPT,
                created_at=self.created, oracle_secret=ORACLE_SECRET, tx_status_fn=_ready_read)

    def test_brl_setup_and_complete_offline(self):
        # The SATBRL pre-broadcast path end to end, offline:
        # setup at the live spot median R$ 513,000
        # (51,300,000 centavos -> mint 10,035, collateral
        # 19,561/side, hand literals above) through the Rust
        # builder, then complete at the PTAX-derived fix
        # R$ 511,200 (51,120,000). Grid: 51,120,000 /
        # 51,300,000 = 9,965 bps -> step 99 (9,950 bps, CET
        # price 51,043,500); user share round-half-up
        # (10,035 * 1e8 / 51,043,500) = round(19,659.70...)
        # = 19,660, HP 39,122 - 19,660 = 19,462, CET HP net
        # of the 200-sat fee 19,262. Nothing is broadcast:
        # the funding UTXOs are fakes behind the ready-read
        # stand-in and complete only builds the CET.
        import json
        brl_dir = Path(self.tmp.name) / "brl-run"
        record = wp5.setup_vault(
            brl_dir, currency="BRL", p0_cents=51_300_000,
            user_utxo=f"{'ee' * 32}:0:241111:{USER_SCRIPT}",
            hp_utxo=f"{'ff' * 32}:1:241111:{HP_SCRIPT}",
            user_change_script=USER_SCRIPT,
            hp_change_script=HP_SCRIPT,
            created_at=self.created, oracle_secret=ORACLE_SECRET,
            tx_status_fn=_ready_read)
        self.assertEqual(record["status"],
                         "setup-built-not-broadcast")
        self.assertEqual(record["mint_cents"], 10_035)
        self.assertEqual(record["collateral_sats_per_side"],
                         19_561)
        self.assertIn("live-btc-brl-spot-median",
                      record["p0_price_source"])
        self.assertIn("ptax-derived-fix",
                      record["settlement_price_source"])
        ann = json.loads(
            (brl_dir / "announcement-brl.json").read_text())
        self.assertEqual(ann["currency"], "BRL")
        entry = wp5.status_summary(
            brl_dir, currency="BRL")["vaults"]["BRL"]
        self.assertIn("live-btc-brl-spot-median",
                      entry["p0_price_source"])
        self.assertIn("record-funding --currency BRL",
                      entry["next_step"])
        # Stand-in for record-funding + confirm-funding, as in
        # the USD complete tests.
        state = json.loads((brl_dir / "state.json").read_text())
        state["vaults"]["BRL"]["status"] = "funding-confirmed"
        (brl_dir / "state.json").write_text(json.dumps(state))
        result = wp5.complete(brl_dir, currency="BRL",
                              p1_cents=51_120_000,
                              oracle_secret=ORACLE_SECRET)
        self.assertEqual(result["payout"]["step"], 99)
        self.assertEqual(result["payout"]["price_cents"],
                         51_043_500)
        self.assertEqual(result["payout"]["user_sats"], 19_660)
        self.assertEqual(result["payout"]["hp_sats"], 19_462)
        self.assertEqual(int(result["cet"]["user_sats"]), 19_660)
        self.assertEqual(int(result["cet"]["hp_sats"]), 19_262)
        state = json.loads((brl_dir / "state.json").read_text())
        self.assertIn(
            "ptax-derived-fix",
            state["vaults"]["BRL"]["settlement_price_source"])

    def test_rust_setup_refuses_unknown_currency(self):
        # The Rust currency parser widened to brl and no
        # further: an unknown code still refuses by name
        # before any file is read or written.
        import subprocess
        # setup loads the party secret files before it parses
        # the currency into terms, so give it real throwaway
        # ones (0600, outside the repo) to reach that refusal.
        secrets = []
        for name, byte in (("jpy-user.key", 1), ("jpy-hp.key", 2)):
            path = Path(self.tmp.name) / name
            path.write_text(f"{byte:064x}\n")
            os.chmod(path, 0o600)
            secrets.append(str(path))
        proc = subprocess.run(
            [str(wp5.RUST_BIN), "setup", "jpy", "1", "1", "1",
             secrets[0], secrets[1], "x", "x", "1", "1", "1", "1",
             "x", "x", "x", "x", "x"],
            capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("unknown currency jpy (usd|eur|brl)",
                      proc.stderr)

    def test_setup_verifies_utxos_on_chain_and_discard_recovers(self):
        # The UTXO spec is operator-asserted and every later gate
        # verifies against the assertion, so a value wrong by
        # 100 sats passed setup/signing/record-funding and was
        # only rejected by the network at broadcast (2026-12-15,
        # SATEUR against the SATUSD change), stranding the vault:
        # setup refused a duplicate and recovery meant hand-
        # editing state. Setup now proves each spec on chain
        # (confirmed, exact script/value, unspent) before any
        # per-vault file exists, and discard is the explicit
        # recovery for a never-broadcast setup -- never after a
        # broadcast is recorded.
        import json
        seen = []

        def not_ready(txid, require_unspent_vout=None,
                      expected_output=None):
            seen.append((txid, require_unspent_vout,
                         expected_output))
            return {"ready": False, "corroborated": True,
                    "status": {"confirmed": True},
                    "endpoint_errors": {}}

        with self.assertRaisesRegex(wp5.Wp5Error, "user UTXO"):
            wp5.setup_vault(
                self.run_dir, currency="EUR", p0_cents=4_146_623,
                user_utxo=f"{'cc' * 32}:0:129915:{USER_SCRIPT}",
                hp_utxo=f"{'dd' * 32}:1:241111:{HP_SCRIPT}",
                user_change_script=USER_SCRIPT,
                hp_change_script=HP_SCRIPT,
                created_at=self.created, oracle_secret=ORACLE_SECRET,
                tx_status_fn=not_ready)
        self.assertEqual(seen, [("cc" * 32, 0,
                                 (0, USER_SCRIPT, 129915))])
        for name in ("oracle-nonce-eur.key", "announcement-eur.json",
                     "setup-eur.bin"):
            self.assertFalse((self.run_dir / name).exists(), name)
        # A built-but-never-broadcast vault discards cleanly and
        # setup can then be redone; a broadcast one refuses.
        result = wp5.discard_vault(self.run_dir, currency="USD")
        self.assertEqual(result["discarded_status"],
                         "setup-built-not-broadcast")
        self.assertEqual(sorted(result["removed_files"]),
                         ["announcement-usd.json",
                          "oracle-nonce-usd.key", "setup-usd.bin"])
        state = json.loads((self.run_dir / "state.json").read_text())
        self.assertNotIn("USD", state["vaults"])
        record = wp5.setup_vault(
            self.run_dir, currency="USD", p0_cents=4_477_543,
            user_utxo=f"{'aa' * 32}:0:241111:{USER_SCRIPT}",
            hp_utxo=f"{'bb' * 32}:1:241111:{HP_SCRIPT}",
            user_change_script=USER_SCRIPT,
            hp_change_script=HP_SCRIPT,
            created_at=self.created, oracle_secret=ORACLE_SECRET,
            tx_status_fn=_ready_read)
        self.assertEqual(record["status"],
                         "setup-built-not-broadcast")
        state = json.loads((self.run_dir / "state.json").read_text())
        state["vaults"]["USD"]["status"] = \
            "funding-verified-awaiting-broadcast"
        state["vaults"]["USD"]["funding_broadcast_at"] = 1
        (self.run_dir / "state.json").write_text(json.dumps(state))
        with self.assertRaisesRegex(wp5.Wp5Error, "cannot be discarded"):
            wp5.discard_vault(self.run_dir, currency="USD")
        self.assertTrue((self.run_dir / "setup-usd.bin").exists())

    def _mark_status(self, status):
        import json
        path = self.run_dir / "state.json"
        state = json.loads(path.read_text())
        state["vaults"]["USD"]["status"] = status
        path.write_text(json.dumps(state))

    def _mark_funding_confirmed(self):
        # Stand-in for record-funding + confirm-funding (covered
        # separately): funding verified and confirmed on chain.
        self._mark_status("funding-confirmed")

    def test_complete_before_funding_confirmed_refuses_unburned(self):
        # Attesting burns the oracle nonce for one outcome; with
        # funding not confirmed on chain that could strand the
        # vault. Refusal must leave the nonce usable -- including
        # the verified-but-never-broadcast state, which used to
        # complete.
        p1 = int(self.record["p0_cents"] * 1.10)
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(self.run_dir, currency="USD", p1_cents=p1,
                         oracle_secret=ORACLE_SECRET)
        self.assertFalse((self.run_dir / "used-nonces.json").exists())
        self._mark_status("funding-verified-awaiting-broadcast")
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(self.run_dir, currency="USD", p1_cents=p1,
                         oracle_secret=ORACLE_SECRET)
        self.assertFalse((self.run_dir / "used-nonces.json").exists())
        self._mark_funding_confirmed()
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
        self._mark_funding_confirmed()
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

    def test_confirm_funding_binds_and_records(self):
        self._mark_status("funding-verified-awaiting-broadcast")
        seen = {}

        def fake_read(txid, **kwargs):
            seen["txid"] = txid
            seen.update(kwargs)
            return {"ready": True, "confirmations": 3,
                    "status": {"confirmed": True,
                               "block_height": 335_300,
                               "block_hash": "ab" * 32},
                    "sources": {"blockstream.info": 3,
                                "rbitcoin.space": 3}}

        record = wp5.confirm_funding(self.run_dir, currency="USD",
                                     tx_status_fn=fake_read)
        self.assertEqual(record["status"], "funding-confirmed")
        self.assertEqual(record["funding_block_height"], 335_300)
        self.assertEqual(seen["txid"], self.record["funding_txid"])
        self.assertEqual(seen["require_unspent_vout"], 0)
        collateral = self.record["collateral_sats_per_side"]
        change = 241_111 - collateral - wp5.FUNDING_FEE_EACH_SATS
        self.assertEqual(seen["expected_outputs"], [
            (0, self.record["vault_script_hex"], 2 * collateral),
            (1, USER_SCRIPT, change), (2, HP_SCRIPT, change)])
        self.assertEqual(seen["expected_inputs"], [
            (0, "aa" * 32, 0, USER_SCRIPT, 241_111),
            (1, "bb" * 32, 1, HP_SCRIPT, 241_111)])
        self.assertEqual(seen["expected_sequences"],
                         [0xFFFFFFFF, 0xFFFFFFFF])
        # Idempotent: a repeat returns the recording, no re-read.
        again = wp5.confirm_funding(
            self.run_dir, currency="USD",
            tx_status_fn=lambda *a, **k: 1 / 0)
        self.assertEqual(again["status"], "funding-confirmed")

    def test_confirm_funding_not_ready_refuses_unchanged(self):
        import json
        self._mark_status("funding-verified-awaiting-broadcast")
        for view in ({"ready": False, "corroborated": True,
                      "status": {"confirmed": False},
                      "endpoint_errors": []},):
            with self.assertRaises(wp5.Wp5Error):
                wp5.confirm_funding(self.run_dir, currency="USD",
                                    tx_status_fn=lambda *a, **k: view)
        state = json.loads((self.run_dir / "state.json").read_text())
        self.assertEqual(state["vaults"]["USD"]["status"],
                         "funding-verified-awaiting-broadcast")
        # Before record-funding it refuses without any chain read.
        self._mark_status("setup-built-not-broadcast")
        with self.assertRaises(wp5.Wp5Error):
            wp5.confirm_funding(self.run_dir, currency="USD",
                                tx_status_fn=lambda *a, **k: 1 / 0)

    def test_confirm_cet_binds_and_records(self):
        self._mark_funding_confirmed()
        p1 = int(self.record["p0_cents"] * 1.10)
        result = wp5.complete(self.run_dir, currency="USD",
                              p1_cents=p1,
                              oracle_secret=ORACLE_SECRET)
        seen = {}

        def fake_read(txid, **kwargs):
            seen["txid"] = txid
            seen.update(kwargs)
            return {"ready": True, "confirmations": 2,
                    "status": {"confirmed": True,
                               "block_height": 335_400,
                               "block_hash": "cd" * 32},
                    "sources": {"blockstream.info": 2,
                                "rbitcoin.space": 2}}

        record = wp5.confirm_cet(self.run_dir, currency="USD",
                                 tx_status_fn=fake_read)
        self.assertEqual(record["status"], "cet-confirmed")
        self.assertEqual(record["cet_block_height"], 335_400)
        self.assertEqual(seen["txid"], result["cet"]["cet_txid"])
        collateral = self.record["collateral_sats_per_side"]
        payout = result["payout"]
        self.assertEqual(seen["expected_inputs"], [
            (0, self.record["funding_txid"], 0,
             self.record["vault_script_hex"], 2 * collateral)])
        self.assertEqual(seen["expected_outputs"], [
            (0, self.record["user_payout_script_hex"],
             payout["user_sats"]),
            (1, self.record["hp_payout_script_hex"],
             payout["hp_sats"] - wp5.CET_FEE_SATS)])
        self.assertEqual(seen["expected_version"], 2)
        self.assertEqual(seen["expected_locktime"], 0)
        self.assertEqual(seen["expected_sequences"], [0xFFFFFFFF])
        # Idempotent, and earlier gates stay idempotent after
        # settlement: no re-read, no second outcome.
        again = wp5.confirm_cet(
            self.run_dir, currency="USD",
            tx_status_fn=lambda *a, **k: 1 / 0)
        self.assertEqual(again["status"], "cet-confirmed")
        repeat = wp5.complete(self.run_dir, currency="USD",
                              p1_cents=p1,
                              oracle_secret=ORACLE_SECRET)
        self.assertEqual(repeat["cet"]["cet_txid"],
                         result["cet"]["cet_txid"])
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(self.run_dir, currency="USD",
                         p1_cents=self.record["p0_cents"],
                         oracle_secret=ORACLE_SECRET)
        funded = wp5.confirm_funding(
            self.run_dir, currency="USD",
            tx_status_fn=lambda *a, **k: 1 / 0)
        self.assertEqual(funded["status"], "cet-confirmed")

    def test_confirm_cet_not_ready_refuses_unchanged(self):
        import json
        # Before complete it refuses without any chain read.
        with self.assertRaises(wp5.Wp5Error):
            wp5.confirm_cet(self.run_dir, currency="USD",
                            tx_status_fn=lambda *a, **k: 1 / 0)
        self._mark_funding_confirmed()
        wp5.complete(self.run_dir, currency="USD",
                     p1_cents=int(self.record["p0_cents"] * 1.10),
                     oracle_secret=ORACLE_SECRET)
        view = {"ready": False, "corroborated": True,
                "status": {"confirmed": False},
                "endpoint_errors": []}
        with self.assertRaises(wp5.Wp5Error):
            wp5.confirm_cet(self.run_dir, currency="USD",
                            tx_status_fn=lambda *a, **k: view)
        state = json.loads((self.run_dir / "state.json").read_text())
        self.assertEqual(state["vaults"]["USD"]["status"],
                         "cet-completed-awaiting-broadcast")

    def _mark_funding_verified(self):
        import json
        path = self.run_dir / "state.json"
        state = json.loads(path.read_text())
        record = state["vaults"]["USD"]
        record["status"] = "funding-verified-awaiting-broadcast"
        record["funding_tx_hex"] = "deadbeef"
        path.write_text(json.dumps(state))

    def test_broadcast_funding_gates_and_records(self):
        import json
        # Before record-funding it refuses without posting.
        with self.assertRaises(wp5.Wp5Error):
            wp5.broadcast(self.run_dir, currency="USD",
                          what="funding",
                          post_fn=lambda *a: 1 / 0)
        self._mark_funding_verified()
        seen = []

        def ok(url, tx_hex):
            seen.append((url, tx_hex))
            return 200, self.record["funding_txid"] + "\n"

        record = wp5.broadcast(self.run_dir, currency="USD",
                               what="funding", post_fn=ok)
        self.assertEqual(seen[0][1], "deadbeef")
        self.assertTrue(seen[0][0].endswith("/signet/api/tx"))
        self.assertEqual(record["funding_broadcast_via"],
                         "blockstream.info")
        self.assertFalse(record["funding_broadcast_already_known"])
        # Broadcast records, never confirms: status is untouched
        # until confirm-funding's bound chain read.
        self.assertEqual(record["status"],
                         "funding-verified-awaiting-broadcast")
        # Re-post after an unknown outcome: Core's already-known
        # 400 is a recording, not a failure.
        record = wp5.broadcast(
            self.run_dir, currency="USD", what="funding",
            post_fn=lambda url, tx: (
                400, "sendrawtransaction RPC error: "
                     "txn-already-in-mempool"))
        self.assertTrue(record["funding_broadcast_already_known"])
        # A definitive rejection and a 200 naming another txid
        # both refuse and record nothing new.
        before = json.loads(
            (self.run_dir / "state.json").read_text())
        for answer in ((400, "bad-txns-inputs-missingorspent"),
                       (200, "00" * 32)):
            with self.assertRaises(wp5.Wp5Error):
                wp5.broadcast(self.run_dir, currency="USD",
                              what="funding",
                              post_fn=lambda url, tx, a=answer: a)
        after = json.loads((self.run_dir / "state.json").read_text())
        self.assertEqual(before, after)
        # Once confirmed, a repeat returns the recording, no post.
        self._mark_status("funding-confirmed")
        record = wp5.broadcast(self.run_dir, currency="USD",
                               what="funding",
                               post_fn=lambda *a: 1 / 0)
        self.assertEqual(record["status"], "funding-confirmed")

    def test_broadcast_transport_failure_tries_next_endpoint(self):
        self._mark_funding_verified()
        calls = []

        def flaky(url, tx_hex):
            calls.append(url)
            if len(calls) == 1:
                raise OSError("timed out")
            return 200, self.record["funding_txid"]

        record = wp5.broadcast(self.run_dir, currency="USD",
                               what="funding", post_fn=flaky)
        self.assertEqual(len(calls), 2)
        self.assertEqual(record["funding_broadcast_via"],
                         "mempool.space")
        # No answer anywhere: outcome unknown, nothing recorded.
        self._mark_funding_verified()
        with self.assertRaises(wp5.Wp5Error):
            wp5.broadcast(
                self.run_dir, currency="USD", what="funding",
                post_fn=lambda url, tx: (_ for _ in ()).throw(
                    OSError("down")))

    def test_broadcast_cet_and_refund_gates(self):
        # CET before complete, refund before funding-confirmed:
        # both refuse without posting.
        for what in ("cet", "refund"):
            with self.assertRaises(wp5.Wp5Error):
                wp5.broadcast(self.run_dir, currency="USD",
                              what=what, post_fn=lambda *a: 1 / 0,
                              now=2_000_000_000)
        self._mark_funding_confirmed()
        # Refund before its locktime refuses; at the locktime it
        # posts the recorded refund hex.
        locktime = self.record["maturity"] + wp5.REFUND_GRACE_SECONDS
        with self.assertRaises(wp5.Wp5Error):
            wp5.broadcast(self.run_dir, currency="USD",
                          what="refund", post_fn=lambda *a: 1 / 0,
                          now=locktime - 1)
        seen = []
        record = wp5.broadcast(
            self.run_dir, currency="USD", what="refund",
            post_fn=lambda url, tx: seen.append(tx) or (
                200, self.record["refund_txid"]),
            now=locktime)
        self.assertEqual(seen, [self.record["refund_tx_hex"]])
        self.assertIn("refund_broadcast_at", record)
        # Once the refund is posted, complete refuses before
        # burning the oracle nonce on a conflicting CET.
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(
                self.run_dir, currency="USD",
                p1_cents=int(self.record["p0_cents"] * 1.10),
                oracle_secret=ORACLE_SECRET)
        # CET posts only after complete, with the recorded hex
        # (fresh vault state: clear the refund posting).
        import json
        path = self.run_dir / "state.json"
        state = json.loads(path.read_text())
        for key in list(state["vaults"]["USD"]):
            if key.startswith("refund_broadcast_"):
                del state["vaults"]["USD"][key]
        path.write_text(json.dumps(state))
        result = wp5.complete(
            self.run_dir, currency="USD",
            p1_cents=int(self.record["p0_cents"] * 1.10),
            oracle_secret=ORACLE_SECRET)
        record = wp5.broadcast(
            self.run_dir, currency="USD", what="cet",
            post_fn=lambda url, tx: (200, result["cet"]["cet_txid"]))
        self.assertIn("cet_broadcast_at", record)
        self.assertEqual(record["status"],
                         "cet-completed-awaiting-broadcast")

    def test_confirm_refund_binds_records_and_is_terminal(self):
        import json
        # Before funding-confirmed it refuses without any read.
        with self.assertRaises(wp5.Wp5Error):
            wp5.confirm_refund(self.run_dir, currency="USD",
                               tx_status_fn=lambda *a, **k: 1 / 0)
        self._mark_funding_confirmed()
        # Not-ready view refuses, state unchanged.
        view = {"ready": False, "corroborated": True,
                "status": {"confirmed": False},
                "endpoint_errors": []}
        with self.assertRaises(wp5.Wp5Error):
            wp5.confirm_refund(self.run_dir, currency="USD",
                               tx_status_fn=lambda *a, **k: view)
        seen = {}

        def fake_read(txid, **kwargs):
            seen["txid"] = txid
            seen.update(kwargs)
            return {"ready": True, "confirmations": 3,
                    "status": {"confirmed": True,
                               "block_height": 335_500,
                               "block_hash": "ef" * 32},
                    "sources": {"blockstream.info": 3,
                                "rbitcoin.space": 3}}

        record = wp5.confirm_refund(self.run_dir, currency="USD",
                                    tx_status_fn=fake_read)
        self.assertEqual(record["status"], "refund-confirmed")
        self.assertEqual(record["refund_block_height"], 335_500)
        self.assertEqual(seen["txid"], self.record["refund_txid"])
        collateral = self.record["collateral_sats_per_side"]
        self.assertEqual(seen["expected_inputs"], [
            (0, self.record["funding_txid"], 0,
             self.record["vault_script_hex"], 2 * collateral)])
        self.assertEqual(seen["expected_outputs"], [
            (0, self.record["user_payout_script_hex"],
             collateral - wp5.REFUND_FEE_EACH_SATS),
            (1, self.record["hp_payout_script_hex"],
             collateral - wp5.REFUND_FEE_EACH_SATS)])
        self.assertEqual(seen["expected_version"], 2)
        self.assertEqual(
            seen["expected_locktime"],
            self.record["maturity"] + wp5.REFUND_GRACE_SECONDS)
        self.assertEqual(seen["expected_sequences"], [0xFFFFFFFE])
        # Terminal and idempotent: repeats return the recording
        # without posting/reading; the CET path is closed.
        again = wp5.confirm_refund(
            self.run_dir, currency="USD",
            tx_status_fn=lambda *a, **k: 1 / 0)
        self.assertEqual(again["status"], "refund-confirmed")
        for what in ("funding", "refund"):
            rec = wp5.broadcast(self.run_dir, currency="USD",
                                what=what,
                                post_fn=lambda *a: 1 / 0,
                                now=2_000_000_000)
            self.assertEqual(rec["status"], "refund-confirmed")
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(self.run_dir, currency="USD",
                         p1_cents=self.record["p0_cents"],
                         oracle_secret=ORACLE_SECRET)
        with self.assertRaises(wp5.Wp5Error):
            wp5.confirm_cet(self.run_dir, currency="USD",
                            tx_status_fn=lambda *a, **k: 1 / 0)
        funded = wp5.confirm_funding(
            self.run_dir, currency="USD",
            tx_status_fn=lambda *a, **k: 1 / 0)
        self.assertEqual(funded["status"], "refund-confirmed")
        state = json.loads((self.run_dir / "state.json").read_text())
        self.assertEqual(state["vaults"]["USD"]["status"],
                         "refund-confirmed")

    def test_status_summary_allowlisted_and_next_step(self):
        import json
        # Fresh setup: summary names the signing step and never
        # echoes the PSBT, tx hex, scripts or paths from state.
        summary = wp5.status_summary(self.run_dir)
        entry = summary["vaults"]["USD"]
        self.assertEqual(entry["status"],
                         "setup-built-not-broadcast")
        self.assertIn("record-funding", entry["next_step"])
        self.assertEqual(entry["refund_locktime"],
                         entry["maturity"] + wp5.REFUND_GRACE_SECONDS)
        blob = json.dumps(summary)
        for forbidden in ("funding_psbt", "refund_tx_hex",
                          "vault_script_hex", "setup_file",
                          self.record["funding_psbt"],
                          self.record["refund_tx_hex"]):
            self.assertNotIn(forbidden, blob)
        # Verified but not broadcast -> broadcast is next; once the
        # broadcast is recorded, confirmation is next.
        path = self.run_dir / "state.json"
        state = json.loads(path.read_text())
        record = state["vaults"]["USD"]
        record["status"] = "funding-verified-awaiting-broadcast"
        record["funding_tx_hex"] = "deadbeef"
        record["attestation"] = {"secret": "cafe"}
        path.write_text(json.dumps(state))
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertIn("broadcast --currency USD --what funding",
                      entry["next_step"])
        record["funding_broadcast_at"] = 1_800_000_100
        path.write_text(json.dumps(state))
        entry = wp5.status_summary(self.run_dir)["vaults"]["USD"]
        self.assertIn("confirm-funding", entry["next_step"])
        blob = json.dumps(entry)
        self.assertNotIn("deadbeef", blob)
        self.assertNotIn("cafe", blob)
        # Unknown status never invents an action; a missing vault
        # refuses; a missing state file is an empty run.
        record["status"] = "mystery"
        path.write_text(json.dumps(state))
        entry = wp5.status_summary(self.run_dir)["vaults"]["USD"]
        self.assertIn("do not act", entry["next_step"])
        with self.assertRaises(wp5.Wp5Error):
            wp5.status_summary(self.run_dir, currency="EUR")
        empty = wp5.status_summary(self.run_dir / "nope")
        self.assertEqual(empty["vaults"], {})

    def test_floor_and_tail_settlements_pre_checked(self):
        # C8 remainder 5a: the floor used to refuse as a
        # "zero-fee CET" and tails were unwired because the
        # nonce burned before the Rust cross-check. Now the
        # secret-free check-cet runs first and step 0 settles
        # like its byte-identical tail: one output, the user
        # pays the 200-sat relay fee out of the whole vault.
        self._mark_funding_confirmed()
        total = 2 * self.record["collateral_sats_per_side"]
        floor = lifecycle.cet_payout(self.record["p0_cents"],
                                     self.record["mint_cents"],
                                     total, 0)
        result = wp5.complete(
            self.run_dir, currency="USD",
            p1_cents=floor["price_cents"],
            oracle_secret=ORACLE_SECRET)
        self.assertEqual(result["payout"]["step"], 0)
        self.assertEqual(int(result["cet"]["user_output_sats"]),
                         total - wp5.CET_FEE_SATS)
        self.assertEqual(int(result["cet"]["outputs"]), 1)

    def test_tail_301_completes_and_tamper_burns_nothing(self):
        self._mark_funding_confirmed()
        total = 2 * self.record["collateral_sats_per_side"]
        setup = Path(self.record["setup_file"])
        honest = setup.read_bytes()
        tampered = bytearray(honest)
        tampered[-70] ^= 1  # inside the last adaptor signature
        setup.write_bytes(bytes(tampered))
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(self.run_dir, currency="USD",
                         p1_cents=self.record["p0_cents"] // 3,
                         oracle_secret=ORACLE_SECRET)
        # The cross-check refused BEFORE the burn: no used-nonce
        # registry, and the honest setup then settles tail 301.
        self.assertFalse((self.run_dir / "used-nonces.json").exists())
        setup.write_bytes(honest)
        result = wp5.complete(
            self.run_dir, currency="USD",
            p1_cents=self.record["p0_cents"] // 3,
            oracle_secret=ORACLE_SECRET)
        self.assertEqual(result["payout"]["step"], 301)
        self.assertEqual(result["payout"]["user_sats"], total)
        self.assertEqual(int(result["cet"]["user_output_sats"]),
                         total - wp5.CET_FEE_SATS)
        self.assertEqual(int(result["cet"]["outputs"]), 1)
        # A roll from the tail refuses by name (no real price).
        import json
        path = self.run_dir / "state.json"
        state = json.loads(path.read_text())
        state["vaults"]["USD"]["status"] = "cet-confirmed"
        path.write_text(json.dumps(state))
        with self.assertRaisesRegex(wp5.Wp5Error, "tail"):
            wp5.roll_plan(self.run_dir, currency="USD")

    def test_tail_302_completes_at_the_cap_split(self):
        self._mark_funding_confirmed()
        total = 2 * self.record["collateral_sats_per_side"]
        cap = lifecycle.cet_payout(self.record["p0_cents"],
                                   self.record["mint_cents"],
                                   total, 300)
        result = wp5.complete(
            self.run_dir, currency="USD",
            p1_cents=self.record["p0_cents"] * 3,
            oracle_secret=ORACLE_SECRET)
        self.assertEqual(result["payout"]["step"], 302)
        self.assertEqual((result["payout"]["user_sats"],
                          result["payout"]["hp_sats"]),
                         (cap["user_sats"], cap["hp_sats"]))
        self.assertEqual(int(result["cet"]["outputs"]), 2)
        self.assertEqual(int(result["cet"]["hp_sats"]),
                         cap["hp_sats"] - wp5.CET_FEE_SATS)

    def test_roll_plan_and_roll_setup_gates(self):
        import json
        # Settle the fixture vault on paper at the -30% trigger
        # (step 40): the roll is due early and is the top-up shape.
        path = self.run_dir / "state.json"
        state = json.loads(path.read_text())
        record = state["vaults"]["USD"]
        total = 2 * record["collateral_sats_per_side"]
        payout = lifecycle.cet_payout(record["p0_cents"],
                                      record["mint_cents"],
                                      total, 40)
        record.update({
            "status": "cet-confirmed", "payout": payout,
            "cet": {"cet_txid": "cd" * 32},
            "settlement_p1_cents": payout["price_cents"],
        })
        path.write_text(json.dumps(state))
        plan = wp5.roll_plan(self.run_dir, currency="USD",
                             now=self.created)
        self.assertEqual(plan["shape"], "top-up")
        self.assertTrue(plan["trigger"])
        self.assertTrue(plan["due"])
        # Exact arithmetic: payouts + top-up = reopened + fee.
        self.assertEqual(
            plan["user_payout_sats"] + plan["hp_payout_net_sats"]
            + plan["hp_top_up_sats"],
            plan["reopened_total_sats"] + plan["roll_fee_sats"])
        hp_script = record["hp_payout_script_hex"]
        # A top-up one satoshi short refuses before any roll file
        # exists; so does the right amount to the wrong script.
        for bad in (f"{'ee' * 32}:0:{plan['hp_top_up_sats'] - 1}:"
                    f"{hp_script}",
                    f"{'ee' * 32}:0:{plan['hp_top_up_sats']}:"
                    f"{USER_SCRIPT}"):
            with self.assertRaises(wp5.Wp5Error):
                wp5.roll_setup(
                    self.run_dir, currency="USD", topup_utxo=bad,
                    reopened_created_at=self.created + 3600,
                    oracle_secret=ORACLE_SECRET,
                    tx_status_fn=_ready_read)
        for name in ("roll-oracle-nonce-usd.key",
                     "roll-announcement-usd.json",
                     "roll-setup-usd.bin"):
            self.assertFalse((self.run_dir / name).exists(), name)
        roll = wp5.roll_setup(
            self.run_dir, currency="USD",
            topup_utxo=f"{'ee' * 32}:0:{plan['hp_top_up_sats']}:"
                       f"{hp_script}",
            reopened_created_at=self.created + 3600,
            oracle_secret=ORACLE_SECRET, tx_status_fn=_ready_read)
        self.assertEqual(roll["status"],
                         "roll-setup-built-not-broadcast")
        self.assertEqual(roll["hp_top_up_sats"],
                         plan["hp_top_up_sats"])
        self.assertEqual(len(roll["roll_txid"]), 64)
        self.assertNotEqual(roll["reopened_vault_id"],
                            record["vault_id"])
        for name in ("roll-oracle-nonce-usd.key",
                     "roll-setup-usd.bin"):
            mode = os.stat(self.run_dir / name).st_mode
            self.assertEqual(mode & 0o077, 0, name)
        # A second roll setup refuses; status names the roll
        # without echoing its tx hex.
        with self.assertRaises(wp5.Wp5Error):
            wp5.roll_setup(
                self.run_dir, currency="USD",
                topup_utxo=f"{'ee' * 32}:0:{plan['hp_top_up_sats']}:"
                           f"{hp_script}",
                reopened_created_at=self.created + 7200,
                oracle_secret=ORACLE_SECRET,
                tx_status_fn=_ready_read)
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertEqual(entry["roll_roll_txid"], roll["roll_txid"])
        self.assertNotIn(roll["roll_tx_hex"], json.dumps(entry))
        # Inside the band (par, step 100) the roll is not due
        # before maturity, in plan and in setup alike.
        state = json.loads(path.read_text())
        record = state["vaults"]["USD"]
        del record["roll"]
        record["payout"] = lifecycle.cet_payout(
            record["p0_cents"], record["mint_cents"], total, 100)
        path.write_text(json.dumps(state))
        plan = wp5.roll_plan(self.run_dir, currency="USD",
                             now=self.created)
        self.assertFalse(plan["due"])
        self.assertEqual(plan["due_at"], record["maturity"])
        with self.assertRaises(wp5.Wp5Error):
            wp5.roll_setup(
                self.run_dir, currency="USD",
                topup_utxo=f"{'ee' * 32}:0:{plan['hp_top_up_sats']}:"
                           f"{hp_script}",
                reopened_created_at=self.created + 3600,
                oracle_secret=ORACLE_SECRET,
                tx_status_fn=_ready_read)


    def _settle(self, step):
        import json
        path = self.run_dir / "state.json"
        state = json.loads(path.read_text())
        record = state["vaults"]["USD"]
        total = 2 * record["collateral_sats_per_side"]
        payout = lifecycle.cet_payout(record["p0_cents"],
                                      record["mint_cents"],
                                      total, step)
        record.update({
            "status": "cet-confirmed", "payout": payout,
            "cet": {"cet_txid": "cd" * 32},
            "settlement_p1_cents": payout["price_cents"],
        })
        record.pop("topup", None)
        record.pop("roll", None)
        path.write_text(json.dumps(state))
        return record

    @staticmethod
    def _finalized_topup_tx(change_txid, change_vout, outputs,
                            witness=(b"sig", b"pub"), version=2,
                            locktime=0, sequence=0xFFFFFFFF):
        def varint(n):
            return bytes([n]) if n < 0xFD else \
                b"\xfd" + n.to_bytes(2, "little")

        tx = version.to_bytes(4, "little")
        if witness is not None:
            tx += b"\x00\x01"
        tx += varint(1) + bytes.fromhex(change_txid)[::-1]
        tx += change_vout.to_bytes(4, "little") + varint(0)
        tx += sequence.to_bytes(4, "little")
        tx += varint(len(outputs))
        for value, script_hex in outputs:
            script = bytes.fromhex(script_hex)
            tx += value.to_bytes(8, "little") + varint(len(script))
            tx += script
        if witness is not None:
            tx += varint(len(witness))
            for item in witness:
                tx += varint(len(item)) + item
        return (tx + locktime.to_bytes(4, "little")).hex()

    def test_topup_funding_path_end_to_end(self):
        # WP6: roll-plan named the exact 500-sat top-up (par
        # settlement, step 100) but nothing built the tx creating
        # that UTXO -- the operator hand-built it. Now topup-setup
        # builds the PSBT from the HP change UTXO, record-topup
        # verifies the finalized tx exactly, broadcast posts the
        # recorded hex, confirm-topup binds it on chain, and
        # roll-setup consumes the confirmed spec by default.
        import base64
        import json
        record = self._settle(100)
        hp_script = record["hp_payout_script_hex"]
        plan = wp5.roll_plan(self.run_dir, currency="USD",
                             now=self.created)
        self.assertEqual(plan["hp_top_up_sats"], 500)
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertIn("topup-setup", entry["next_step"])
        self.assertIn("500 sats", entry["next_step"])
        change_utxo = f"{'ee' * 32}:2:100000:{HP_SCRIPT}"
        seen = []

        def verifying_read(txid, require_unspent_vout=None,
                           expected_output=None):
            seen.append((txid, require_unspent_vout,
                         expected_output))
            return {"ready": True}

        topup = wp5.topup_setup(self.run_dir, currency="USD",
                                change_utxo=change_utxo,
                                tx_status_fn=verifying_read)
        self.assertEqual(seen, [("ee" * 32, 2,
                                 (2, HP_SCRIPT, 100_000))])
        self.assertEqual(topup["status"], "psbt-built")
        self.assertEqual(topup["amount_sats"], 500)
        self.assertEqual(topup["fee_sats"], wp5.TOPUP_FEE_SATS)
        self.assertEqual(topup["change_sats"], 100_000 - 500 - 200)
        # BIP 174 PSBT carrying the witnessUtxo (change value +
        # script) the block-0 wallet node needs to sign.
        raw_psbt = base64.b64decode(topup["psbt_b64"])
        self.assertTrue(raw_psbt.startswith(b"psbt\xff"))
        witness_utxo = (100_000).to_bytes(8, "little") \
            + bytes([len(bytes.fromhex(HP_SCRIPT))]) \
            + bytes.fromhex(HP_SCRIPT)
        self.assertIn(b"\x01\x01" + bytes([len(witness_utxo)])
                      + witness_utxo, raw_psbt)
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertEqual(entry["topup_status"], "psbt-built")
        self.assertEqual(entry["topup_amount_sats"], 500)
        self.assertIn("record-topup", entry["next_step"])
        blob = json.dumps(entry)
        self.assertNotIn(topup["psbt_b64"], blob)
        self.assertNotIn(hp_script, blob)
        # Broadcast before record-topup refuses without posting.
        with self.assertRaises(wp5.Wp5Error):
            wp5.broadcast(self.run_dir, currency="USD",
                          what="topup", post_fn=lambda *a: 1 / 0)
        final_hex = self._finalized_topup_tx(
            "ee" * 32, 2, [(500, hp_script),
                           (topup["change_sats"], HP_SCRIPT)])
        recorded = wp5.record_topup(self.run_dir, currency="USD",
                                    tx_hex=final_hex)
        self.assertEqual(recorded["status"],
                         "recorded-awaiting-broadcast")
        self.assertEqual(recorded["txid"], topup["txid"])
        again = wp5.record_topup(self.run_dir, currency="USD",
                                  tx_hex=final_hex)
        self.assertEqual(again["txid"], recorded["txid"])
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertIn("broadcast --currency USD --what topup",
                      entry["next_step"])
        self.assertNotIn(final_hex, json.dumps(entry))
        posted = []
        broadcast = wp5.broadcast(
            self.run_dir, currency="USD", what="topup",
            post_fn=lambda url, tx: posted.append(tx) or
            (200, recorded["txid"]))
        self.assertEqual(posted, [final_hex])
        self.assertEqual(broadcast["broadcast_via"],
                         "blockstream.info")
        self.assertEqual(broadcast["status"],
                         "recorded-awaiting-broadcast")
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertIn("confirm-topup", entry["next_step"])
        seen = {}

        def fake_read(txid, **kwargs):
            seen["txid"] = txid
            seen.update(kwargs)
            return {"ready": True, "confirmations": 2,
                    "status": {"confirmed": True,
                               "block_height": 335_600,
                               "block_hash": "ab" * 32},
                    "sources": {"blockstream.info": 2,
                                "rbitcoin.space": 2}}

        confirmed = wp5.confirm_topup(self.run_dir, currency="USD",
                                      tx_status_fn=fake_read)
        self.assertEqual(confirmed["status"], "confirmed")
        self.assertEqual(confirmed["block_height"], 335_600)
        self.assertEqual(confirmed["utxo_spec"],
                         f"{recorded['txid']}:0:500:{hp_script}")
        self.assertEqual(seen["txid"], recorded["txid"])
        self.assertEqual(seen["require_unspent_vout"], 0)
        self.assertEqual(seen["expected_inputs"], [
            (0, "ee" * 32, 2, HP_SCRIPT, 100_000)])
        self.assertEqual(seen["expected_outputs"], [
            (0, hp_script, 500),
            (1, HP_SCRIPT, topup["change_sats"])])
        self.assertEqual(seen["expected_version"], 2)
        self.assertEqual(seen["expected_locktime"], 0)
        self.assertEqual(seen["expected_sequences"], [0xFFFFFFFF])
        # Idempotent after confirmation: no re-read, no re-post.
        again = wp5.confirm_topup(self.run_dir, currency="USD",
                                  tx_status_fn=lambda *a, **k: 1 / 0)
        self.assertEqual(again["status"], "confirmed")
        again = wp5.broadcast(self.run_dir, currency="USD",
                              what="topup", post_fn=lambda *a: 1 / 0)
        self.assertEqual(again["status"], "confirmed")
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertEqual(entry["topup_txid"], recorded["txid"])
        self.assertIn("roll-setup", entry["next_step"])
        # roll-setup with no --topup-utxo uses the confirmed spec
        # (re-verified on chain there); due at maturity (par).
        roll = wp5.roll_setup(
            self.run_dir, currency="USD",
            reopened_created_at=record["maturity"],
            oracle_secret=ORACLE_SECRET, tx_status_fn=_ready_read)
        self.assertEqual(roll["status"],
                         "roll-setup-built-not-broadcast")
        self.assertEqual(roll["topup_utxo"], confirmed["utxo_spec"])
        self.assertEqual(roll["hp_top_up_sats"], 500)

    def test_topup_setup_refusals(self):
        import json
        # Withdrawal shape (step 103): no top-up to fund, refused
        # by name; status says so instead of naming topup-setup.
        self._settle(103)
        plan = wp5.roll_plan(self.run_dir, currency="USD",
                             now=self.created)
        self.assertEqual(plan["shape"], "withdrawal")
        with self.assertRaisesRegex(wp5.Wp5Error, "withdrawal"):
            wp5.topup_setup(
                self.run_dir, currency="USD",
                change_utxo=f"{'ee' * 32}:2:100000:{HP_SCRIPT}",
                tx_status_fn=_ready_read)
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertIn("withdrawal shape", entry["next_step"])
        self._settle(100)
        # roll-setup without a spec and no confirmed top-up
        # refuses by name.
        with self.assertRaisesRegex(wp5.Wp5Error,
                                    "no confirmed USD top-up"):
            wp5.roll_setup(self.run_dir, currency="USD",
                           reopened_created_at=self.created,
                           oracle_secret=ORACLE_SECRET,
                           tx_status_fn=_ready_read)
        # Unverified change UTXO: bound read not ready, nothing
        # recorded.
        not_ready = {"ready": False, "corroborated": True,
                     "status": {"confirmed": True},
                     "endpoint_errors": {}}
        with self.assertRaisesRegex(wp5.Wp5Error, "top-up change"):
            wp5.topup_setup(
                self.run_dir, currency="USD",
                change_utxo=f"{'ee' * 32}:2:100000:{HP_SCRIPT}",
                tx_status_fn=lambda *a, **k: not_ready)
        # Change too small: remainder below the 330-sat dust
        # limit, and below top-up + fee outright, both refuse
        # with the numbers before any state write.
        for value in (500 + 200 + 329, 600):
            with self.assertRaisesRegex(wp5.Wp5Error, "dust"):
                wp5.topup_setup(
                    self.run_dir, currency="USD",
                    change_utxo=f"{'ee' * 32}:2:{value}:{HP_SCRIPT}",
                    tx_status_fn=_ready_read)
        state = json.loads((self.run_dir / "state.json").read_text())
        self.assertNotIn("topup", state["vaults"]["USD"])
        # Exactly at the dust limit it builds; a second
        # topup-setup refuses naming the recorded status, same
        # change UTXO or a different one.
        topup = wp5.topup_setup(
            self.run_dir, currency="USD",
            change_utxo=f"{'ee' * 32}:2:{500 + 200 + 330}:"
                        f"{HP_SCRIPT}",
            tx_status_fn=_ready_read)
        self.assertEqual(topup["change_sats"], 330)
        for change in (f"{'ee' * 32}:2:{500 + 200 + 330}:"
                       f"{HP_SCRIPT}",
                       f"{'ff' * 32}:0:100000:{HP_SCRIPT}"):
            with self.assertRaisesRegex(wp5.Wp5Error,
                                        "psbt-built"):
                wp5.topup_setup(self.run_dir, currency="USD",
                                change_utxo=change,
                                tx_status_fn=_ready_read)

    def test_record_topup_refusals_and_confirm_not_ready(self):
        import json
        record = self._settle(100)
        hp_script = record["hp_payout_script_hex"]
        topup = wp5.topup_setup(
            self.run_dir, currency="USD",
            change_utxo=f"{'ee' * 32}:2:100000:{HP_SCRIPT}",
            tx_status_fn=_ready_read)
        change_sats = topup["change_sats"]
        good = [(500, hp_script), (change_sats, HP_SCRIPT)]
        # Wrong output amount (fee preserved by shifting sats to
        # change), wrong output script, wrong input outpoint,
        # wrong fee (change shaved), no witness, wrong sequence:
        # each refuses by name, state stays psbt-built.
        bad_txs = [
            (self._finalized_topup_tx(
                "ee" * 32, 2,
                [(499, hp_script), (change_sats + 1, HP_SCRIPT)]),
             "outputs"),
            (self._finalized_topup_tx(
                "ee" * 32, 2,
                [(500, USER_SCRIPT), (change_sats, HP_SCRIPT)]),
             "outputs"),
            (self._finalized_topup_tx("ff" * 32, 2, good),
             "change outpoint"),
            (self._finalized_topup_tx(
                "ee" * 32, 2,
                [(500, hp_script), (change_sats - 100, HP_SCRIPT)]),
             "implied fee"),
            (self._finalized_topup_tx("ee" * 32, 2, good,
                                      witness=None),
             "no witness"),
            (self._finalized_topup_tx("ee" * 32, 2, good,
                                      sequence=0xFFFFFFFD),
             "sequence"),
        ]
        for tx_hex, named in bad_txs:
            with self.assertRaisesRegex(wp5.Wp5Error, named):
                wp5.record_topup(self.run_dir, currency="USD",
                                 tx_hex=tx_hex)
            state = json.loads(
                (self.run_dir / "state.json").read_text())
            self.assertEqual(
                state["vaults"]["USD"]["topup"]["status"],
                "psbt-built")
            self.assertNotIn("tx_hex",
                             state["vaults"]["USD"]["topup"])
        recorded = wp5.record_topup(
            self.run_dir, currency="USD",
            tx_hex=self._finalized_topup_tx("ee" * 32, 2, good))
        # A different tx after recording refuses.
        with self.assertRaisesRegex(wp5.Wp5Error, "different"):
            wp5.record_topup(
                self.run_dir, currency="USD",
                tx_hex=self._finalized_topup_tx(
                    "ee" * 32, 2,
                    [(500, hp_script),
                     (change_sats - 1, HP_SCRIPT)]))
        # Confirm against a not-ready view refuses, state
        # unchanged (still recorded, no spec stored).
        view = {"ready": False, "corroborated": True,
                "status": {"confirmed": False},
                "endpoint_errors": []}
        with self.assertRaises(wp5.Wp5Error):
            wp5.confirm_topup(self.run_dir, currency="USD",
                               tx_status_fn=lambda *a, **k: view)
        state = json.loads((self.run_dir / "state.json").read_text())
        stored = state["vaults"]["USD"]["topup"]
        self.assertEqual(stored["status"],
                         "recorded-awaiting-broadcast")
        self.assertEqual(stored["txid"], recorded["txid"])
        self.assertNotIn("utxo_spec", stored)


    def test_withdrawal_roll_setup_broadcast_confirm(self):
        # WP6 SATUSD leg: settled at step 103, the roll is the
        # withdrawal shape (HP excess after the fee). roll-setup
        # used to refuse it by name, stranding the maturity roll;
        # now it builds through roll-withdraw-setup, verifying
        # both CET payouts unspent on chain first, and broadcast
        # --what roll + confirm-roll close the operator path.
        import json
        record = self._settle(103)
        plan = wp5.roll_plan(self.run_dir, currency="USD",
                             now=self.created)
        self.assertEqual(plan["shape"], "withdrawal")
        self.assertGreater(plan["hp_excess_sats"], 330)
        self.assertEqual(
            plan["user_payout_sats"] + plan["hp_payout_net_sats"],
            plan["reopened_total_sats"] + plan["roll_fee_sats"]
            + plan["hp_excess_sats"])
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertIn("roll-setup --currency USD",
                      entry["next_step"])
        # A top-up UTXO for a withdrawal roll refuses by name;
        # not due before maturity refuses; a CET payout the
        # chain view does not prove unspent refuses before any
        # roll file exists.
        with self.assertRaisesRegex(wp5.Wp5Error, "withdrawal"):
            wp5.roll_setup(
                self.run_dir, currency="USD",
                topup_utxo=f"{'ee' * 32}:0:500:"
                           f"{record['hp_payout_script_hex']}",
                reopened_created_at=record["maturity"],
                oracle_secret=ORACLE_SECRET,
                tx_status_fn=_ready_read)
        with self.assertRaisesRegex(wp5.Wp5Error, "not due"):
            wp5.roll_setup(
                self.run_dir, currency="USD",
                reopened_created_at=self.created + 3600,
                oracle_secret=ORACLE_SECRET,
                tx_status_fn=_ready_read)
        not_ready = {"ready": False, "corroborated": True,
                     "status": {"confirmed": True},
                     "endpoint_errors": {}}
        with self.assertRaisesRegex(wp5.Wp5Error,
                                    "user CET payout"):
            wp5.roll_setup(
                self.run_dir, currency="USD",
                reopened_created_at=record["maturity"],
                oracle_secret=ORACLE_SECRET,
                tx_status_fn=lambda *a, **k: not_ready)
        for name in ("roll-oracle-nonce-usd.key",
                     "roll-announcement-usd.json",
                     "roll-setup-usd.bin"):
            self.assertFalse((self.run_dir / name).exists(), name)
        seen = []

        def verifying_read(txid, require_unspent_vout=None,
                           expected_output=None):
            seen.append((txid, require_unspent_vout,
                         expected_output))
            return {"ready": True}

        roll = wp5.roll_setup(
            self.run_dir, currency="USD",
            reopened_created_at=record["maturity"],
            oracle_secret=ORACLE_SECRET,
            tx_status_fn=verifying_read)
        self.assertEqual(seen, [
            ("cd" * 32, 0, (0, record["user_payout_script_hex"],
                            plan["user_payout_sats"])),
            ("cd" * 32, 1, (1, record["hp_payout_script_hex"],
                            plan["hp_payout_net_sats"]))])
        self.assertEqual(roll["shape"], "withdrawal")
        self.assertEqual(roll["hp_excess_sats"],
                         plan["hp_excess_sats"])
        self.assertEqual(roll["hp_top_up_sats"], 0)
        self.assertIsNone(roll["topup_utxo"])
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertEqual(entry["roll_shape"], "withdrawal")
        self.assertIn("broadcast --currency USD --what roll",
                      entry["next_step"])
        self.assertNotIn(roll["roll_tx_hex"], json.dumps(entry))
        posted = []
        broadcast = wp5.broadcast(
            self.run_dir, currency="USD", what="roll",
            post_fn=lambda url, tx: posted.append(tx) or
            (200, roll["roll_txid"]))
        self.assertEqual(posted, [roll["roll_tx_hex"]])
        self.assertEqual(broadcast["broadcast_via"],
                         "blockstream.info")
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertIn("confirm-roll", entry["next_step"])
        seen = {}

        def fake_read(txid, **kwargs):
            seen["txid"] = txid
            seen.update(kwargs)
            return {"ready": True, "confirmations": 1,
                    "status": {"confirmed": True,
                               "block_height": 335_900,
                               "block_hash": "ab" * 32},
                    "sources": {"blockstream.info": 1,
                                "rbitcoin.space": 1}}

        confirmed = wp5.confirm_roll(self.run_dir, currency="USD",
                                      tx_status_fn=fake_read)
        self.assertEqual(confirmed["status"], "roll-confirmed")
        self.assertEqual(seen["txid"], roll["roll_txid"])
        self.assertEqual(seen["require_unspent_vout"], 0)
        self.assertEqual(seen["expected_inputs"], [
            (0, "cd" * 32, 0, record["user_payout_script_hex"],
             plan["user_payout_sats"]),
            (1, "cd" * 32, 1, record["hp_payout_script_hex"],
             plan["hp_payout_net_sats"])])
        self.assertEqual(seen["expected_outputs"], [
            (0, roll["vault_script_hex"],
             2 * roll["reopened_collateral_sats_per_side"]),
            (1, record["hp_payout_script_hex"],
             plan["hp_excess_sats"])])
        self.assertEqual(seen["expected_sequences"],
                         [0xFFFFFFFF, 0xFFFFFFFF])
        # Idempotent after confirmation: no re-read, no re-post.
        again = wp5.confirm_roll(self.run_dir, currency="USD",
                                  tx_status_fn=lambda *a, **k: 1 / 0)
        self.assertEqual(again["status"], "roll-confirmed")
        again = wp5.broadcast(self.run_dir, currency="USD",
                              what="roll",
                              post_fn=lambda *a: 1 / 0)
        self.assertEqual(again["status"], "roll-confirmed")
        entry = wp5.status_summary(self.run_dir,
                                   currency="USD")["vaults"]["USD"]
        self.assertIn("roll confirmed", entry["next_step"])


class PropertyVerificationRegressionTests(unittest.TestCase):
    """Defects found by scripts/verify_wp5_properties.py
    (2026-12-17): each refused only after the fix."""

    def _run_dir(self, record=None, raw=None):
        import json
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        (path / "state.json").write_text(
            raw if raw is not None
            else json.dumps({"vaults": {"USD": record}}))
        return path

    def _record(self, **over):
        record = {
            "currency": "USD", "status": "cet-confirmed",
            "p0_cents": 9_000_000, "mint_cents": 10_000,
            "collateral_sats_per_side": 111_111,
            "maturity": 1_800_604_800, "cet_fee_sats": 200,
            "hp_payout_script_hex": HP_SCRIPT,
            "user_payout_script_hex": USER_SCRIPT,
            "payout": lifecycle.cet_payout(9_000_000, 10_000,
                                           222_222, 100)}
        record.update(over)
        return record

    def test_utxo_spec_strict(self):
        for spec in ("zz" * 32 + f":0:1000:{USER_SCRIPT}",
                     f"{'aa' * 32}:0:1000:",
                     f"{'aa' * 32}:0:0:{USER_SCRIPT}",
                     f"{'aa' * 32}:9999999999:1000:{USER_SCRIPT}",
                     f"{'aa' * 32}:²:1000:{USER_SCRIPT}",
                     f"{'aa' * 32}:0:9999999999999999:{USER_SCRIPT}"):
            with self.assertRaises(wp5.Wp5Error):
                wp5._parse_utxo_spec(spec, "x")

    def test_malformed_state_is_one_refusal(self):
        for raw in ("{}", "[]", "{", '{"vaults": {"USD": "x"}}'):
            path = self._run_dir(raw=raw)
            with self.assertRaises(wp5.Wp5Error):
                wp5.status_summary(path)
            with self.assertRaises(wp5.Wp5Error):
                wp5.discard_vault(path, currency="USD")

    def test_corrupted_payout_never_sizes_a_roll(self):
        for mutate in (
                lambda m: m["payout"].update(user_sats=-1),
                lambda m: m["payout"].update(step=True),
                lambda m: m["payout"].update(price_bps=999_999),
                lambda m: m.update(cet_fee_sats=200.0),
                lambda m: m.update(payout="x")):
            record = self._record()
            mutate(record)
            with self.assertRaises(wp5.Wp5Error):
                wp5._roll_plan_record(record, 300)

    def test_malformed_chain_view_never_settles(self):
        record = self._record(
            status="cet-completed-awaiting-broadcast",
            funding_txid="bb" * 32,
            vault_script_hex="5120" + "33" * 32,
            cet={"cet_txid": "ee" * 32})
        for view in ([], {"ready": 1}, {"ready": True},
                     {"ready": False, "status": None}):
            path = self._run_dir(record)
            before = (path / "state.json").read_bytes()
            with self.assertRaises(wp5.Wp5Error):
                wp5.confirm_cet(path, currency="USD",
                                tx_status_fn=lambda *a, **k: view)
            self.assertEqual((path / "state.json").read_bytes(),
                             before)

    def test_unknown_roll_shape_and_nonconservation_refuse(self):
        roll = {"status": "roll-setup-built-not-broadcast",
                "roll_tx_hex": "00", "shape": "evil",
                "cet_txid": "ee" * 32, "roll_txid": "ff" * 32,
                "user_payout_sats": 100_000,
                "hp_payout_net_sats": 90_000,
                "vault_script_hex": "5120" + "33" * 32,
                "reopened_collateral_sats_per_side": 50_000,
                "hp_excess_sats": 0, "roll_fee_sats": 300}
        for shape in ("evil", "withdrawal"):
            record = self._record(roll=dict(roll, shape=shape))
            with self.assertRaises(wp5.Wp5Error):
                wp5.confirm_roll(
                    self._run_dir(record), currency="USD",
                    tx_status_fn=lambda *a, **k: {"ready": True})

    def test_txid_and_caller_types(self):
        for tx in ("zz", "", (2).to_bytes(4, "little").hex()
                   + "0000" + "00000000"):
            with self.assertRaises(wp5.Wp5Error):
                wp5._tx_txid(tx)
        with self.assertRaises(wp5.Wp5Error):
            wp5.scaled_mint(9_000_000, ["USD"])
        with self.assertRaises(wp5.Wp5Error):
            wp5.scaled_mint(2 ** 64, "USD")
        path = self._run_dir(self._record(status="cet-confirmed",
                                          settlement_p1_cents=1))
        with self.assertRaises(wp5.Wp5Error):
            wp5.complete(path, currency="USD", p1_cents=1.0)

    def test_complete_partial_record_refuses_by_name(self):
        # Hosted property dispatch 2026-12-18: the tails made
        # every positive price reachable in complete(), and a
        # record lacking setup fields leaked KeyError
        # 'user_pubkey'. Every required field now refuses as
        # Wp5Error, atomically, before any nonce burn.
        full = self._record(
            status="funding-confirmed", created_at=1_800_000_000,
            user_pubkey="ab" * 32, hp_pubkey="cd" * 32,
            setup_file="setup.json",
            announcement_file="announcement.json")
        for name in ("p0_cents", "mint_cents", "created_at",
                     "user_pubkey", "hp_pubkey", "setup_file",
                     "announcement_file"):
            for mutate in (lambda m, n=name: m.pop(n),
                           lambda m, n=name: m.update({n: []})):
                record = dict(full)
                mutate(record)
                path = self._run_dir(record)
                before = (path / "state.json").read_bytes()
                with self.assertRaises(wp5.Wp5Error):
                    wp5.complete(path, currency="USD", p1_cents=1)
                self.assertEqual((path / "state.json").read_bytes(),
                                 before)
                self.assertFalse((path / "used-nonces.json").exists())

if __name__ == "__main__":
    unittest.main()
