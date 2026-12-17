# B5 regression: the SOL-03 fund-conditioned cap must bind inside
# check_mint (DECISIONS.md section 24). Before the wiring, a
# promotion earned on US$ 100,000 of supply with a 2.5% fund let
# supply jump straight to the US$ 1,000,000 tier cap -- 0.25%
# coverage -- because check_mint read the tier alone and
# dynamic_cap_usd_cents was called by nothing. The raw conditioned
# cap fund/2.5% cannot bind at genesis either (a zero fund would
# forbid the first mint that funds it, and DECISIONS 21 already
# prices sub-2.5% coverage with the 1.5x class), so the effective
# cap is min(tier, max(tier-0 cap, fund/2.5%)): the tier-0
# bootstrap cap is the floor, growth past it is fund-gated.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cap_ladder  # noqa: E402
from cap_ladder import CapLadder, CapLadderError  # noqa: E402

GENESIS = 1_700_000_000
PERIOD = cap_ladder.CLEAN_PERIOD_SECONDS
CAP0, CAP1, CAP2 = cap_ladder.CAP_TIERS_USD_CENTS


def promoted(tiers=1):
    lad = CapLadder(GENESIS)
    now = GENESIS
    for _ in range(tiers):
        now += PERIOD
        lad.advance("USD", now, fund_usd_cents=CAP0 // 40,
                    supply_usd_cents=CAP0)
    return lad


class TestDynamicCapInCheckMint(unittest.TestCase):
    def test_genesis_bootstrap_not_deadlocked(self):
        lad = CapLadder(GENESIS)
        # Zero fund, no fund figure at all: tier 0 still mints.
        self.assertTrue(lad.check_mint("USD", 0, CAP0))
        self.assertTrue(lad.check_mint("USD", 0, CAP0,
                                       fund_usd_cents=0))
        self.assertFalse(lad.check_mint("USD", 0, CAP0 + 1,
                                        fund_usd_cents=10**12))

    def test_promotion_does_not_unlock_unfunded_tier(self):
        # The defect: fund = 2.5% of CAP0, supply at CAP0, tier 1.
        # Old code allowed minting to CAP1 (0.25% coverage).
        lad = promoted()
        fund = CAP0 // 40
        self.assertFalse(lad.check_mint("USD", CAP0, 1,
                                        fund_usd_cents=fund))
        self.assertFalse(lad.check_mint("USD", 0, CAP1,
                                        fund_usd_cents=fund))
        self.assertEqual(lad.effective_cap_usd_cents("USD", fund),
                         CAP0)

    def test_fund_growth_unlocks_supply_exactly(self):
        lad = promoted()
        fund = 500_000_00 // 40  # 2.5% of US$ 500,000
        self.assertEqual(lad.effective_cap_usd_cents("USD", fund),
                         500_000_00)
        self.assertTrue(lad.check_mint("USD", CAP0,
                                       500_000_00 - CAP0,
                                       fund_usd_cents=fund))
        self.assertFalse(lad.check_mint("USD", CAP0,
                                        500_000_00 - CAP0 + 1,
                                        fund_usd_cents=fund))
        # A fund past the tier never lifts the tier itself.
        self.assertEqual(
            lad.effective_cap_usd_cents("USD", 10**12), CAP1)

    def test_missing_fund_above_tier0_fails_closed(self):
        lad = promoted()
        with self.assertRaises(CapLadderError):
            lad.check_mint("USD", 0, 1)
        for bad in (-1, True, 1.5, "0"):
            with self.assertRaises(CapLadderError):
                lad.check_mint("USD", 0, 1, fund_usd_cents=bad)

    def test_fund_crash_blocks_mint_but_forces_no_shrink(self):
        # Supply already past the shrunken effective cap: mint
        # refused, nothing here burns or settles anyone (the
        # supply-shrink rule is DECISIONS 25, not this check).
        lad = promoted()
        self.assertFalse(lad.check_mint("USD", 500_000_00, 1,
                                        fund_usd_cents=0))
        self.assertEqual(lad.effective_cap_usd_cents("USD", 0), CAP0)

    def test_draw_pause_still_answers_first(self):
        lad = promoted()
        lad.record_draw("USD", GENESIS + PERIOD + 1)
        self.assertFalse(lad.check_mint("USD", 0, 1))
        self.assertFalse(lad.check_mint("USD", 0, 1,
                                        fund_usd_cents=10**12))

    def test_top_tier_same_gate(self):
        lad = promoted(2)
        self.assertEqual(lad.tier("USD"), 2)
        self.assertEqual(
            lad.effective_cap_usd_cents("USD", CAP1 // 40), CAP1)
        self.assertFalse(lad.check_mint("USD", CAP1, 1,
                                        fund_usd_cents=CAP1 // 40))


if __name__ == "__main__":
    unittest.main()
