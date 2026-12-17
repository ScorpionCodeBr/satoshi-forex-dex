"""SOL-04 class-B pause + wide genesis (DECISIONS.md section 27).

Emulation: unbound pool, caller-supplied clock. No bound class-B
pool can open today (bound_amm prices EUR/USD only, a live-leg
class-A pair); that limit is named in section 27.
"""
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import amm  # noqa: E402
import class_b_weekend_study as study  # noqa: E402


def ts(s):
    return int(datetime.datetime.fromisoformat(s).replace(
        tzinfo=datetime.timezone.utc).timestamp())


FRI_FIX = ts("2026-12-18T15:00:00")   # 2026-12-18 is a Friday


def class_b(**kw):
    terms = dict(oracle_rate_num=1, oracle_rate_den=1,
                 cl_base_cents=1_000_000, cl_quote_cents=1_000_000,
                 cl_range_bps=200, ss_base_cents=1_000_000,
                 ss_quote_cents=1_000_000, ss_amplification=10,
                 genesis_lp_holder="lp-1", feed_class="B",
                 centre_fixing_at=FRI_FIX)
    terms.update(kw)
    return amm.HybridAmm("XXX", "USD", **terms)


class TestGenesisTerms(unittest.TestCase):
    def test_born_wide_or_refused(self):
        for kw in (dict(cl_range_bps=50), dict(ss_amplification=25),
                   dict(centre_fixing_at=None),
                   dict(weekend_surcharge_bps=25)):
            with self.assertRaises(amm.AmmError):
                class_b(**kw)

    def test_class_a_carries_no_fixing_terms(self):
        with self.assertRaises(amm.AmmError):
            class_b(feed_class="A")
        p = amm.HybridAmm("EUR", "USD", oracle_rate_num=1,
                          oracle_rate_den=1, cl_base_cents=10**6,
                          cl_quote_cents=10**6, ss_base_cents=10**6,
                          ss_quote_cents=10**6, feed_class="A")
        # Live leg: weekend quotes at the plain fee, no clock needed.
        self.assertEqual(p.quote(amm.BASE_TO_QUOTE, 1000).fee_bps, 5)

    def test_staleness_fee_exact(self):
        self.assertEqual([amm.class_b_fee_bps(h * 3600)
                          for h in (0, 6, 24, 30)], [5, 30, 55, 61])


class TestPause(unittest.TestCase):
    def test_weekend_and_monday_until_fresh_fixing(self):
        p = class_b()
        p.quote(amm.BASE_TO_QUOTE, 1000, now=ts("2026-12-18T21:29:59"))
        for when in ("2026-12-18T21:30:00", "2026-12-19T12:00:00",
                     "2026-12-20T22:29:59",
                     "2026-12-21T09:00:00"):  # Monday: fixing 66 h old
            with self.assertRaises(amm.AmmError, msg=when):
                p.quote(amm.BASE_TO_QUOTE, 1000, now=ts(when))
            with self.assertRaises(amm.AmmError, msg=when):
                p.deposit("lp-2", 1000, 1000, now=ts(when))
        with self.assertRaises(amm.AmmError):   # no clock, fail-closed
            p.quote(amm.BASE_TO_QUOTE, 1000)
        # An old or equal fixing never reopens the pool.
        for bad in (None, FRI_FIX, FRI_FIX - 1):
            with self.assertRaises(amm.AmmError):
                p.recentre(98, 100, fixing_at=bad)
        p.recentre(98, 100, fixing_at=ts("2026-12-21T15:00:00"))
        q = p.swap(amm.BASE_TO_QUOTE, 100_000,
                   now=ts("2026-12-21T16:00:00"))
        self.assertEqual(q.fee_bps, amm.class_b_fee_bps(3600))
        self.assertEqual(amm.HybridAmm.from_dict(p.to_dict()).to_dict(),
                         p.to_dict())

    def test_withdrawal_never_pauses_and_refusals_mutate_nothing(self):
        p = class_b()
        before = p.to_dict()
        with self.assertRaises(amm.AmmError):
            p.swap(amm.BASE_TO_QUOTE, 1000, now=ts("2026-12-19T12:00:00"))
        self.assertEqual(p.to_dict(), before)
        base, quote = p.withdraw("lp-1", 1000)  # Saturday exit works
        self.assertGreater(base + quote, 0)

    def test_who_pays_trader_fee_to_lp_and_fund(self):
        p = class_b()
        q = p.swap(amm.BASE_TO_QUOTE, 100_000, now=FRI_FIX + 6 * 3600)
        self.assertEqual(q.fee_bps, 30)
        self.assertEqual(q.net_out_cents + q.fee_cents,
                         q.gross_out_cents)
        self.assertEqual(p.fee_balances["USD"], q.fee_cents)
        split = amm.split_fee_amount(q.fee_cents)
        self.assertEqual(split["lp"] + split["insurance"]
                         + split["protocol"], q.fee_cents)
        self.assertEqual(split["protocol"], 0)  # no subsidy, no cut

    def test_holiday_pauses_by_age_alone(self):
        p = class_b(centre_fixing_at=ts("2026-12-23T15:00:00"))
        with self.assertRaises(amm.AmmError):  # Thu, 31 h, no weekend
            p.quote(amm.BASE_TO_QUOTE, 1000, now=ts("2026-12-24T22:00:00"))


class TestMeasurement(unittest.TestCase):
    """The numbers section 27 was decided on, recomputed."""

    def test_surcharge_and_widening_still_leak_pause_does_not(self):
        leak = {name: study.best_profit(make(), 0.05)[0]
                for name, make in study.REGIMES.items()}
        self.assertGreater(leak["status quo CL50/A25, 5bp"], 60_000)
        self.assertGreater(leak["+50bp surcharge"], 50_000)
        # Weekend widening cuts the leak by under a fifth, at the
        # price of live LP terms; it never closes the free option.
        self.assertGreater(leak["weekend-widened CL200/A25 +50"],
                           0.8 * leak["+50bp surcharge"])
        self.assertLess(leak["class-B shape CL200/A10, 55bp"],
                        leak["+50bp surcharge"])
        with self.assertRaises(amm.AmmError):  # paused: leak exactly 0
            class_b().quote(amm.BASE_TO_QUOTE, 1000, now=study.SATURDAY)


if __name__ == "__main__":
    unittest.main()
