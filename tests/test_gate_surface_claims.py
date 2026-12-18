"""Gate-surface regressions (C7 hidden clients + C8 adversarial, 2026-12-17).

The hurried client proved the first documented command printed
"Guaranteed" for a capped forward, ignored --help and unknown
arguments, and carried no emulation banner or final verdict. The
adversarial pass proved the README presented the intended (then
unbuilt) out-of-band tail settlement as the L1 result; the tails were
built the same day (DECISIONS 37-38), so the README must now carry
both the historical cliff and the exact evidence boundary. These
tests lock the
corrections; they assert wording and exit codes, never economics
(the independent math suites own the numbers).
"""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_simulate(*args):
    return subprocess.run(
        [sys.executable, str(ROOT / "simulate.py"), *args],
        capture_output=True, text=True, timeout=120, cwd=ROOT)


class SimulateSurface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = run_simulate()
        cls.out = cls.proc.stdout

    def test_no_guaranteed_forward(self):
        self.assertEqual(self.proc.returncode, 0)
        self.assertNotIn("Guaranteed:", self.out)
        self.assertIn("NOT guaranteed", self.out)
        self.assertIn("capped", self.out.lower())

    def test_banner_and_final_verdict(self):
        head = "\n".join(self.out.splitlines()[:6]).lower()
        self.assertIn("laboratory", head)
        self.assertIn("no live liquidity", head)
        last = [ln for ln in self.out.splitlines() if ln.strip()][-1]
        self.assertTrue(last.startswith("OK:"), last)

    def test_amm_and_later_currencies_labelled(self):
        self.assertIn("no live AMM", self.out)
        self.assertIn("USD/EUR/BRL", self.out)
        self.assertIn("later-currency", self.out)

    def test_help_is_help_and_unknown_args_fail(self):
        help_proc = run_simulate("--help")
        self.assertEqual(help_proc.returncode, 0)
        self.assertIn("usage", help_proc.stdout.lower())
        self.assertLess(len(help_proc.stdout.splitlines()), 40)
        bad = run_simulate("xyz", "--amount", "100")
        self.assertNotEqual(bad.returncode, 0)

    def test_citations_and_iof_are_honest(self):
        # 2026-12-18 hidden clients: the rewrite renumbered the
        # whitepaper and the first script still cited swaps to the
        # threshold oracle and printed IOF as a US$ 545 saving.
        for stale in ("section 4.2", "section 4.4", "WHITEPAPER.md 4.5",
                      "Saving, AMM vs bank", "US$ 545"):
            self.assertNotIn(stale, self.out)
        self.assertIn("section 6.1", self.out)
        self.assertIn("section 6.2", self.out)
        self.assertIn("IOF (US$ 350.00) in the bank line is NOT a saving",
                      self.out)
        self.assertIn("before tax", self.out)

    def test_short_runs_everything_and_says_ok(self):
        proc = run_simulate("--short")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        self.assertLess(len(lines), 20)
        self.assertTrue(lines[-1].startswith("OK:"), lines[-1])
        self.assertIn("laboratory", lines[0].lower())
        self.assertIn("every assertion ran", proc.stdout)


class ReadmeTailReality(unittest.TestCase):
    def test_tail_cliff_history_and_built_tails(self):
        # Truth moved the same day (DECISIONS 37-38): the cliff the C8
        # pass reproduced stays on the page as history, and the built
        # tails are stated with their exact evidence boundary. Neither
        # half may be dropped: history alone understates the code,
        # tails alone would erase the critical finding.
        en = (ROOT / "README.md").read_text(encoding="utf-8")
        pt = (ROOT / "README.pt-BR.md").read_text(encoding="utf-8")
        for text in (en, pt):
            self.assertNotIn("land near each other", text)
            self.assertNotIn("Estarem perto hoje", text)
            self.assertIn("303", text)
            self.assertIn("0.11.1", text)
        # Historical cliff: -50.1% refund 49.9% of face, -60% US$ 4,000.
        self.assertIn("49.9%", en)
        self.assertIn("US$ 4,000 (40%)", en)
        self.assertIn("49,9%", pt)
        self.assertIn("US$ 4.000 (40%)", pt)
        # Built per-vault tail, and the cohort evidence boundary as
        # integrated 2026-12-17 (hard15): tails spent in regtest
        # 47/47, threshold 49/49 -- with the honest edge kept.
        self.assertIn("5,501", en)
        self.assertIn("cohort tails spent in regtest, 47/47", en)
        self.assertNotIn("no cohort tail CET spent in regtest yet", en)
        # Cycle 2 (DECISIONS 43): the carrier exists only inside a
        # closed insured epoch, and the uninsured case is a proof,
        # not a gap. Neither half may be dropped either.
        self.assertNotIn("fund still has no L1 carrier", en)
        self.assertIn("only inside a closed insured cohort epoch", en)
        self.assertIn("proved impossible", en)
        # Cycle 3 (DECISIONS 49): the mint leg was refused with
        # numbers and the exit-only route built; the cliff may
        # never be dropped, nor 301 called flat.
        self.assertNotIn("a routed 301 is not built", en)
        self.assertIn("exit-only", en)
        self.assertIn("28,614-sat", en)
        self.assertNotIn("transport specified, not built", en)
        # DECISIONS 53, 2026-12-18: first hosted push unrunnable, C7
        # reopened at 36/37, corrected push green, condition met. The
        # reopening may not be quietly dropped from the surface.
        self.assertIn("37/37 = 100%", en)
        self.assertIn("36/37", en)
        self.assertIn("condition met", en)
        self.assertIn("40.8%", en)
        self.assertIn("5.501", pt)
        self.assertIn("caudas de coorte\ngastas em regtest, 47/47", pt)
        self.assertNotIn("nenhum CET de cauda de coorte gasto", pt)
        self.assertNotIn("fundo ainda não tem portador no L1", pt)
        self.assertIn("coorte segurada fechada", pt)
        self.assertIn("provado impossível", pt)
        self.assertIn("37/37 = 100%", pt)
        self.assertIn("36/37", pt)
        self.assertIn("cumprida", pt)


if __name__ == "__main__":
    unittest.main()
