# A15 driver wiring, final setup step: a cohort-pinned currency
# builds its vault through the Rust `cohort-setup` mode (pinned
# two-tier set, variable-length SFDC grids, no per-vault
# announcement), reopening re-verifies pin, record and blob, the
# uncovered cases refuse by name, and the unpinned per-vault path
# is unchanged.
#
# Emulation, labelled: the tiers are a real threshold DKG and real
# FROST-signed announcements in one process (threshold_cohort),
# the chain read is the ready-read stand-in the WP5 tests use, the
# funding UTXOs are fakes, both party secrets sit in one run dir
# as they do in the per-vault prototype, and nothing broadcasts.
# What is real: every signature, the MuSig2 sessions, the SFDC
# blob and every gate it passes. Consensus is the regtest step,
# not this file's claim. Test only: no mainnet, no real funds.

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from prototype import cohort_driver as cd
from prototype import wp5
from prototype.oracle import cohort_attestation as cohort
from prototype.oracle import threshold_cohort as tc

NOW = 1_799_000_000
DAY = 86_400
MATURITY = tc.cohort_maturity_for_mint(NOW)
USER_SCRIPT = "0014" + "11" * 20
HP_SCRIPT = "0014" + "22" * 20
USER_UTXO = f"{'aa' * 32}:0:241111:{USER_SCRIPT}"
HP_UTXO = f"{'bb' * 32}:1:241111:{HP_SCRIPT}"
P0 = 9_000_000          # design rate: mint 10,000, 111,111/side


def _ready_read(*args, **kwargs):
    return {"ready": True}


def _bin_fresh():
    """The wp5_setup binary, no older than the sources it is
    built from (the library and its own bin; an example another
    front is editing is not a dependency of this binary)."""
    binary = wp5.RUST_BIN
    if not binary.exists():
        return False, ("wp5_setup binary not built; (cd prototype "
                       "&& cargo build --offline --bin wp5_setup)")
    proto = Path(__file__).resolve().parent.parent
    sources = list((proto / "sfd-vault" / "src").rglob("*.rs"))
    sources += [proto / "Cargo.toml",
                proto / "sfd-vault" / "Cargo.toml"]
    if binary.stat().st_mtime < max(s.stat().st_mtime
                                    for s in sources):
        return False, ("wp5_setup binary is STALE against "
                       "sfd-vault/src; rebuild before trusting "
                       "these tests")
    return True, ""


_FRESH, _REASON = _bin_fresh()


def _setup(run_dir, **kw):
    kw.setdefault("currency", "USD")
    kw.setdefault("p0_cents", P0)
    kw.setdefault("user_utxo", USER_UTXO)
    kw.setdefault("hp_utxo", HP_UTXO)
    kw.setdefault("user_change_script", USER_SCRIPT)
    kw.setdefault("hp_change_script", HP_SCRIPT)
    kw.setdefault("tx_status_fn", _ready_read)
    return wp5.setup_vault(run_dir, **kw)


@unittest.skipUnless(_FRESH, _REASON)
class CohortWp5SetupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # One real cohort: two threshold DKGs, FROST-signed
        # announcements 9 days before maturity, then the whole
        # driver path from zero -- pin, setup -- once, because
        # the DKGs and the 556 pre-signed CETs are the slow part.
        events = tc.make_cohort_set(currency="USD",
                                    maturity=MATURITY,
                                    now=MATURITY - 9 * DAY)
        cls.signed = {
            "normal": tc.sign_announcement(events["normal"],
                                           [1, 2, 3, 4, 5]),
            "stress": tc.sign_announcement(events["stress"],
                                           [1, 2, 3, 4, 5, 6])}
        cls.tier_pubkeys = {t: e.announcement["oracle_pubkey"]
                            for t, e in events.items()}
        cls.tmp = tempfile.TemporaryDirectory()
        cls.run_dir = Path(cls.tmp.name) / "run"
        cls.summary = wp5.pin_cohort(
            cls.run_dir, currency="USD", candidates=[cls.signed],
            tier_pubkeys=cls.tier_pubkeys, now=NOW)
        cls.pin = wp5.load_cohort_pin(
            cls.run_dir, currency="USD",
            tier_pubkeys=cls.tier_pubkeys)
        cls.record = _setup(cls.run_dir)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_setup_consumes_the_pin(self):
        record, pin = self.record, self.pin
        terms, plan = cohort.cohort_plan_for_terms(P0, 10_000,
                                                   "2x")
        # The pinned table's own numbers at the design rate, and
        # the independent Python plan behind them.
        self.assertEqual((len(plan), plan[0]["bucket"],
                          plan[-1]["bucket"]), (5_501, 0, 5_500))
        self.assertEqual(record["oracle_mode"], "cohort")
        self.assertEqual(record["cohort_set_id"],
                         pin["cohort_set_id"])
        self.assertEqual(record["cohort_set_id"],
                         self.summary["cohort_set_id"])
        self.assertEqual(record["maturity"], MATURITY)
        self.assertEqual(MATURITY % DAY, 0)
        # Standardized terms, real mint kept apart: created is
        # maturity minus a week (here 20,800 s after the mint
        # second), never created+7d to the second of the mint.
        self.assertEqual(record["created_at"], MATURITY - 604_800)
        self.assertEqual(record["minted_at"], NOW)
        self.assertEqual(record["created_at"] - NOW, 20_800)
        self.assertEqual((record["mint_cents"],
                          record["collateral_sats_per_side"],
                          record["total_sats"]),
                         (10_000, 111_111, 222_222))
        self.assertEqual(terms["total_sats"], 222_222)
        self.assertEqual((record["cet_count_per_tier"],
                          record["cet_count"],
                          record["bucket_min"],
                          record["bucket_max"]),
                         (5_501, 11_002, 0, 5_500))
        self.assertEqual(record["status"],
                         "setup-built-not-broadcast")
        # No per-vault oracle material exists at all.
        self.assertNotIn("announcement_file", record)
        self.assertFalse((self.run_dir
                          / "announcement-usd.json").exists())
        self.assertFalse((self.run_dir
                          / "oracle-nonce-usd.key").exists())
        oracle_material = json.dumps(pin["signed_announcements"])
        for leaked in ("vault_id", record["vault_id"],
                       record["user_pubkey"], record["hp_pubkey"],
                       str(P0), "111111"):
            self.assertNotIn(leaked, oracle_material)
        # The parties' own blob is the opposite, on purpose: SFDC
        # header bound to this vault and this cohort, exact
        # length for 5,501 CETs a tier, tails included.
        blob = Path(record["setup_file"]).read_bytes()
        self.assertEqual(blob[:4], b"SFDC")
        self.assertEqual(len(blob), 74 + 64 + 2 * 5_501 * 69 + 64)
        self.assertEqual(len(blob), 759_340)
        self.assertEqual(blob[6:38].hex(), record["vault_id"])
        self.assertEqual(blob[38:70].hex(), pin["cohort_set_id"])
        self.assertEqual(int.from_bytes(blob[70:74], "big"), 5_501)
        self.assertEqual(record["setup_sha256"],
                         hashlib.sha256(blob).hexdigest())
        status = wp5.status_summary(self.run_dir, currency="USD")
        self.assertEqual(status["vaults"]["USD"]["cohort_set_id"],
                         pin["cohort_set_id"])
        self.assertEqual(
            status["vaults"]["USD"]["cet_count_per_tier"], 5_501)

    def test_reopening_reverifies_and_tampering_fails(self):
        verified = wp5.verify_cohort_setup(
            self.run_dir, currency="USD",
            tier_pubkeys=self.tier_pubkeys)
        self.assertTrue(verified["verified"])
        self.assertEqual((verified["cet_count_per_tier"],
                          verified["cet_count"],
                          verified["total_sats"],
                          verified["setup_bytes"]),
                         (5_501, 11_002, 222_222, 759_340))
        state_path = self.run_dir / "state.json"
        blob_path = Path(self.record["setup_file"])
        state0, blob0 = state_path.read_bytes(), blob_path.read_bytes()

        def restore():
            state_path.write_bytes(state0)
            blob_path.write_bytes(blob0)

        try:
            # One flipped signature byte: the recorded hash
            # catches it...
            blob = bytearray(blob0)
            blob[138 + 4 + 40] ^= 1
            blob_path.write_bytes(bytes(blob))
            with self.assertRaises(wp5.Wp5Error) as ctx:
                wp5.verify_cohort_setup(self.run_dir,
                                        currency="USD")
            self.assertIn("tampered", str(ctx.exception))
            # ...and an attacker who also rewrites the recorded
            # hash still loses to the Rust secret-free gate.
            state = json.loads(state0)
            state["vaults"]["USD"]["setup_sha256"] = \
                hashlib.sha256(bytes(blob)).hexdigest()
            state_path.write_text(json.dumps(state))
            with self.assertRaises(wp5.Wp5Error) as ctx:
                wp5.verify_cohort_setup(self.run_dir,
                                        currency="USD")
            self.assertIn("verify-cohort-setup failed",
                          str(ctx.exception))
            restore()
            # A swapped pin id does not replay.
            state = json.loads(state0)
            state["cohort_pin_journal"]["entries"][0][
                "cohort_set_id"] = "00" * 32
            state_path.write_text(json.dumps(state))
            with self.assertRaises(wp5.Wp5Error):
                wp5.verify_cohort_setup(self.run_dir,
                                        currency="USD")
            restore()
            # An edited record figure is not the pin's terms.
            state = json.loads(state0)
            state["vaults"]["USD"]["mint_cents"] += 1
            state_path.write_text(json.dumps(state))
            with self.assertRaises(wp5.Wp5Error) as ctx:
                wp5.verify_cohort_setup(self.run_dir,
                                        currency="USD")
            self.assertIn("mint_cents", str(ctx.exception))
        finally:
            restore()
        self.assertTrue(wp5.verify_cohort_setup(
            self.run_dir, currency="USD")["verified"])

    def _rust_cohort_args(self, expected=None):
        pin = self.pin
        args = wp5._cohort_rust_args(pin)
        if expected is not None:
            args[-1] = expected
        return args

    def test_fresh_session_seeds_and_expected_id_gate(self):
        record = self.record
        base = [str(wp5.RUST_BIN), "cohort-setup", "usd",
                str(P0), "10000", str(record["created_at"]),
                str(self.run_dir / "user.key"),
                str(self.run_dir / "hp.key")]
        tail = [str(wp5.CET_FEE_SATS),
                str(MATURITY + wp5.REFUND_GRACE_SECONDS),
                str(wp5.REFUND_FEE_EACH_SATS),
                str(wp5.FUNDING_FEE_EACH_SATS), USER_UTXO, HP_UTXO,
                USER_SCRIPT, HP_SCRIPT]
        # A cohort nobody pinned refuses before anything is
        # signed or written.
        wrong_out = Path(self.tmp.name) / "wrong.bin"
        proc = subprocess.run(
            base + self._rust_cohort_args("00" * 32) + tail
            + [str(wrong_out)], capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not the expected", proc.stderr)
        self.assertFalse(wrong_out.exists())
        # Identical inputs, second invocation: standardized
        # terms reproduce the vault id and the whole header, so
        # a deterministic master seed would reproduce the blob
        # (and reuse MuSig2 nonces the day the funding outpoint
        # differs). Fresh session seeds must not.
        again = Path(self.tmp.name) / "again.bin"
        proc = subprocess.run(
            base + self._rust_cohort_args() + tail + [str(again)],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(f"vault_id={record['vault_id']}", proc.stdout)
        first = Path(record["setup_file"]).read_bytes()
        second = again.read_bytes()
        self.assertEqual(first[:138], second[:138])
        self.assertNotEqual(first[138:], second[138:])

    def test_uncovered_cases_refuse_by_name(self):
        # complete/roll on the real cohort record.
        with self.assertRaises(wp5.Wp5Error) as ctx:
            wp5.complete(self.run_dir, currency="USD",
                         p1_cents=P0)
        self.assertIn("not wired for a cohort vault",
                      str(ctx.exception))
        with self.assertRaises(wp5.Wp5Error) as ctx:
            wp5._roll_plan_record(self.record, wp5.ROLL_FEE_SATS)
        self.assertIn("roll from a cohort CET", str(ctx.exception))
        # Setup-time refusals, each in a fresh pinned run dir,
        # before any chain read (the read would explode).
        def explode(*args, **kwargs):
            raise AssertionError("chain read on a refused setup")

        with tempfile.TemporaryDirectory() as tmp:
            wp5.pin_cohort(tmp, currency="USD",
                           candidates=[self.signed],
                           tier_pubkeys=self.tier_pubkeys, now=NOW)
            with self.assertRaises(wp5.Wp5Error) as ctx:
                _setup(tmp, oracle_secret=(7).to_bytes(32, "big"),
                       tx_status_fn=explode)
            self.assertIn("single-oracle secret",
                          str(ctx.exception))
            with self.assertRaises(wp5.Wp5Error) as ctx:
                _setup(tmp, created_at=NOW, tx_status_fn=explode)
            self.assertIn("exactly one week", str(ctx.exception))
        # A 1.5x pin a journal could carry from another tool:
        # pin-cohort refuses to write one, setup refuses to
        # build one as 2x.
        with tempfile.TemporaryDirectory() as tmp:
            pin = cd.choose_cohort(
                [self.signed], vault_key="USD", currency="USD",
                now=NOW, tier_pubkeys=self.tier_pubkeys,
                leverage_class="1.5x")
            journal = cd.CohortPinJournal()
            journal.record(pin, self.tier_pubkeys)
            Path(tmp, "state.json").write_text(json.dumps({
                "vaults": {},
                "cohort_pin_journal": journal.to_dict(),
                "cohort_tier_pubkeys": self.tier_pubkeys}))
            with self.assertRaises(wp5.Wp5Error) as ctx:
                _setup(tmp, tx_status_fn=explode)
            self.assertIn("2x only", str(ctx.exception))

    def test_legacy_unpinned_path_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = 1_800_000_000
            record = _setup(
                Path(tmp) / "run", created_at=created,
                oracle_secret=(7).to_bytes(32, "big"))
            self.assertNotIn("cohort_set_id", record)
            self.assertNotIn("oracle_mode", record)
            self.assertEqual(record["maturity"],
                             created + 604_800)
            announcement = json.loads(
                Path(record["announcement_file"]).read_text())
            self.assertEqual(announcement["vault_id"],
                             record["vault_id"])
            blob = Path(record["setup_file"]).read_bytes()
            self.assertEqual(blob[:4], b"SFD1")
            self.assertTrue((Path(tmp) / "run"
                             / "oracle-nonce-usd.key").exists())
            # And a legacy vault is not a cohort vault to reopen.
            with self.assertRaises(wp5.Wp5Error) as ctx:
                wp5.verify_cohort_setup(Path(tmp) / "run",
                                        currency="USD")
            self.assertIn("no cohort pin", str(ctx.exception))


class CohortWp5BinaryGateTest(unittest.TestCase):
    def test_required_binary_is_fresh(self):
        if os.environ.get("SFD_REQUIRE_WP5_BIN") != "1":
            self.skipTest("SFD_REQUIRE_WP5_BIN not set")
        self.assertTrue(_FRESH, _REASON)


if __name__ == "__main__":
    unittest.main()
