# B12 council evidence: SOL-03 global R rejected for Tier 1.
# Hand-computed literals against scripts/council_r_factor.py,
# which prices everything through the real lifecycle CET,
# insurance gap-obligation and disabled R candidate code.
# Scenario: 100 vaults x US$ 1,000, 2x, fund 5% of supply in
# BTC at US$ 100,000 (5,000,000 sats). Emulation, no real funds.

import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]
                       / "scripts"))

import cap_ladder  # noqa: E402
import council_r_factor as cr  # noqa: E402


class TestRFactorDecision(unittest.TestCase):
    def test_homogeneous_gap_has_no_r_base(self):
        # r = 0.40, by hand per US$ 100,000: collateral 80,000,
        # deductible 500, shortfall 19,500, fund worth 2,000
        # after the crash, uncovered 17,500. Every vault burned,
        # so remaining supply is 0 and the candidate refuses it.
        x = cr.homogeneous(4_000)
        self.assertEqual(cr.usd(x["collateral_sats"], x["p1_cents"]),
                         80_000)
        self.assertEqual(cr.usd(x["deductible_sats"], x["p1_cents"]),
                         500)
        self.assertEqual(cr.usd(x["covered_sats"], x["p1_cents"]),
                         2_000)
        self.assertEqual(cr.usd(x["uncovered_sats"], x["p1_cents"]),
                         17_500)
        self.assertEqual(x["supply_after_cents"], 0)
        with self.assertRaises(cap_ladder.CapLadderError):
            cap_ladder.corrected_redemption_factor(
                1, x["uncovered_sats"], 0, x["p1_cents"])

    def test_five_percent_fund_boundary(self):
        # The ruler's "about -51.5%": at r = 0.485 the fund is
        # already just over US$ 75 short on US$ 100,000 (75 by
        # hand, plus the ceil in owed sats); deeper is worse.
        x = cr.homogeneous(4_850)
        self.assertGreater(cr.usd(x["uncovered_sats"], x["p1_cents"]),
                           75)
        self.assertLess(cr.usd(x["uncovered_sats"], x["p1_cents"]),
                        76)
        y = cr.homogeneous(2_500)
        self.assertEqual(cr.usd(y["uncovered_sats"], y["p1_cents"]),
                         48_250)

    def test_mixed_cohorts_who_pays(self):
        # 25 gap at 40k: owed 25,000 = collateral 20,000 +
        # deductible 125 + fund 2,000 + uncovered 2,875.
        m = cr.mixed()
        p1 = m["p1_cents"]
        self.assertEqual(
            [cr.usd(m[k], p1) for k in
             ("owed_sats", "collateral_sats", "deductible_sats",
              "covered_sats", "uncovered_sats")],
            [25_000, 20_000, 125, 2_000, 2_875])
        # Safe vaults are at peg: CET user leg above face by
        # grid quantisation only, collateral US$ 1,143 (rounded
        # by integer sats) against US$ 1,000 face.
        self.assertGreater(cr.usd(m["safe_cet_user_sats"], p1), 1_000)
        self.assertLess(cr.usd(m["safe_cet_user_sats"], p1), 1_005)
        # R = 1 - 2,875/75,000 exactly; haircut US$ 38.33...
        # per safe vault against a ~US$ 1 redeem fee.
        self.assertEqual(m["r_new"], 1 - Fraction(2_875, 75_000))
        self.assertEqual(m["haircut_per_safe_usd"],
                         Fraction(2_875, 75))
        self.assertGreater(m["haircut_per_safe_usd"],
                           30 * m["redeem_fee_usd"])
        self.assertGreater(m["breakeven_network_sats"], 90_000)
        # Ex-ante fund for the same bill: 12.1875% pre-crash.
        self.assertEqual(m["fund_needed_pct_ref"],
                         Fraction(195, 16))

    def test_cascade_concentrates_on_the_slow(self):
        m = cr.mixed()
        c = cr.cascade(m)
        self.assertEqual(
            [r["haircut_per_holder_usd"] for r in c["rounds"]],
            [Fraction(2_875, 75), Fraction(2_875, 50),
             Fraction(2_875, 25)])
        self.assertEqual(c["remaining"], 0)
        self.assertLessEqual(c["max_exit_cost_usd"], 7)

    def test_r_never_restores_and_candidate_stays_disabled(self):
        # A later zero-deficit update keeps the haircut forever:
        # new par vaults would carry a sub-par claim, or be
        # exempt and R is not global. And nothing in the live
        # prototype calls the candidate (decision: disabled).
        m = cr.mixed()
        again = cap_ladder.corrected_redemption_factor(
            m["r_new"], 0, m["remaining_cents"], m["p1_cents"])
        self.assertEqual(again.r_new, m["r_new"])
        proto = Path(__file__).resolve().parent.parent
        callers = [p.name for p in proto.glob("*.py")
                   if p.name != "cap_ladder.py"
                   and "corrected_redemption_factor"
                   in p.read_text()]
        self.assertEqual(callers, [])


if __name__ == "__main__":
    unittest.main()
