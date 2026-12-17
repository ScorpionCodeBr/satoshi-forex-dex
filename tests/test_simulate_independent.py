"""Audit P7, slices 2-3: independent checks for simulate.py's AMM math.

Coverage map (2026-12-17 inventory of simulate.py, 2,852 lines at
slice 2):

Covered before these slices
  settle, amm_swap          _independent_checks() hand Fraction vectors
  settle, amm_swap,         tests/test_whitepaper_math.py
  vault_swap

Covered by this file (each lifted out of __main__ to module level
in the slice that tests it, so it can be imported at all; script
output byte-identical each time):
  ss_get_d, ss_get_y, ss_swap        StableSwap (Egorov 2019)
  cl_liquidity, cl_swap, cl_max_fill concentrated liquidity
  cpmm_swap, slip, hybrid_net        baseline, bps, CL+SS router
  expected_profit                    stale-centre attacker profit
                                     (slice 3; the reserve-split
                                     sweep's private copy of it was
                                     deleted in favor of this one)
  recentre_run                       re-centring cadence (slice 3)

Still uncovered (the rest of P7 -- do not call P7 fixed):
  the inline arithmetic of the ~30 __main__ sections (decision
  grid, reserve-split sweep, the ten currency designs BRL/JPY/
  GBP/CHF/AUD/CAD/NZD/SEK/NOK/MXN, Phase 1 vaults, the cadence
  table built on recentre_run and keeper pay, insurance
  balance/claim/haircut/draw, LP attribution, PTAX leg), whose
  277 in-script assertions mostly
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
  * expected_profit's implementation is a 200-point quantile
    quadrature over absolute normal quantiles; the oracle is the
    closed-form folded-normal call value, including the exact
    size-switching payoff. No quantile is ever computed here.
  * recentre_run is a seeded path simulation; it is checked in
    regimes with hand-counted answers (zero vol, age floors,
    minimum interval, hard override) and in the one regime where
    the sampled deviations are independent normals with a closed
    form (re-centre every two steps). The seeded path itself is
    never replayed.

Tolerances: simulate.py is illustrative float code whose Newton
loops stop at 1e-9 absolute. Exact Fraction answers are compared
at 1e-9 absolute (values are O(1e3), so this is far tighter than
any printed digit); StableSwap/hybrid answers at O(1e5) use 1e-6
absolute, still ~1e-11 relative -- a one-basis-point formula drift
would move them by tens of units and fail loudly. Slice 3 states
its own tolerances where they are used: the quadrature's known
tail bias for expected_profit, and sampling error (the seed is
fixed, so these are margins, not flakes) for recentre_run.
"""
import math
import sys
import unittest
from fractions import Fraction
from pathlib import Path
from statistics import NormalDist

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


_NORMAL = NormalDist()


def folded_call(a):
    """E[(|Z| - a)+] for Z standard normal, a >= 0, in closed form.

    By symmetry it is 2 * E[(Z - a)+], and the normal call value
    E[(Z - a)+] = pdf(a) - a * (1 - cdf(a)) is textbook. This is
    the oracle for expected_profit, whose implementation instead
    averages a 200-point quantile grid.
    """
    return 2 * (_NORMAL.pdf(a) - a * (1 - _NORMAL.cdf(a)))


class ExpectedProfitTest(unittest.TestCase):
    """Centre 1.08. At sigma 100 bp a size dx with net out N earns,
    at absolute error z, N - 1.08*dx*(1 - 0.01z): a call on |Z|
    struck where the haircut 1.08*dx - N is covered. EUR 1,000 at
    the centre is $1,080 and each unit of z is worth $10.80, so
    nets of 1080 / 1074.6 / 1069.2 strike at z = 0 / 0.5 / 1.

    The midpoint-quantile grid (largest |z| = 2.807) truncates the
    tail of a convex payoff, so it sits slightly UNDER the closed
    form: 0.12% at strike 0, 0.59% at strike 1, 6% at strike 2.
    The 1% band below is that known bias, not slack -- a sign flip
    returns 0, dropping the absolute value halves the answer,
    dropping the zero floor cuts the strike-0.5 case by a quarter,
    and a bps divisor error moves it about tenfold. (All four
    mutations were run against this file and failed, as did
    linear deviation, a 252-day year, sampling before judging,
    a strict trigger and a hard override that waits.)
    """

    def assertQuadrature(self, got, exact):
        self.assertLess(got, exact)
        self.assertGreater(got, 0.99 * exact)

    def test_zero_sigma_picks_the_best_size_exactly(self):
        # True rate is the centre at every grid point. Profits by
        # hand: 1000 -> 1090-1080 = 10, 2000 -> 2150-2160 = -10,
        # 500 -> 545-540 = 5. The attacker takes the 10.
        self.assertEqual(10.0, simulate.expected_profit(
            {1000.0: 1090.0, 2000.0: 2150.0, 500.0: 545.0}, 0.0))
        # Nothing profitable, and no sizes at all: exactly zero,
        # never a negative "profit" the attacker would not take.
        self.assertEqual(0.0, simulate.expected_profit(
            {1000.0: 1000.0, 2000.0: 2000.0}, 0.0))
        self.assertEqual(0.0, simulate.expected_profit({}, 50.0))
        # A pool paying nothing stays unprofitable at any sigma
        # whose grid keeps the true rate positive.
        self.assertEqual(0.0, simulate.expected_profit(
            {1000.0: 0.0}, 100.0))

    def test_single_size_is_the_folded_normal_call(self):
        for net, strike in ((1080.0, 0.0), (1074.6, 0.5),
                            (1069.2, 1.0)):
            self.assertQuadrature(
                simulate.expected_profit({1000.0: net}, 100.0),
                10.8 * folded_call(strike))

    def test_direction_folding_is_the_stated_bound(self):
        # The grid is absolute quantiles (see simulate.py): both
        # directions of centre error pay the attacker, so the
        # value is the folded call, about twice the signed
        # sell-only call 10.8 * folded_call(0.5) / 2. Pinning this
        # keeps the symmetry assumption from drifting silently.
        got = simulate.expected_profit({1000.0: 1074.6}, 100.0)
        sell_only = 10.8 * folded_call(0.5) / 2
        self.assertTrue(1.9 * sell_only < got < 2.0 * sell_only, got)

    def test_optimal_size_switches_at_the_hand_crossing(self):
        # Small: -5.4 + 10.8z (breaks even at z = 0.5). Large,
        # EUR 4,000 net 4,276.8: -43.2 + 43.2z (breaks even at 1).
        # They cross where 32.4z = 37.8, z = 7/6, past both strikes,
        # so the exact payoff is the small call plus 32.4 times a
        # call struck at 7/6 -- the value of being able to size up.
        self.assertQuadrature(
            simulate.expected_profit(
                {1000.0: 1074.6, 4000.0: 4276.8}, 100.0),
            10.8 * folded_call(0.5) + 32.4 * folded_call(7 / 6))
        # Sizing up must beat either size alone.
        both = simulate.expected_profit(
            {1000.0: 1074.6, 4000.0: 4276.8}, 100.0)
        self.assertGreater(both, simulate.expected_profit(
            {1000.0: 1074.6}, 100.0))
        self.assertGreater(both, simulate.expected_profit(
            {4000.0: 4276.8}, 100.0))

    def test_deep_out_of_the_money_tail_bias_is_bounded(self):
        # Strike 2 (net 1058.4): most of the value is past the
        # grid's largest quantile, and the quadrature understates
        # it by about 6%. Recorded as a limit of the 200-point
        # grid, bounded here so it cannot grow unnoticed. The
        # sigmas the script prints strike near the 5 bp fee, far
        # from this regime.
        got = simulate.expected_profit({1000.0: 1058.4}, 100.0)
        exact = 10.8 * folded_call(2.0)
        self.assertTrue(0.90 * exact < got < 0.97 * exact,
                        (got, exact))

    def test_scaling_monotonicity_and_convexity(self):
        # 5 bp haircut small, 50 bp large. Tripling every size and
        # net triples the profit: no hidden fixed cost or cap.
        nets = {1000.0: 1079.46, 10000.0: 10746.0}
        tripled = {3 * dx: 3 * net for dx, net in nets.items()}
        self.assertAlmostEqual(
            3 * simulate.expected_profit(nets, 25.0),
            simulate.expected_profit(tripled, 25.0), delta=1e-9)
        # More centre error can only pay the attacker more, and a
        # max of lines in sigma is convex: the second 50 bp of
        # sigma is worth more than the first.
        values = [simulate.expected_profit(nets, s)
                  for s in (0.0, 5.0, 10.0, 25.0, 50.0, 100.0)]
        self.assertEqual(values, sorted(values))
        self.assertLess(values[0], values[-1])
        self.assertGreater(values[0] + values[-1], 2 * values[-2])
        # A wider haircut at every size can only pay less.
        worse = {dx: net - 0.001 * dx for dx, net in nets.items()}
        self.assertLess(simulate.expected_profit(worse, 25.0),
                        simulate.expected_profit(nets, 25.0))


class RecentreRunTest(unittest.TestCase):
    """8,640 steps of 5 minutes (30 days), deviation sampled after
    the policy judges, so a re-centring step samples 0."""

    def test_zero_vol_age_floors_exact(self):
        # Price never moves, so only the maximum age fires:
        # 24 h is 288 steps (30 re-centres), 4 h is 48 (180),
        # 5 minutes is every step, and an age past the horizon
        # never fires at all.
        self.assertEqual((1.0, 0.0, 0.0),
                         simulate.recentre_run(0.0, 25.0, 24))
        self.assertEqual((6.0, 0.0, 0.0),
                         simulate.recentre_run(0.0, 25.0, 4))
        self.assertEqual((288.0, 0.0, 0.0),
                         simulate.recentre_run(0.0, 25.0, 5 / 60))
        self.assertEqual((0.0, 0.0, 0.0),
                         simulate.recentre_run(0.0, 25.0, 10_000))

    def test_zero_trigger_and_minimum_interval_exact(self):
        # Deviation 0 meets a 0 bp trigger (>=, not >): every step.
        self.assertEqual((288.0, 0.0, 0.0),
                         simulate.recentre_run(0.0, 0.0, 10_000))
        # With a 30-minute minimum interval (6 steps), starting
        # open: steps 1, 7, ..., 8635 -- 1,440 re-centres, 48/day.
        # An off-by-one in the interval or a closed start moves it.
        self.assertEqual((48.0, 0.0, 0.0), simulate.recentre_run(
            0.0, 0.0, 10_000, min_interval_minutes=30))

    def test_minimum_interval_blocks_age_hard_bypasses_it(self):
        # Age due every 12 steps but the interval is 288: first at
        # step 12, then every 288 -- 30 re-centres, not 720. The
        # minimum interval governs the age rule too.
        self.assertEqual((1.0, 0.0, 0.0), simulate.recentre_run(
            0.0, 25.0, 1, min_interval_minutes=1440))
        # The hard override does not wait: a 0 bp hard threshold
        # fires every step despite an effectively infinite
        # interval, and hard_bps=0 is not read as "no override".
        self.assertEqual((288.0, 0.0, 0.0), simulate.recentre_run(
            0.0, 25.0, 10_000, hard_bps=0.0,
            min_interval_minutes=10 ** 6))

    def test_sampled_deviation_is_bounded_by_the_policy(self):
        # Sampled after judging, with no minimum interval: a 25 bp
        # trigger means no sample ever reaches 25, so the mean is
        # under it and time over 25 is exactly zero, at 15% vol.
        per_day, mean_dev, pct_over = simulate.recentre_run(
            0.15, 25.0, 10_000)
        self.assertGreater(per_day, 0.0)
        self.assertTrue(0.0 < mean_dev < 25.0, mean_dev)
        self.assertEqual(0.0, pct_over)
        # Soft rule disabled in practice (1,000 bp trigger, huge
        # interval), hard override at 37.5: samples may sit past
        # 25 -- and do -- but never reach 37.5.
        per_day, mean_dev, pct_over = simulate.recentre_run(
            0.15, 1000.0, 10_000, hard_bps=37.5,
            min_interval_minutes=100_000)
        self.assertGreater(per_day, 0.0)
        self.assertTrue(0.0 < mean_dev < 37.5, mean_dev)
        self.assertGreater(pct_over, 0.0)
        # A 4 h maximum age is a floor whatever the path does:
        # gaps are at most 48 steps, so at least 180 re-centres.
        self.assertGreaterEqual(
            simulate.recentre_run(0.15, 50.0, 4)[0], 6.0)

    def two_step(self, vol):
        """Re-centre every two steps by age alone (trigger out of
        reach): half the samples are 0, the other half are
        |exp(g) - 1| for independent one-step shocks g. That is
        the one regime with a closed form, so the seeded path
        never has to be replayed. 4,320 live samples; the bands
        below are several sampling errors wide and the seed is
        fixed, so they are margins, not flakes."""
        return simulate.recentre_run(vol, 1e12, 10 / 60)

    @staticmethod
    def step_sd(vol):
        # 5 minutes as a fraction of a 365-day year, square-root
        # time: the specification the run is checked against.
        return vol * math.sqrt(5 / (365 * 24 * 60))

    @staticmethod
    def mean_dev_theory(s):
        # Half the samples are 0; E|exp(g) - 1| for g ~ N(0, s^2)
        # is exp(s^2/2) * (2*cdf(s) - 1), in bps.
        return 0.5 * 10_000 * math.exp(s * s / 2) \
            * (2 * _NORMAL.cdf(s) - 1)

    def test_two_step_regime_matches_normal_theory(self):
        # Realistic vol first: this pins the step scaling itself.
        # Trading-day years, hourly steps or a missing square root
        # would move the mean by far more than 5%.
        per_day, mean_dev, _ = self.two_step(0.08)
        self.assertEqual(144.0, per_day)  # every 10 minutes
        theory = self.mean_dev_theory(self.step_sd(0.08))
        self.assertAlmostEqual(theory, mean_dev,
                               delta=0.05 * theory)
        # Common random numbers: the same shocks at double vol
        # give almost exactly double the deviation (exp is still
        # linear at this size), and a rerun is identical.
        self.assertAlmostEqual(
            2.0, self.two_step(0.16)[1] / mean_dev, delta=0.01)
        self.assertEqual(self.two_step(0.08), self.two_step(0.08))

    def test_two_step_time_over_25_and_exp_asymmetry(self):
        # Vol chosen so one step is 100 bp of log sd: a live sample
        # is over 25 bp when g > ln(1.0025) or g < ln(0.9975), and
        # half the samples are 0. Closed form 40.13%; the band is
        # about six sampling errors (0.3 points each).
        vol = 0.01 / self.step_sd(1.0)
        _, mean_dev, pct_over = self.two_step(vol)
        s = 0.01
        theory_pct = 50 * ((1 - _NORMAL.cdf(math.log(1.0025) / s))
                           + _NORMAL.cdf(math.log(0.9975) / s))
        self.assertAlmostEqual(theory_pct, pct_over, delta=2.0)
        self.assertAlmostEqual(self.mean_dev_theory(s), mean_dev,
                               delta=0.05 * self.mean_dev_theory(s))
        # Deliberately extreme vol (one step = 0.5 of log sd, no FX
        # pair): deviation is |exp(g) - 1|, not |g|. The exp mean
        # is about 9% above the linear mean s*sqrt(2/pi), so a
        # linearized deviation fails both assertions.
        _, mean_dev, _ = self.two_step(0.5 / self.step_sd(1.0))
        theory = self.mean_dev_theory(0.5)
        linear = 0.5 * 10_000 * 0.5 * math.sqrt(2 / math.pi)
        self.assertAlmostEqual(theory, mean_dev,
                               delta=0.05 * theory)
        self.assertGreater(mean_dev, 1.04 * linear)


if __name__ == "__main__":
    unittest.main()
