import random
import sys
import unittest
from pathlib import Path

# Sibling import style (see test_pool_params.py): works from the
# repo root (the documented invocation, runbook section 6) and
# from prototype/ alike; "from prototype.omnibus_exit import"
# only worked from the root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omnibus_exit import LOT_SATS, OmnibusError, OmnibusLedger  # noqa: E402

PRICE = 9_000_000  # cents per BTC, fixture only


class OmnibusTest(unittest.TestCase):
    def test_partial_exit_needs_liquidity_lot_direct_does_not(self):
        led = OmnibusLedger(lots=2, broker_bond_sats=100_000_000)
        led.issue("retail", 100_000)              # $1,000
        cid = led.request_exit("retail", 100_000, PRICE, now=0)
        self.assertFalse(led.pending[cid]["lot_direct"])
        with self.assertRaises(OmnibusError):
            led.honour(cid, broker_liquidity_sats=0)
        sats = led.honour(cid, broker_liquidity_sats=LOT_SATS)
        self.assertEqual(100_000 * 100_000_000 // PRICE, sats)
        led.issue("whale", 10 * PRICE)
        cid = led.request_exit("whale", 10 * PRICE, PRICE, now=0)
        self.assertTrue(led.pending[cid]["lot_direct"])
        self.assertEqual(LOT_SATS, led.honour(cid, 0))

    def test_no_fractional_reserve_and_deadline_slash_gap(self):
        led = OmnibusLedger(lots=1, broker_bond_sats=100_000_000)  # 1 BTC bond
        led.issue("a", 20 * PRICE)
        with self.assertRaises(OmnibusError):
            led.request_exit("a", 11 * PRICE, PRICE, now=0)
        cid = led.request_exit("a", 10 * PRICE, PRICE, now=0)
        with self.assertRaises(OmnibusError):
            led.default_after_deadline(cid, now=7 * 86400)
        slashed, uncovered = led.default_after_deadline(cid, now=7 * 86400 + 1)
        # A bond below the lot does NOT make holders whole.
        self.assertEqual((100_000_000, LOT_SATS - 100_000_000),
                         (slashed, uncovered))

    def test_conservation_property(self):
        rng = random.Random(9)
        led = OmnibusLedger(lots=3, broker_bond_sats=0)
        for i in range(50):
            led.issue(f"h{i}", rng.randrange(1, 500_000))
            try:
                cid = led.request_exit(f"h{i}", led.claims_cents[f"h{i}"],
                                       PRICE, now=i)
            except OmnibusError:
                continue
            led.honour(cid, broker_liquidity_sats=10**12)
            self.assertLessEqual(led.paid_sats, led.collateral_sats)


if __name__ == "__main__":
    unittest.main()
