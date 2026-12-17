"""DECISIONS 39 regressions: the deductible is gap-only first
loss, the in-band grid deviation is a bilateral transfer, and the
adopted geometric v2 candidate table is pinned. Fast checks only;
the full every-US$1 wired sweep is scripts/council_grid_deductible.py.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "prototype"))
import council_grid_deductible as cg  # noqa: E402
import insurance  # noqa: E402
import lifecycle  # noqa: E402


class GridDeductible(unittest.TestCase):
    def test_published_constants_locked(self):
        self.assertEqual(insurance.GAP_DEDUCTIBLE_BPS, 50)
        self.assertEqual(cg.geo_table_hash("2x"),
            "859192070b6892987d5a3b1f30e71e7803b7c000c425624c719ed788494c45aa")
        self.assertEqual(cg.geo_table_hash("1.5x"),
            "1ba6c8bf0dc23eea46f9d2ef4b6b8887ad6a939a0dd17ff63fee2208ec901d30")

    def test_wired_worst_prices_reproduce(self):
        for cls, p1, want in (("2x", 4_522_100, -50.4),
                              ("1.5x", 3_024_900, 83.0)):
            cet = lifecycle.cet_for_price(
                cg.P0, cg.MINT, cg.TOTAL[cls], p1, leverage_class=cls)
            self.assertEqual(cet["user_sats"] + cet["hp_sats"],
                             cg.TOTAL[cls])
            self.assertAlmostEqual(
                float(cg.deviation_bp(cet["user_sats"], p1)), want,
                places=1)

    def test_gap_has_no_grid_choice_and_conserves(self):
        # Below the floor tail 301 pays the whole vault; the
        # deductible acts only on that obligation.
        for cls, drop in (("2x", 6_000), ("1.5x", 7_000)):
            tail = lifecycle.cet_payout(cg.P0, cg.MINT,
                cg.TOTAL[cls], lifecycle.TAIL_BELOW_FLOOR_STEP, cls)
            self.assertEqual((tail["user_sats"], tail["hp_sats"]),
                             (cg.TOTAL[cls], 0))
            _, owed, ded, fund, res = cg.gap_line(cls, drop, 50)
            self.assertEqual(cg.TOTAL[cls] + ded + fund + res, owed)

    def test_geometric_candidate(self):
        for cls, cap in (("2x", 24), ("1.5x", 31)):
            rows = cg.geo_rows(cls)
            self.assertEqual(len(rows), 301)
            self.assertEqual(rows[0]["price_cents"],
                lifecycle.cet_floor_price_cents(cg.P0, cls))
            self.assertEqual(rows[-1]["price_cents"], 2 * cg.P0)
            self.assertEqual(
                sum(r["price_cents"] == cg.P0 for r in rows), 1)
            self.assertLessEqual(float(cg.worst_exact(rows)), cap)
            for r in rows:
                self.assertTrue(0 <= r["user_sats"] <= cg.TOTAL[cls])


if __name__ == "__main__":
    unittest.main()
