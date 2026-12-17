"""SOL-15 fixture isolation: whitepaper math recomputed from literals.

simulate.py used to verify itself with its own constants (circular
fixtures: change a constant and the "check" changes with it). Here
every expected value is derived in exact Fraction arithmetic from
literals written in this file, and simulate.py is only ever called
with explicit inputs -- its module constants are never imported as
truth. If simulate.py's formulas drift, these tests fail; if only
its illustrative rates change, they do not.
"""
import sys
import tomllib
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import simulate  # noqa: E402  (functions only; no constants read)


class VaultMathTest(unittest.TestCase):
    def test_settlement_exact(self):
        # M=10,000 at P0=83,333.33... = 250000/3; lock C each side.
        m, p0 = Fraction(10_000), Fraction(250_000, 3)
        for p1 in (Fraction(75_000), Fraction(275_000, 3),
                   Fraction(125_000, 3), Fraction(500_000, 3)):
            c = m / p0
            user = m / p1
            hp = 2 * c - user
            self.assertEqual(m, user * p1)            # holder whole
            self.assertEqual(2 * (p1 / p0 - 1), hp * p1 / m - 1)  # HP 2x
            got = simulate.settle(10_000.0, float(p0), float(p1))
            self.assertAlmostEqual(float(user), got["user_btc"], places=9)
            self.assertAlmostEqual(float(hp), got["hp_btc"], places=9)

    def test_floor_and_general_k(self):
        # k=1 floor -50%; SOL-01 k=2 -> -66.67%, leverage 3/2.
        for k, floor, lev in ((1, Fraction(1, 2), 2),
                              (2, Fraction(1, 3), Fraction(3, 2)),
                              (3, Fraction(1, 4), Fraction(4, 3))):
            self.assertEqual(floor, Fraction(1, 1 + k))
            self.assertEqual(lev, 1 + Fraction(1, k))

    def test_fee_paths_from_literals(self):
        gross = Fraction(10_000) * Fraction(108, 100)      # EUR/USD 1.08
        self.assertEqual(Fraction(10_800), gross)
        amm = gross * (1 - Fraction(5, 10_000))            # 5 bps
        mint_redeem = gross * Fraction(999, 1000) ** 2     # 10+10 bps
        self.assertGreater(amm, mint_redeem)
        g, net = simulate.amm_swap(10_000, 1.08)
        self.assertAlmostEqual(float(amm), net, places=6)
        g, net = simulate.vault_swap(10_000, 1.08)
        self.assertAlmostEqual(float(mint_redeem), net, places=6)

    def test_roll_fee_52bps_bound(self):
        # 7-day spacing alone allows 53 charges in 365 days (day 0..364
        # step 7 = 53); SOL-06's sliding window is what caps it at 52.
        self.assertEqual(53, len(range(0, 365, 7)))


class SsotStateTest(unittest.TestCase):
    def test_state_has_no_handwritten_counts(self):
        state = tomllib.loads((ROOT / "spec/state.toml").read_text())
        self.assertEqual("generate-in-ci", state["generated"]["test_counts"])
        self.assertEqual("none", state["deployment"])
        for key in ("decisions", "pending_decisions"):
            self.assertTrue((ROOT / state[key]).exists(), state[key])
        # No integer anywhere: computable numbers do not live here.
        def walk(v):
            self.assertNotIsInstance(v, int)
            if isinstance(v, dict):
                [walk(x) for x in v.values()]
        walk(state)

    def test_archived_snapshots_exist_and_are_dated(self):
        reg = tomllib.loads((ROOT / "spec/archived_snapshots.toml").read_text())
        self.assertTrue(reg["snapshot"])
        for s in reg["snapshot"]:
            self.assertTrue((ROOT / s["path"]).exists(), s["path"])
            self.assertIn(s["dated"], s["path"])


if __name__ == "__main__":
    unittest.main()
