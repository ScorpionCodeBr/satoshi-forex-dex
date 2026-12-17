"""Audit P7, slice 2: independent checks for simulate.py's AMM math.

Coverage map (2026-12-17 inventory of simulate.py, 2,852 lines):

Covered before this slice
  settle, amm_swap          _independent_checks() hand Fraction vectors
  settle, amm_swap,         tests/test_whitepaper_math.py
  vault_swap

Covered by this file (the AMM primitives and the composed pool,
lifted out of __main__ to module level in the same commit so they
can be imported at all; script output byte-identical):
  ss_get_d, ss_get_y, ss_swap        StableSwap (Egorov 2019)
  cl_liquidity, cl_swap, cl_max_fill concentrated liquidity
  cpmm_swap, slip, hybrid_net        baseline, bps, CL+SS router

Still uncovered (the rest of P7 -- do not call P7 fixed):
  expected_profit and recentre_run, still nested in __main__;
  the inline arithmetic of the ~30 __main__ sections (decision
  grid, reserve-split sweep, the ten currency designs BRL/JPY/
  GBP/CHF/AUD/CAD/NZD/SEK/NOK/MXN, Phase 1 vaults, re-centring
  cadence and keeper pay, insurance balance/claim/haircut/draw,
  LP attribution, PTAX leg), whose 277 in-script assertions mostly
  compare the script against numbers the script itself produced;
  show() (formatting only).

Method: no expected value is produced by the function under test,
and no oracle copies the implementation's algorithm.
  * CPMM and concentrated liquidity use hand-picked numbers whose
    answers are exact Fractions, derived in the comments.
  * StableSwap's implementation is Newton's method; the oracle
    here never iterates Newton. D is found by bisection on the
    published invariant, and y by the closed-form positive root of
    the quadratic that invariant becomes at n = 2.
  * hybrid_net is checked only in regimes with a hand answer:
    all-StableSwap, all-CL, zero, and overflow past the CL hard
    stop (where the CL leg is drained exactly).

Tolerances: simulate.py is illustrative float code whose Newton
loops stop at 1e-9 absolute. Exact Fraction answers are compared
at 1e-9 absolute (values are O(1e3), so this is far tighter than
any printed digit); StableSwap/hybrid answers at O(1e5) use 1e-6
absolute, still ~1e-11 relative -- a one-basis-point formula drift
would move them by tens of units and fail loudly.
"""
import math
import sys
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import simulate  # noqa: E402

FEE_KEEP = Fraction(9995, 10_000)  # 5 bp protocol fee, a literal


def stableswap_y(x, d, a):
    """Closed form, not Newton. The n=2 invariant (Egorov 2019)

        4A(x + y) + D = 4A*D + D^3 / (4xy)

    multiplied by y is quadratic in y:
        4A*y^2 + (4Ax + D - 4AD)*y - D^3/(4x) = 0.
    The constant term is negative, so exactly one root is positive.
    """
    qa = 4 * a
    qb = 4 * a * x + d - 4 * a * d
    qc = -d ** 3 / (4 * x)
    return (-qb + math.sqrt(qb * qb - 4 * qa * qc)) / (2 * qa)


def stableswap_d(x, y, a):
    """D by bisection on the invariant above (the implementation
    uses Newton's method). Residual is positive at D -> 0 and
    negative for large D, and monotone in between here."""
    def residual(d):
        return 4 * a * (x + y) + d - 4 * a * d - d ** 3 / (4 * x * y)
    lo, hi = 1.0, 4.0 * (x + y)
    assert residual(lo) > 0 > residual(hi)
    for _ in range(200):
        mid = (lo + hi) / 2
        if residual(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


class CpmmTest(unittest.TestCase):
    def test_hand_vector(self):
        # k = 400*900. Selling 100: y' = 360000/500 = 720,
        # out = 900 - 720 = 180. (Equivalently y*dx/(x+dx).)
        dy, x2, y2 = simulate.cpmm_swap(400.0, 900.0, 100.0)
        self.assertEqual((180.0, 500.0, 720.0), (dy, x2, y2))

    def test_odd_numbers_exact_fraction(self):
        # x=7, y=11, dx=3: y' = 77/10, out = 11 - 77/10 = 33/10.
        dy, x2, y2 = simulate.cpmm_swap(7.0, 11.0, 3.0)
        self.assertAlmostEqual(float(Fraction(33, 10)), dy, delta=1e-12)
        self.assertAlmostEqual(float(Fraction(77, 10)), y2, delta=1e-12)
        self.assertEqual(10.0, x2)

    def test_zero_and_invariant(self):
        self.assertEqual((0.0, 400.0, 900.0),
                         simulate.cpmm_swap(400.0, 900.0, 0.0))
        # Product is the invariant, whatever the size; the pool can
        # never pay out its whole reserve.
        for dx in (1.0, 123.456, 10_000.0, 1e9):
            dy, x2, y2 = simulate.cpmm_swap(400.0, 900.0, dx)
            self.assertAlmostEqual(360_000.0, x2 * y2, delta=1e-6)
            self.assertLess(dy, 900.0)
            self.assertGreater(y2, 0.0)


class ConcentratedLiquidityTest(unittest.TestCase):
    """Perfect squares make every answer exact. Range [1, 16],
    price 4 (square roots 1, 2, 4), liquidity L = 1000:
      x = L(1/sqrt(P) - 1/sqrt(Pb)) = 1000(1/2 - 1/4) = 250
      y = L(sqrt(P) - sqrt(Pa))     = 1000(2 - 1)     = 1000
      x_max = L(1/sqrt(Pa) - 1/sqrt(Pb)) = 1000(1 - 1/4) = 750
    """
    PA, P, PB, L, X, Y = 1.0, 4.0, 16.0, 1000.0, 250.0, 1000.0

    def test_liquidity_from_x_reserve(self):
        self.assertEqual(1000.0, simulate.cl_liquidity(
            self.X, self.P, self.PA, self.PB))
        # At the top of the range the x reserve is zero, so any x
        # there would need infinite L; just inside, L is finite and
        # larger than at mid-range for the same x.
        self.assertGreater(simulate.cl_liquidity(250.0, 15.0, 1.0, 16.0),
                           1000.0)

    def test_max_fill(self):
        self.assertEqual(500.0, simulate.cl_max_fill(
            self.X, self.L, self.PA, self.PB))
        self.assertEqual(0.0, simulate.cl_max_fill(
            750.0, self.L, self.PA, self.PB))

    def test_swap_hand_vector(self):
        # Sell 250: x' = 500, so 1/sqrt(P') = 500/1000 + 1/4 = 3/4,
        # sqrt(P') = 4/3, y' = 1000(4/3 - 1) = 1000/3,
        # out = 1000 - 1000/3 = 2000/3. Average price 8/3 < 4.
        dy, x2, y2 = simulate.cl_swap(self.X, self.Y, 250.0,
                                      self.L, self.PA, self.PB)
        self.assertAlmostEqual(float(Fraction(2000, 3)), dy, delta=1e-9)
        self.assertAlmostEqual(float(Fraction(1000, 3)), y2, delta=1e-9)
        self.assertEqual(500.0, x2)

    def test_boundaries(self):
        # Zero in, zero out.
        dy, x2, y2 = simulate.cl_swap(self.X, self.Y, 0.0,
                                      self.L, self.PA, self.PB)
        self.assertAlmostEqual(0.0, dy, delta=1e-9)
        self.assertEqual((self.X, self.Y), (x2, y2))
        # Exactly the capacity: the range drains to the last unit.
        dy, x2, y2 = simulate.cl_swap(self.X, self.Y, 500.0,
                                      self.L, self.PA, self.PB)
        self.assertEqual((1000.0, 750.0, 0.0), (dy, x2, y2))
        # One step past the hard stop: refused, not partially filled.
        self.assertIsNone(simulate.cl_swap(self.X, self.Y, 500.001,
                                           self.L, self.PA, self.PB))


class StableSwapTest(unittest.TestCase):
    def test_d_balanced_is_the_sum(self):
        # x = y = S/2 solves the invariant with D = S exactly:
        # 4A*S + S = 4A*S + S^3/(4*(S/2)^2) = 4A*S + S.
        for a in (1, 25, 100, 1000):
            self.assertAlmostEqual(1_000_000.0, simulate.ss_get_d(
                [500_000.0, 500_000.0], a), delta=1e-6)

    def test_d_unbalanced_against_bisection(self):
        for x, y, a in ((400_000.0, 600_000.0, 100),
                        (100_000.0, 900_000.0, 25),
                        (280_800.0, 259_200.0, 1000),
                        (1_000.0, 999_000.0, 50)):
            self.assertAlmostEqual(stableswap_d(x, y, a),
                                   simulate.ss_get_d([x, y], a),
                                   delta=1e-6, msg=(x, y, a))
            # Imbalance always costs invariant: D < x + y.
            self.assertLess(simulate.ss_get_d([x, y], a), x + y)

    def test_get_y_against_closed_form(self):
        # Balanced point first: x = D/2 must give y = D/2.
        self.assertAlmostEqual(500_000.0, simulate.ss_get_y(
            [500_000.0, 0.0], 1_000_000.0, 100, 0, 1), delta=1e-6)
        for x, d, a in ((280_800.0, 540_000.0, 100),
                        (600_000.0, 1_000_000.0, 25),
                        (900_000.0, 1_000_000.0, 1000),
                        (250_000.0, 500_000.0, 25)):
            self.assertAlmostEqual(stableswap_y(x, d, a),
                                   simulate.ss_get_y([x, 0.0], d, a, 0, 1),
                                   delta=1e-6, msg=(x, d, a))

    def test_swap_price_scaled_hand_setup(self):
        # 250,000 EUR scaled at 1.08 is 270,000; against 270,000 USD
        # the pool is balanced, so D = 540,000 by hand. Selling
        # 10,000 EUR moves the scaled x to 260,000*1.08 = 280,800,
        # and the closed form gives the USD left.
        dy, x2, y2 = simulate.ss_swap(250_000.0, 270_000.0, 10_000.0, 100)
        expected_y = stableswap_y(280_800.0, 540_000.0, 100)
        self.assertAlmostEqual(expected_y, y2, delta=1e-6)
        self.assertAlmostEqual(270_000.0 - expected_y, dy, delta=1e-6)
        self.assertEqual(260_000.0, x2)
        # Price impact is real but small at A=100: worse than the
        # 10,800 oracle value, better than constant product, and a
        # larger A must pay more for the same trade.
        self.assertLess(dy, 10_800.0)
        self.assertGreater(dy, simulate.cpmm_swap(
            250_000.0, 270_000.0, 10_000.0)[0])
        self.assertGreater(simulate.ss_swap(
            250_000.0, 270_000.0, 10_000.0, 1000)[0], dy)

    def test_swap_zero_and_post_trade_invariant(self):
        dy, _, y2 = simulate.ss_swap(250_000.0, 270_000.0, 0.0, 100)
        self.assertAlmostEqual(0.0, dy, delta=1e-6)
        self.assertAlmostEqual(270_000.0, y2, delta=1e-6)
        # After a large trade the balances still sit on the same
        # invariant curve: bisection D of the new balances is the
        # hand D of the old ones. No value created or destroyed.
        _, x2, y2 = simulate.ss_swap(250_000.0, 270_000.0, 200_000.0, 25)
        self.assertAlmostEqual(540_000.0,
                               stableswap_d(x2 * 1.08, y2, 25), delta=1e-4)


class SlippageTest(unittest.TestCase):
    def test_bps_hand_vectors(self):
        # Executed 1.07 vs centre 1.08: (0.01/1.08)*10000 = 10000/108 bp.
        self.assertAlmostEqual(float(Fraction(10_000, 108)),
                               simulate.slip(107.0, 100.0), delta=1e-9)
        # At the centre, zero; above it (a gift), negative.
        self.assertAlmostEqual(0.0, simulate.slip(108.0, 100.0), delta=1e-9)
        self.assertAlmostEqual(float(-Fraction(10_000, 108)),
                               simulate.slip(109.0, 100.0), delta=1e-9)
        # Half the centre price is 5,000 bp by definition.
        self.assertAlmostEqual(5_000.0, simulate.slip(54.0, 100.0),
                               delta=1e-9)


class HybridNetTest(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(0.0, simulate.hybrid_net(0.0, 25, 50))

    def test_all_stableswap(self):
        # cl_share=0, TVL 540,000: the StableSwap leg holds 270,000
        # USD and 270,000/1.08 = 250,000 EUR -- the hand setup above,
        # D = 540,000. Net is the closed-form output less 5 bp.
        gross = 270_000.0 - stableswap_y(280_800.0, 540_000.0, 100)
        self.assertAlmostEqual(gross * float(FEE_KEEP),
                               simulate.hybrid_net(10_000.0, 100, 50,
                                                   tvl=540_000.0,
                                                   cl_share=0.0),
                               delta=1e-6)

    def test_all_cl_inside_range(self):
        # cl_share=1, TVL $1M, +-50 bp, small trade: pure CL.
        # Reserve equations (range [P/1.005, P*1.005], P = 1.08):
        # x = 500,000/1.08, L from x, then y' from the new price.
        p, r = 1.08, 50 / 10_000
        pa, pb = p / (1 + r), p * (1 + r)
        x = 500_000.0 / p
        liq = x / (1 / math.sqrt(p) - 1 / math.sqrt(pb))
        sqrt_p2 = 1 / ((x + 1_000.0) / liq + 1 / math.sqrt(pb))
        gross = 500_000.0 - liq * (sqrt_p2 - math.sqrt(pa))
        self.assertAlmostEqual(gross * float(FEE_KEEP),
                               simulate.hybrid_net(1_000.0, 25, 50,
                                                   cl_share=1.0),
                               delta=1e-6)
        # A cannot matter when there is no StableSwap leg in play.
        self.assertEqual(simulate.hybrid_net(1_000.0, 25, 50, cl_share=1.0),
                         simulate.hybrid_net(1_000.0, 1000, 50, cl_share=1.0))

    def test_overflow_drains_cl_then_stableswap(self):
        # Default pool: $1M, 50/50, +-50 bp, A=25. Each leg holds
        # 250,000 USD. CL capacity from the reserve equations is
        # ~232,059 EUR, so 300,000 EUR drains the CL leg exactly
        # (250,000 out, hard stop) and sends the remainder to the
        # balanced StableSwap leg (scaled 250,000/250,000, D =
        # 500,000 by hand), all less the single 5 bp fee.
        p, r = 1.08, 50 / 10_000
        pa, pb = p / (1 + r), p * (1 + r)
        x_cl = 250_000.0 / p
        liq = x_cl / (1 / math.sqrt(p) - 1 / math.sqrt(pb))
        capacity = liq * (1 / math.sqrt(pa) - 1 / math.sqrt(pb)) - x_cl
        self.assertTrue(230_000 < capacity < 300_000)
        remainder = 300_000.0 - capacity
        ss_out = 250_000.0 - stableswap_y(250_000.0 + remainder * p,
                                          500_000.0, 25)
        self.assertAlmostEqual((250_000.0 + ss_out) * float(FEE_KEEP),
                               simulate.hybrid_net(300_000.0, 25, 50),
                               delta=1e-6)

    def test_fee_is_five_bp_not_ten(self):
        # Guard the literal: a tiny trade at the centre loses ~5 bp
        # to the fee plus a whisper of impact -- never ~10 bp, which
        # is what a double-charged or mint/redeem fee would show.
        net = simulate.hybrid_net(100.0, 25, 50)
        cost_bps = (1 - net / (100.0 * 1.08)) * 10_000
        self.assertTrue(5.0 < cost_bps < 5.5, cost_bps)


if __name__ == "__main__":
    unittest.main()
