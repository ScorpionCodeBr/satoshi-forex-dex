# Offline regression tests for the SFD lifecycle CLI
# (prototype/cli.py), the defects reproduced by
# scripts/verify_cli_properties.py (1,304 checks as first
# written, 149 failures against the earlier parser, 0 after
# the fix; 1,330 checks, 0 failures since 2026-12-18, when the
# first hosted dispatch caught the grid predating DECISIONS 53
# -- a missing ledger is a named code-1 refusal, never an
# empty success):
# non-canonical numbers and keys quietly accepted by int()
# and bytes.fromhex(), guessed option abbreviations,
# last-wins repeated single-value options, a traceback for a
# missing attestation file, an empty string passing as an
# absent option, unbounded control-character error echo,
# and `status` exiting 0 over an unsound ledger. The full
# grid lives in the verifier; these pin each defect class.
# Chain entry points are stubbed: no network is touched.

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chainview  # noqa: E402
import cli  # noqa: E402
import lifecycle  # noqa: E402

USER = ("0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959"
        "f2815b16f81798")
HP = ("02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09"
      "b95c709ee5")


class CliProperties(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ledger = self.dir / "sfd.jsonl"
        self.calls = []
        self._saved = (chainview.funding_status,
                       chainview.utxo_status, chainview.tx_status)
        chainview.tx_status = lambda *a, **k: (
            self.calls.append((a, k)) or {"ready": True})

    def tearDown(self):
        (chainview.funding_status, chainview.utxo_status,
         chainview.tx_status) = self._saved

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                code = cli.main(["--ledger", str(self.ledger)]
                                + list(argv))
        except SystemExit as exc:
            code = exc.code
        return code, out.getvalue(), err.getvalue()

    def mint(self, p0="10000000", extra=()):
        return ["mint", "--currency", "USD", "--p0-cents", p0,
                "--user-pubkey", USER, "--hp-pubkey", HP,
                "--created-at", "1700000000",
                "--operator-p0"] + list(extra)

    def test_valid_mint_and_sound_status(self):
        code, out, _ = self.run_cli(self.mint())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["mode"], "dry-run")
        self.assertEqual(self.run_cli(["status"])[0], 0)

    def test_missing_ledger_status_refused(self):
        # Hidden clients, 2026-12-18: a typo'd path exited 0 with
        # an empty book. Reading commands refuse; mint still creates.
        for cmd in (["status"], ["cross-check"]):
            code, _, err = self.run_cli(cmd)
            self.assertNotEqual(code, 0, cmd)
            self.assertIn("does not exist", err)
        self.assertEqual(self.run_cli(self.mint())[0], 0)
        self.assertEqual(self.run_cli(["status"])[0], 0)

    def test_non_canonical_numbers_refused(self):
        for value in ("10_000_000", "+100", " 100", "0100", "1.0",
                      "1e7", "0x10", "١٠٠", "9" * 5000):
            code, _, err = self.run_cli(self.mint(p0=value))
            self.assertEqual(code, 2, value[:20])
            self.assertLess(len(err), 1200)
            self.assertFalse(self.ledger.exists())

    def test_repeated_option_is_never_last_wins(self):
        code, _, _ = self.run_cli(
            self.mint(extra=["--p0-cents", "20000000"]))
        self.assertEqual(code, 2)
        self.assertFalse(self.ledger.exists())

    def test_abbreviations_not_guessed(self):
        self.assertEqual(
            self.run_cli(["mint", "--curr", "USD"])[0], 2)

    def test_spaced_hex_key_refused(self):
        argv = self.mint()
        argv[argv.index(USER)] = " ".join(
            USER[i:i + 2] for i in range(0, len(USER), 2))
        self.assertIn(self.run_cli(argv)[0], (1, 2))
        self.assertFalse(self.ledger.exists())

    def test_missing_attestation_is_a_refusal_not_a_crash(self):
        argv = ["mint", "--currency", "USD",
                "--p0-cents", "10000000", "--user-pubkey", USER,
                "--hp-pubkey", HP, "--attestation",
                str(self.dir / "nope.json"),
                "--oracle-pubkey", USER[2:]]
        code, _, err = self.run_cli(argv)
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)

    def test_empty_string_is_not_an_absent_option(self):
        code, _, _ = self.run_cli(
            self.mint(extra=["--attestation", ""]))
        self.assertIn(code, (1, 2))
        self.assertFalse(self.ledger.exists())

    def test_status_exits_5_on_rechained_tamper(self):
        self.assertEqual(self.run_cli(self.mint())[0], 0)
        entry = json.loads(self.ledger.read_text())
        entry["p0_cents"] = 1
        entry.pop("entry_hash")
        entry["entry_hash"] = hashlib.sha256(
            lifecycle._canonical(entry)).hexdigest()
        self.ledger.write_text(
            json.dumps(entry, sort_keys=True) + "\n")
        code, out, _ = self.run_cli(["status"])
        self.assertEqual(code, 5)
        self.assertTrue(
            json.loads(out)["mint_record_mismatch_vaults"])

    def test_hostile_input_echo_is_bounded_and_clean(self):
        code, _, err = self.run_cli(
            ["chain-tx", "a" * 64, "--expect-output",
             "\x1b[31m" + "x" * 100_000])
        self.assertEqual(code, 2)
        self.assertLess(len(err), 1200)
        self.assertNotIn("\x1b", err)
        self.assertEqual(self.calls, [])  # never reached a stub

    def test_repeatable_expect_options_still_repeat(self):
        code, _, _ = self.run_cli(
            ["chain-tx", "a" * 64,
             "--expect-output", "0:aa:1",
             "--expect-output", "1:bb:2",
             "--expect-sequence", "0xffffffff"])
        self.assertEqual(code, 0)
        self.assertEqual(
            self.calls[-1][1]["expected_sequences"], [0xFFFFFFFF])

    def test_broadcast_refused_before_anything(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = cli.main(["--broadcast", "--ledger",
                             str(self.ledger), "status"])
        self.assertEqual(code, 2)
        self.assertFalse(self.ledger.exists())


if __name__ == "__main__":
    unittest.main()
