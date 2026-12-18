"""Audit P7 / B9, final slice: independent validation of the
printed output of every inline __main__ section of simulate.py.

Slices 2-3 (test_simulate_independent.py) validated the lifted
functions; this file closes the rest of the inventory: the ~30
inline sections whose in-script assertions mostly compare the
script against numbers the script itself produced.

Method, non-circular by construction:
  * simulate is never imported. The script is run once as a
    subprocess and only its printed text is parsed.
  * Inputs (published rates, pool sizes, fees, targets) are
    literals in this file. Changing a constant in simulate.py
    without changing the published design fails here.
  * No oracle copies the producer's algorithm. StableSwap D is
    found by bisection on the published invariant and y by the
    closed-form quadratic root (the producer iterates Newton);
    concentrated liquidity and CPMM use closed forms derived
    from the reserve definitions; expected stale-centre profit
    is a Simpson integration of the half-normal payoff envelope
    (the producer uses a 200-point quantile quadrature, so a
    small, stated quadrature tolerance applies there and only
    there); vault/fee/ledger arithmetic is exact Fraction or
    integer arithmetic with conservation checks.
  * Printed values must match within half a unit of the last
    printed digit, unless a test states the quadrature tolerance.

What this does NOT prove, stated plainly:
  * The re-centring cadence table is a seeded path simulation.
    Replaying the seed would copy the producer, so its sampled
    columns are checked only against policy floors, bounds and
    monotonicity, never re-derived. recentre_run itself is
    validated in closed-form regimes in slice 3.
  * Bank/competitor quotes in the currency sections are external
    dated inputs, not computations: the SFD legs and every
    saving/difference derived from the printed bank leg are
    re-derived, the quote itself is taken as a published input.
  * Narrative historical claims (policy rates, export shares)
    and the 2.17-year insurance timeline are inputs here.  The
    recentres-per-year counts are read from the keeper section
    itself (sampled; the ops front pins them to the printed
    cadence table of the same run, after the 2026-12-17 fix
    that stopped two runs being mixed) and only the arithmetic
    built on them is checked here.
  * Nothing here says the model is the right model, that rates
    are current, or that any of it survives live markets. It
    proves the printed numbers follow from the stated inputs
    and formulas.
"""
import math
import re
import subprocess
import sys
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORACLE = Fraction(108, 100)          # EUR/USD centre, published
P = float(ORACLE)
AMM_KEEP = Fraction(9995, 10000)     # 5 bp swap fee
VAULT_KEEP = Fraction(999, 1000) ** 2  # 10 bp redeem + 10 bp mint
COUNTS = {}


def check_quadrature(case, section, printed, exact):
    """Producer uses a 200-point midpoint-quantile grid whose
    largest |z| is 2.807: it truncates the tail of a convex
    payoff and sits UNDER the true expectation -- 0.12% at the
    money, up to ~6% deep out of it (measured in slice 3,
    test_simulate_independent.py). So: never above the exact
    integral beyond rounding, never more than 7% below it.
    A formula drift (fee, range, sigma) moves these by far more,
    and an overstatement -- the dangerous direction for an LVR
    upper bound claimed as conservative -- fails outright.
    Note the honest consequence: the printed LVR 'upper bound'
    is itself understated by up to ~4% in the 15-minute rows
    by its own quadrature."""
    s = str(printed).strip()
    dec = len(s.split(".")[1]) if "." in s else 0
    v = num(s)
    case.assertLessEqual(v, exact + 0.51 * 10 ** -dec + 1e-9,
                         f"{section}: printed {s} above exact {exact}")
    case.assertGreaterEqual(v, 0.93 * exact - 0.51 * 10 ** -dec,
                            f"{section}: printed {s} vs exact {exact}")
    COUNTS[section] = COUNTS.get(section, 0) + 1


def num(s):
    return float(s.replace(",", ""))


def check(case, section, printed, expected, extra_tol=0.0):
    """Printed string must equal expected to its own rounding."""
    s = str(printed).strip()
    dec = len(s.split(".")[1]) if "." in s else 0
    tol = 0.51 * 10 ** -dec + extra_tol + 1e-12
    case.assertLessEqual(
        abs(num(s) - float(expected)), tol,
        f"{section}: printed {s} vs independent {float(expected)}")
    COUNTS[section] = COUNTS.get(section, 0) + 1


# --- independent AMM oracles (no Newton anywhere) ----------------

def ss_d(x, y, a):
    # Invariant (Egorov 2019, n=2): 4A(x+y)+D = 4AD + D^3/(4xy).
    # LHS-RHS is decreasing in D for D>0; bisect it.
    f = lambda d: 4 * a * (x + y) + d - 4 * a * d - d ** 3 / (4 * x * y)
    lo, hi = 1e-9, 4 * (x + y)
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def ss_y(x, d, a):
    # Invariant times y is quadratic; constant term negative, so
    # exactly one positive root.
    qa, qb, qc = 4 * a, 4 * a * x + d - 4 * a * d, -d ** 3 / (4 * x)
    return (-qb + math.sqrt(qb * qb - 4 * qa * qc)) / (2 * qa)


def ss_sell(x, y, dx, a):
    d = ss_d(x * P, y, a)
    y2 = ss_y((x + dx) * P, d, a)
    return y - y2, x + dx, y2


def cl_params(x, range_bps):
    r = range_bps / 10000
    pa, pb = P / (1 + r), P * (1 + r)
    # L from the x-reserve definition x = L(1/sqrt(p) - 1/sqrt(pb))
    liq = x / (1 / math.sqrt(P) - 1 / math.sqrt(pb))
    return liq, pa, pb


def cl_capacity(x, range_bps):
    liq, pa, pb = cl_params(x, range_bps)
    return liq * (1 / math.sqrt(pa) - 1 / math.sqrt(pb)) - x


def cl_sell(x, y, dx, range_bps, x_genesis=None):
    liq, pa, pb = cl_params(x if x_genesis is None else x_genesis,
                            range_bps)
    if x + dx > liq * (1 / math.sqrt(pa) - 1 / math.sqrt(pb)) + 1e-9:
        return None
    sp2 = 1 / ((x + dx) / liq + 1 / math.sqrt(pb))
    y2 = liq * (sp2 - math.sqrt(pa))
    return y - y2, x + dx, y2


def cpmm_sell(x, y, dx):
    y2 = x * y / (x + dx)
    return y - y2, x + dx, y2


def slip_bp(dy, dx):
    return (1 - dy / (dx * P)) * 10000


def hybrid_net(dx, a, range_bps, tvl=1_000_000.0, cl_share=0.5):
    x_cl, y_cl = tvl * cl_share / 2 / P, tvl * cl_share / 2
    x_ss, y_ss = tvl * (1 - cl_share) / 2 / P, tvl * (1 - cl_share) / 2
    fill = min(dx, max(cl_capacity(x_cl, range_bps), 0.0))
    gross = 0.0
    if fill > 0:
        gross += cl_sell(x_cl, y_cl, fill, range_bps)[0]
    if dx > fill:
        gross += ss_sell(x_ss, y_ss, dx - fill, a)[0]
    return gross * float(AMM_KEEP)


ATTACK_SIZES = [1000, 2000, 3500, 5000, 7500, 10000, 15000, 20000,
                30000, 45000, 65000, 90000, 120000, 160000, 210000,
                270000, 340000, 420000]


def expected_profit(nets, sigma_bps):
    """Half-normal payoff envelope by Simpson integration.

    Centre error magnitude z ~ |N(0,1)|; profit of size dx is
    net - dx*P*(1 - z*sigma/1e4); attacker picks the best size
    or nothing. Independent of the producer's quantile grid.
    """
    lines = [(net - dx * P, dx * P * sigma_bps / 10000)
             for dx, net in nets.items()]

    def integrand(z):
        best = max([0.0] + [c + d * z for c, d in lines])
        return best * math.sqrt(2 / math.pi) * math.exp(-z * z / 2)

    n, hi = 4000, 10.0
    h = hi / n
    s = integrand(0) + integrand(hi)
    for i in range(1, n):
        s += (4 if i % 2 else 2) * integrand(i * h)
    return s * h / 3


class Output(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run([sys.executable, str(ROOT / "simulate.py")],
                           capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, r.stderr[-2000:]
        cls.text = r.stdout
        parts = re.split(r"(?m)^(== .+ ==)$", cls.text)
        cls.sections = {}
        cls.order = []
        for i in range(1, len(parts), 2):
            cls.sections[parts[i]] = parts[i + 1]
            cls.order.append(parts[i])

    def sec(self, fragment):
        hits = [h for h in self.order if fragment in h]
        self.assertEqual(1, len(hits), fragment)
        return hits[0], self.sections[hits[0]]

    def test_00_thirty_sections_exact(self):
        self.assertEqual(30, len(self.order), self.order)

    # --- intro sections 1-6, exact Fraction arithmetic ----------
    def test_01_intro(self):
        btc_usd, eur_usd, usd_brl = 90000, ORACLE, Fraction(54, 10)
        btc_eur = btc_usd / eur_usd
        h, s = self.sec("SFD rates")
        m = re.search(r"BTC/EUR ([\d,]+\.\d+) \| BTC/BRL ([\d,]+) \| "
                      r"EUR/BRL ([\d.]+)", s)
        check(self, h, m[1], btc_eur)
        check(self, h, m[2], btc_usd * usd_brl)
        check(self, h, m[3], eur_usd * usd_brl)

        self._settle_section("SATEUR vault", 10000, btc_eur)

        h, s = self.sec("Forex DEX swaps")
        rows = re.findall(r"gross ([\d,]+\.\d+) \w+ \| fees? ([\d,]+\.\d+)"
                          r" \| net ([\d,]+\.\d+)", s)
        self.assertEqual(4, len(rows))
        grosses = [10000 * eur_usd, 10000 * usd_brl,
                   10000 * eur_usd * usd_brl, 10000 * eur_usd]
        keeps = [AMM_KEEP] * 3 + [VAULT_KEEP]
        for (g, f, n), ge, k in zip(rows, grosses, keeps):
            check(self, h, g, ge); check(self, h, n, ge * k)
            check(self, h, f, ge - ge * k)
        m = re.search(r"beats vault path by ([\d.]+)", s)
        check(self, h, m[1], grosses[0] * (AMM_KEEP - VAULT_KEEP))

        h, s = self.sec("Cost comparison: US$")
        bank = 10000 * (1 - Fraction(55, 1000)) * usd_brl  # 2%+3.5%
        amm = 10000 * usd_brl * AMM_KEEP
        vault = 10000 * usd_brl * VAULT_KEEP
        for pat, exp in [(r"Bank .*cost US\$ ([\d.]+)", 550),
                         (r"Bank .*net R\$ ([\d,]+\.\d+)", bank),
                         (r"AMM \(0.05%\):\s+cost US\$ ([\d.]+)", 5),
                         (r"AMM \(0.05%\).*net R\$ ([\d,]+\.\d+)", amm),
                         (r"vault \(0.20%\):\s+cost US\$ ([\d.]+)", 20),
                         (r"vault \(0.20%\).*net R\$ ([\d,]+\.\d+)", vault),
                         # Before tax only (2026-12-18 hidden
                         # clients): the 3.5% IOF in the bank line is
                         # not a saving, so the difference compares
                         # the 2% spread with the 0.05% fee -- US$ 195,
                         # never the old US$ 545.
                         (r"before tax.*US\$ ([\d.]+)", 195),
                         (r"before tax.*\+R\$ ([\d,]+\.\d+)",
                          amm - 10000 * Fraction(98, 100) * usd_brl)]:
            check(self, h, re.search(pat, s)[1], exp)

        h, s = self.sec("Forward hedge")
        g = 100000 * eur_usd * usd_brl
        for pat, exp in [(r"NOT guaranteed; beyond the band the payoff caps\): R\$ ([\d,]+\.\d+)", g),
                         (r"is 6.20: unhedged R\$ ([\d,]+\.\d+)", 620000),
                         (r"is 5.40: unhedged R\$ ([\d,]+\.\d+)", 540000)]:
            check(self, h, re.search(pat, s)[1], exp)
        self.assertEqual(2, s.count(f"hedged R$ {float(g):,.2f}"))

        h, s = self.sec("Fees, 10,000 EUR")
        stab = Fraction(10000 * 3, 100) * Fraction(30, 365)
        for pat, exp in [(r"Mint 0.10%: ([\d.]+)", 10),
                         (r"Stability 3% APY: ([\d.]+)", stab),
                         (r"Redeem 0.10%: ([\d.]+)", 10),
                         (r"Total: ([\d.]+)", 20 + stab)]:
            check(self, h, re.search(pat, s)[1], exp)

    def _settle_section(self, fragment, mint, p0):
        """Locks + the four settlement rows, exact Fractions."""
        h, s = self.sec(fragment)
        mint, p0 = Fraction(mint), Fraction(p0)
        m = re.search(r"Each side locks ([\d.]+) BTC, total ([\d.]+)", s)
        if m:
            check(self, h, m[1], mint / p0)
            check(self, h, m[2], 2 * mint / p0)
        rows = re.findall(
            r"P ([\d,]+\.\d+) -> ([\d,]+\.\d+) \(([+-]\d+)%\) \| "
            r"user (-?[\d.]+) BTC \((-?[\d,]+) \w+\) \| "
            r"HP (-?[\d.]+) BTC \((-?[\d,]+) \w+, ([+-][\d.]+)%\)", s)
        self.assertGreaterEqual(len(rows), 4, fragment)
        for p0s, p1s, pct, ub, uc, hb, hc, ret in rows[:4]:
            f = 1 + Fraction(int(pct), 100)
            p1 = p0 * f
            user, hp = mint / p1, 2 * mint / p0 - mint / p1
            self.assertEqual(2 * mint / p0, user + hp)  # conservation
            check(self, h, p0s, p0)
            # settlement prices are cent-rounded inputs (MXN -50%
            # row deliberately rounds the exact half up one cent)
            check(self, h, p1s, p1, extra_tol=0.01)
            check(self, h, ub, user); check(self, h, uc, mint)
            check(self, h, hb, hp); check(self, h, hc, hp * p1)
            check(self, h, ret, 200 * (f - 1))
        return h, s

    # --- AMM shoot-out + decision grid ---------------------------
    def test_02_shootout(self):
        h, s = self.sec("AMM shoot-out")
        x0, y0 = 500000 / P, 500000.0
        for line in s.splitlines():
            m = re.match(r"\s*([\d,]+) \|\s+([\d.]+) \|\s+([\d.]+) \|"
                         r"\s+([\d.]+|EXHAUSTED) \|\s+([\d.]+)", line)
            if not m:
                continue
            dx = num(m[1])
            check(self, h, m[2], slip_bp(ss_sell(x0, y0, dx, 100)[0], dx))
            check(self, h, m[3], slip_bp(ss_sell(x0, y0, dx, 1000)[0], dx))
            cl = cl_sell(x0, y0, dx, 10)
            if m[4] == "EXHAUSTED":
                self.assertIsNone(cl)
            else:
                check(self, h, m[4], slip_bp(cl[0], dx))
            check(self, h, m[5], slip_bp(cpmm_sell(x0, y0, dx)[0], dx))
        m = re.search(r"max absorbable[^:]*: ([\d,]+) EUR", s)
        check(self, h, m[1], cl_capacity(x0, 10))
        designs = [("SS A=100", lambda x, y, d: ss_sell(x, y, d, 100)),
                   ("SS A=1000", lambda x, y, d: ss_sell(x, y, d, 1000)),
                   ("CPMM", cpmm_sell)]
        for label, fn in designs:
            m = re.search(re.escape(label) + r": first slippage\s+"
                          r"([\d.]+) bp \| second slippage\s+([\d.]+) bp"
                          r" \| marginal price after flow ([\d.]+)"
                          r" USD/EUR \| USD left ([\d,]+)", s)
            dy1, x1, y1 = fn(x0, y0, 400000)
            dy2 = fn(x1, y1, 100000)[0]
            check(self, h, m[1], slip_bp(dy1, 400000))
            check(self, h, m[2], slip_bp(dy2, 100000))
            check(self, h, m[3], fn(x1, y1, 1.0)[0])   # 1 EUR probe
            check(self, h, m[4], y1)
        m = re.search(r"CL \+-0.1%: first slippage\s+([\d.]+) bp \| "
                      r"second swap EXHAUSTED — only ([\d,]+)", s)
        dy1, x1, y1 = cl_sell(x0, y0, 400000, 10)
        check(self, h, m[1], slip_bp(dy1, 400000))
        check(self, h, m[2], cl_capacity(x0, 10) - 400000)

    def test_03_decision_grid(self):
        h, s = self.sec("Decision grid")
        x0, y0 = 500000 / P, 500000.0
        a_rows = 0
        for line in s.splitlines():
            m = re.match(r"\s*(25|50|100|250|500|1000) \|"
                         r"((?:\s+[\d,.]+ \|){6}\s+[\d,]+)$", line)
            if m:
                a, cells = int(m[1]), [c.strip() for c in m[2].split("|")]
                a_rows += 1
                for cell, dx in zip(cells[:3], (10000, 100000, 250000)):
                    check(self, h, cell,
                          slip_bp(ss_sell(x0, y0, dx, a)[0], dx))
                dy, _, y2 = ss_sell(x0, y0, 400000, a)
                check(self, h, cells[3], dy)
                check(self, h, cells[4], 400000 * P - dy)
                check(self, h, cells[5], dy / (400000 * P) * 100)
                check(self, h, cells[6], y2)
                continue
            m = re.match(r"\s*(5|10|25|50|100) \|"
                         r"((?:\s+-?[\d,.]+ \|){7}\s+-?\d+)$", line)
            if m:
                rng = int(m[1]); r = rng / 10000
                c = [v.strip() for v in m[2].split("|")]
                check(self, h, c[0], slip_bp(cl_sell(x0, y0, 10000, rng)[0], 10000))
                check(self, h, c[1], slip_bp(cl_sell(x0, y0, 100000, rng)[0], 100000))
                cap = cl_capacity(x0, rng)
                check(self, h, c[2], cap)
                # max-fill $ is the capacity at the oracle rate, not USD out
                liq, pa, pb = cl_params(x0, rng)
                check(self, h, c[3], cap * P)  # oracle $ value of the EUR capacity
                check(self, h, c[4], (1 - 1 / (1 + r)) * 10000)
                check(self, h, c[5], rng)
                check(self, h, c[6], rng / 50 * 100)
                check(self, h, c[7], 50 - rng)
        self.assertEqual(6, a_rows)
        # (c) fee splits: every volume block, exact integers
        blocks = re.findall(r"volume (\d+)x TVL = \$([\d,]+); 5 bp fee "
                            r"pool = \$([\d,]+)/yr(.*?)(?=\n\n|\Z)", s, re.S)
        self.assertEqual(3, len(blocks))
        for mult, vol, pool, body in blocks:
            pool_e = 1000000 * int(mult) * 5 // 10000
            check(self, h, vol, 1000000 * int(mult))
            check(self, h, pool, pool_e)
            for lp, ins, prot, lpd, apr, insd, yrs, protd in re.findall(
                    r"(\d+)/\s*(\d+)/(\d+)\s+\|\s+([\d,]+) \|\s+([\d.]+)%"
                    r" \|\s+([\d,]+) \|\s+([\d.]+|never) \|\s+([\d,]+)",
                    body):
                lp, ins, prot = int(lp), int(ins), int(prot)
                self.assertEqual(100, lp + ins + prot)
                check(self, h, lpd, pool_e * lp / 100)
                check(self, h, apr, pool_e * lp / 100 / 10000)
                check(self, h, insd, pool_e * ins / 100)
                check(self, h, protd, pool_e * prot / 100)
                if ins:
                    check(self, h, yrs, 50000 / (pool_e * ins / 100))
                else:
                    self.assertEqual("never", yrs)
        m = re.search(r"that is \$([\d,]+)/yr to split", s)
        check(self, h, m[1], 20000000 * 5 // 10000)
        for lp, ins, prot, a, b, c in re.findall(
                r"(\d+)/(\d+)/(\d+): LP \$([\d,]+) \| insurance "
                r"\$([\d,]+) \| protocol \$([\d,]+)", s):
            for cell, share in ((a, lp), (b, ins), (c, prot)):
                check(self, h, cell, 10000 * int(share) / 100)

    # --- composed hybrid: re-examination + reserve sweep --------
    DESIGNS = [("A50/r25", 50, 25), ("A100/r25", 100, 25),
               ("A25/r25", 25, 25), ("A50/r50", 50, 50),
               ("A25/r50", 25, 50), ("A50/r100", 50, 100),
               ("A25/r100", 25, 100), ("A25/r200", 25, 200)]

    def _nets(self, a, rng, **kw):
        return {dx: hybrid_net(dx, a, rng, **kw) for dx in ATTACK_SIZES}

    def test_04_reexamination(self):
        h, s = self.sec("Pool re-examination")
        nets = {n: self._nets(a, r) for n, a, r in self.DESIGNS}
        for line in s.splitlines():
            m = re.match(r"\s*(1,000|10,000|50,000|100,000|200,000) \|"
                         r"((?:\s+[\d.]+ \|){7}\s+[\d.]+)$", line)
            if m:
                dx = num(m[1])
                for cell, (n, a, r) in zip(
                        [c.strip() for c in m[2].split("|")], self.DESIGNS):
                    check(self, h, cell,
                          (1 - hybrid_net(dx, a, r) / (dx * P)) * 10000)
                continue
            m = re.match(r"sigma\s+(\d+)bp \| (.+)", line)
            if m:
                cells = dict(re.findall(r"(A\d+/r\d+) \$([\d,]+)", m[2]))
                for n, a, r in self.DESIGNS:
                    exp = expected_profit(nets[n], float(m[1]))
                    # producer: 200-pt quantile quadrature
                    check_quadrature(self, h, cells[n], exp)
                continue
            m = re.match(r"(.+?) \(sigma ([\d.]+)bp\) \| (.+)", line)
            if m and "vol" in m[1]:
                vol = 0.16 if "vol16" in m[1] else 0.08
                lag = 1.0 if "lag1h" in m[1] else 0.25
                sigma = vol * math.sqrt(lag / 8760) * 10000
                check(self, h, m[2], sigma)
                cells = dict(re.findall(r"(A\d+/r\d+) ([\d.]+)%", m[3]))
                for n, a, r in self.DESIGNS:
                    exp = expected_profit(nets[n], sigma) * (8760 / lag) / 10000
                    check_quadrature(self, h, cells[n], exp)
                continue
            m = re.match(r"CL share (\d+)% \| (.+)", line)
            if m:
                share = int(m[1]) / 100
                cells = dict(re.findall(r"(A\d+/r\d+) \$([\d,]+)", m[2]))
                for n, a, r in self.DESIGNS[:5]:
                    best = max([0.0] + [hybrid_net(dx, a, r, cl_share=share)
                                        - dx * P * 0.99
                                        for dx in ATTACK_SIZES])
                    check(self, h, cells[n], best)
                continue
            m = re.match(r"A=\s*(\d+) r50 \| legit cost\s+(\d+) bp \| "
                         r"attacker profit @500bp \$([\d,]+)", line)
            if m:
                net = hybrid_net(400000, int(m[1]), 50)
                check(self, h, m[2], (1 - net / (400000 * P)) * 10000)
                check(self, h, m[3], net - 400000 * P * 0.95)
                continue
            m = re.match(r"TVL \$([\d,]+) sell EUR ([\d,]+) \| (.+)", line)
            if m:
                tvl, dx = num(m[1]), num(m[2])
                cells = dict(re.findall(r"(A\d+/r\d+) ([\d.]+)", m[3]))
                for n, a, r in (self.DESIGNS[0], self.DESIGNS[3],
                                self.DESIGNS[5]):
                    check(self, h, cells[n],
                          (1 - hybrid_net(dx, a, r, tvl=tvl) / (dx * P))
                          * 10000)

    def test_05_reserve_sweep(self):
        h, s = self.sec("Reserve-split sweep")
        sigma15 = 0.08 * math.sqrt(0.25 / 8760) * 10000
        rows = 0
        for m in re.finditer(
                r"CL (\d+)% \| cost bp 10k\s+([\d.]+) 50k\s+([\d.]+) "
                r"100k\s+([\d.]+) 200k\s+([\d.]+) \| CL max fill EUR\s+"
                r"([\d,]+) \| toxic/event sigma10 \$\s*([\d.]+) sigma15m "
                r"\$\s*([\d.]+) \| LVR bound\s+([\d.]+)% TVL/yr \| tail "
                r"400k legit\s+([\d.]+) bp, attacker @500bp \$\s*([\d,]+)",
                s):
            rows += 1
            share = int(m[1]) / 100
            for cell, dx in zip(m.groups()[1:5],
                                (10000, 50000, 100000, 200000)):
                check(self, h, cell, (1 - hybrid_net(
                    dx, 25, 50, cl_share=share) / (dx * P)) * 10000)
            check(self, h, m[6],
                  cl_capacity(1000000 * share / 2 / P, 50))
            nets = self._nets(25, 50, cl_share=share)
            e10, e15 = (expected_profit(nets, 10.0),
                        expected_profit(nets, sigma15))
            check_quadrature(self, h, m[7], e10)
            check_quadrature(self, h, m[8], e15)
            lvr = e15 * (8760 / 0.25) / 10000
            check_quadrature(self, h, m[9], lvr)
            net = hybrid_net(400000, 25, 50, cl_share=share)
            check(self, h, m[10], (1 - net / (400000 * P)) * 10000)
            check(self, h, m[11], net - 400000 * P * 0.95)
        self.assertEqual(7, rows)

    # --- ten currency designs ------------------------------------
    # ccy, mint, BTC/USD input, ccy per USD (published Dec 2026),
    # 30-day range of the quoted pair, quoted-pair centre
    CCY = [
        ("BRL", 10000, 90000, Fraction("5.68"), ("5.5108", "5.9490", "5.68")),
        ("JPY", 1000000, 90000, Fraction("160.65"), ("158.15", "160.82", "160.65")),
        ("GBP", 10000, 47500, 1 / Fraction("1.30"), ("1.2918", "1.3503", "1.30")),
        ("CHF", 10000, 47500, Fraction("0.856"), ("0.81276", "0.85619", "0.856")),
        ("AUD", 10000, 47500, 1 / Fraction("0.6576"), ("0.65758", "0.69234", "0.6576")),
        ("CAD", 10000, 47500, Fraction("1.4256"), ("1.41054", "1.43848", "1.4256")),
        ("NZD", 10000, 47500, 1 / Fraction("0.5401"), ("0.53611", "0.56496", "0.5401")),
        ("SEK", 10000, 47500, Fraction("10.3554"), ("9.76198", "10.43792", "10.3554")),
        ("NOK", 10000, 47500, Fraction("9.8612"), ("9.38746", "9.95737", "9.8612")),
        ("MXN", 10000, Fraction("49342.13"), Fraction("19.759"),
         ("18.4197", "19.8515", "19.7590")),
    ]

    def test_06_currencies(self):
        for ccy, mint, btc_usd, per_usd, (lo, hi, mid) in self.CCY:
            h, s = self._settle_section(f"SAT{ccy} design", mint,
                                        Fraction(btc_usd) * per_usd)
            # rate line: BTC/ccy and EUR cross follow from inputs
            m = re.search(rf"BTC/{ccy} ([\d,]+(?:\.\d+)?) \| "
                          rf"EUR/{ccy} ([\d.]+)", s)
            check(self, h, m[1], Fraction(btc_usd) * per_usd)
            check(self, h, m[2], ORACLE * per_usd)
            # SFD legs on US$ 10,000; bank quote is an external input,
            # the saving built on it is re-derived
            gross = 10000 * per_usd
            amm, vault = gross * AMM_KEEP, gross * VAULT_KEEP
            check(self, h, re.search(r"SFD AMM \(0.05%\):\s+net (?:R\$ )?"
                                     r"([\d,]+\.\d+)", s)[1], amm)
            check(self, h, re.search(r"SFD vault \(0.20%\):\s+net (?:R\$ )?"
                                     r"([\d,]+\.\d+)", s)[1], vault)
            bank = num(re.search(r"Bank \(.*?\): net (?:R\$ )?([\d,]+\.\d+)",
                                 s)[1])
            m = re.search(r"Fee/spread difference, AMM vs bank, before tax \(model, no live AMM/liquidity\): (?:US\$ [\d.]+ \| )?"
                          r"\+?(?:R\$ )?([\d,]+\.\d+)", s)
            # BRL's bank net includes 3.5% IOF, which is not a saving
            # (2026-12-18): its difference is against the 2% spread
            # alone. Every other bank quote is spread/fee only.
            bank_pretax = (10000 * 0.98 * float(per_usd)
                           if ccy == "BRL" else bank)
            check(self, h, m[1], float(amm) - bank_pretax,
                  extra_tol=0.01)
            # EUR cross swap
            m = re.search(rf"10,000 SATEUR -> SAT{ccy}: gross (?:R\$ )?"
                          r"([\d,]+\.\d+) \w* ?\| fee (?:R\$ )?([\d,]+\.\d+) \| "
                          r"net (?:R\$ )?([\d,]+\.\d+)", s)
            g = 10000 * ORACLE * per_usd
            check(self, h, m[1], g)
            check(self, h, m[2], g * (1 - AMM_KEEP))
            check(self, h, m[3], g * AMM_KEEP)
            # 30-day range percentages around the centre
            m = re.search(r"30-day \S+ range ([\d.]+)-([\d.]+) = "
                          r"(-?[\d.]+)% to \+?(-?[\d.]+)% around ([\d.]+)",
                          s)
            self.assertEqual((lo, hi, mid), (m[1], m[2], m[5]), ccy)
            check(self, h, m[3],
                  (Fraction(lo) / Fraction(mid) - 1) * 100)
            check(self, h, m[4],
                  (Fraction(hi) / Fraction(mid) - 1) * 100)

    # --- Phase 1, cadence bounds, ledgers -------------------------
    def test_07_phase1(self):
        h, s = self.sec("Phase 1 prototype")
        for label, mint, p0 in (("SATUSD", 100, Fraction(90000)),
                                ("SATEUR", 100, Fraction(90000) / ORACLE)):
            m = re.search(rf"{label}: each side locks ([\d.]+) BTC, "
                          r"total ([\d.]+)", s)
            check(self, h, m[1], mint / p0); check(self, h, m[2], 2 * mint / p0)
            rows = re.findall(
                rf"{label}: P ([\d,]+\.\d+) -> ([\d,]+\.\d+) "
                r"\(([+-]\d+)%\) \| user (-?[\d.]+) BTC \((-?[\d,]+) \w+\)"
                r" \| HP (-?[\d.]+) BTC \((-?[\d,]+) \w+, ([+-][\d.]+)%\)",
                s)
            self.assertEqual(4, len(rows))
            for p0s, p1s, pct, ub, uc, hb, hc, ret in rows:
                f = 1 + Fraction(int(pct), 100); p1 = p0 * f
                user = mint / p1; hp = 2 * mint / p0 - user
                for cell, exp in ((p1s, p1), (ub, user), (uc, mint),
                                  (hb, hp), (hc, hp * p1),
                                  (ret, 200 * (f - 1))):
                    check(self, h, cell, exp)
        p0 = Fraction(90000) / ORACLE; p1 = p0 * Fraction(7, 10)
        m = re.search(r"New vault at P ([\d,]+\.\d+): each side locks "
                      r"([\d.]+) BTC; HP tops up ([\d.]+) BTC \(its "
                      r"([\d.]+)", s)
        hp_old = 200 / p0 - 100 / p1
        check(self, h, m[1], p1); check(self, h, m[2], 100 / p1)
        check(self, h, m[3], 100 / p1 - hp_old); check(self, h, m[4], hp_old)
        per_wallet = Fraction(100, 90000) + 100 / p0
        m = re.search(r"Per wallet: ([\d.]+) BTC collateral \(\+ "
                      r"([\d.]+) fee budget = ([\d.]+)", s)
        check(self, h, m[1], per_wallet)
        check(self, h, m[3], per_wallet + Fraction(m[2]))
        check(self, h, re.search(r"both sides: ([\d.]+)", s)[1],
              2 * per_wallet)
        m = re.search(r"Faucet requests per wallet: (\d+) at 10,000 "
                      r"sats, (\d+) at 1,000 sats, (\d+) at 0.00102", s)
        need = per_wallet + Fraction(1, 10000)
        for cell, drip in ((m[1], Fraction(10000, 10 ** 8)),
                           (m[2], Fraction(1000, 10 ** 8)),
                           (m[3], Fraction("0.00102"))):
            self.assertEqual(math.ceil(need / drip), int(cell))
            COUNTS[h] = COUNTS.get(h, 0) + 1
        check(self, h, re.search(r"= ([\d.]+) vs oracle", s)[1], ORACLE)
        m = re.search(r"per wallet: ([\d.]+) BTC collateral, (\d+) "
                      r"requests", s)
        check(self, h, m[1], per_wallet / 10)
        self.assertEqual(math.ceil((per_wallet / 10 + Fraction(1, 10000))
                                   / Fraction(10000, 10 ** 8)), int(m[2]))

    def test_08_cadence_bounds_only(self):
        """Seeded sampling: policy floors/bounds, NOT re-derived."""
        h, s = self.sec("re-centring cadence")
        rows = re.findall(r"(\d+)% (decided 25bp/24h|alt 15bp/4h|"
                          r"alt 50bp/4h)\s+([\d.]+)\s+([\d.]+)\s+"
                          r"([\d.]+)%", s)
        self.assertEqual(9, len(rows))
        decided = []
        for vol, policy, per_day, mean_dev, over in rows:
            per_day, mean_dev, over = map(float, (per_day, mean_dev, over))
            trigger = int(re.search(r"(\d+)bp", policy)[1])
            max_age = 24 if "24h" in policy else 4
            self.assertGreaterEqual(per_day, 24 / max_age - 0.05)
            self.assertLess(mean_dev, trigger)
            self.assertTrue(0 <= over <= 100)
            if trigger <= 25:
                # only one 5-minute step can carry it past 25 bp
                self.assertLess(over, 1.0)
            if "decided" in policy:
                decided.append(per_day)
            COUNTS[h + " (bounds)"] = COUNTS.get(h + " (bounds)", 0) + 3
        self.assertEqual(sorted(decided), decided)  # more vol, more rolls

    def test_09_ledgers(self):
        h, s = self.sec("In-kind insurance")
        for d, true, fo, ho, ratio in re.findall(
                r"(\d+)%\s+(\d+)b\s+(-?\d+)b\s+(-?\d+)b\s+([\d.]+)%", s):
            d = int(d) / 100
            t = 300 + 200 * (1 - d)          # sats + depegged in-kind
            check(self, h, true, t); check(self, h, fo, 500 - t)
            check(self, h, ho, 400 - t)
            check(self, h, ratio, t / (d * 10000) * 100)
        m = re.search(r"caller price -10%/-25%: sats credited "
                      r"\+([\d.]+)%/\+([\d.]+)%", s)
        check(self, h, m[1], (1 / .9 - 1) * 100)
        check(self, h, m[2], (1 / .75 - 1) * 100)
        years = re.search(r"\[([\d., ]+)\]", s)[1].split(", ")
        for cell, inflow in zip(years, (5, 10, 20, 50)):
            check(self, h, cell, 200 / inflow)

        h, s = self.sec("Unallocated-half")
        slice_ = 20000000 * 4 // 10000
        for pat, exp in [
                (r"LP slice 4 bp = \$([\d,]+)/yr", slice_),
                (r"= (\d+) bp APR; swap", slice_ * 10000 // 1000000),
                (r"total (\d+) bp attributed", 280),
                (r"captures \$([\d,]+) \(90%\)", slice_ * 9 // 10),
                (r"incumbents \$([\d,]+),", slice_ // 10),
                (r"fees 20 bp = \$([\d,]+)", 2000),
                (r"max LP recapture 8 bp = \$([\d,]+)", 800),
                (r"net \$-([\d,]+)", 1200)]:
            check(self, h, re.search(pat, s)[1], exp)

        h, s = self.sec("keeper pay")
        # Swap stack only: 2.50% of $1M TVL (B9 correction --
        # the old 35,000 added the unallocated mint/redeem half).
        fees, lp = 25000, 20000
        bucket = lp * 5 // 100
        n8 = int(re.search(r"recentres (\d+)/yr at 8% vol", s)[1])
        n15 = num(re.search(r"15% vol: ([\d,]+)/yr", s)[1])
        for pat, exp in [(r"LP slice \$([\d,]+)", lp),
                         (r"insurance \$([\d,]+),", fees - lp),
                         (r"bucket \$([\d,]+)/yr", bucket),
                         (r"LP net \$([\d,]+)", lp - bucket),
                         (r"= ([\d.]+)% APR; insurance",
                          (lp - bucket) / 10000),
                         (r"bucket \$([\d.]+)/recentre", bucket / n8),
                         (r"[\d,]+/yr recentres, bucket \$([\d.]+)",
                          bucket / n15)]:
            check(self, h, re.search(pat, s)[1], exp)
        for cost, annual, pf, pi in re.findall(
                r"keeper cost \$([\d.]+)/recentre = \$([\d,]+\.\d+)/yr:"
                r"[^;]*; ([\d.]+)% of swap fees, ([\d.]+)%", s):
            a = float(cost) * n8
            check(self, h, annual, a)
            check(self, h, pf, a / fees * 100)
            check(self, h, pi, a / (fees - lp) * 100)

        h, s = self.sec("Insurance-claim trigger")
        for tvl, f, ins, day, days, claims, acc in re.findall(
                r"TVL \$([\d,]+): fees \$([\d,]+)/yr, insurance "
                r"\$([\d,]+)/yr = \$([\d.]+)/day; US\$100 threshold in "
                r"([\d.]+) days \(([\d.]+) claims/yr\); 30-day accrual "
                r"\$([\d,]+\.\d+)", s):
            tvl = num(tvl); fees_e = tvl * 25 / 1000; ins_e = fees_e / 5
            for cell, exp in ((f, fees_e), (ins, ins_e),
                              (day, ins_e / 365), (days, 100 / (ins_e / 365)),
                              (claims, ins_e / 100),
                              (acc, ins_e * 30 / 365)):
                check(self, h, cell, exp)
        for n, cost, annual, ps, pb in re.findall(
                r"\((\d+)/yr\) at \$([\d.]+)/claim = \$([\d,]+\.\d+)/yr "
                r"= ([\d.]+)% of the insurance slice, ([\d.]+)%", s):
            a = int(n) * float(cost)
            check(self, h, annual, a)
            check(self, h, ps, a / 5000 * 100)
            check(self, h, pb, a / 1000 * 100)
        # insurance cents from cumulative fee cents: 20% slice,
        # first cent at 1 (ceiling), then one per 5
        m = re.search(r"1/5/6/10/11 cents: \[([\d, ]+)\]", s)
        got = [int(v) for v in m[1].split(", ")]
        self.assertEqual([-(-c // 5) for c in (1, 5, 6, 10, 11)], got)

        h, s = self.sec("Attributed-claim")
        for annual, days, month in re.findall(
                r"\$([\d,]+)/yr, US\$50 in ([\d.]+) days, "
                r"\$([\d.]+)/month", s):
            a = num(annual)
            check(self, h, days, 50 / (a / 365))
            check(self, h, month, a / 12)
        for pat, exp in [
                (r"100,000 sats at BTC \$47,500 = \$([\d.]+)", 47.50),
                (r"100,000 sats at BTC \$90,000 = \$([\d.]+)", 90.0),
                (r"30-day accrual \$([\d.]+)", 2000 * 30 / 365),
                (r"a \$1 claim is ([\d.]+)%", 12.5)]:
            check(self, h, re.search(pat, s)[1], exp)

    def test_10_haircut_draw_ptax(self):
        h, s = self.sec("Per-holder haircut")
        # largest-remainder, re-implemented from the definition
        balances = {"whale": 50000000, "mid": 30000000,
                    "small": 19999900, "tiny": 100}
        supply, u = sum(balances.values()), 100003
        self.assertEqual(100000000, supply)
        exact = {k: Fraction(u * b, supply) for k, b in balances.items()}
        floors = {k: int(v) for k, v in exact.items()}
        residual = u - sum(floors.values())
        order = sorted(balances, key=lambda k: -(exact[k] - floors[k]))
        alloc = dict(floors)
        for k in order[:residual]:
            alloc[k] += 1
        self.assertEqual(u, sum(alloc.values()))     # exact conservation
        m = re.search(r"-> whale ([\d,]+) / mid ([\d,]+) / small "
                      r"([\d,]+) / tiny (\d+)", s)
        for cell, k in zip(m.groups(), ("whale", "mid", "small", "tiny")):
            check(self, h, cell, alloc[k])
        check(self, h, re.search(r"sum ([\d,]+), residual", s)[1],
              sum(floors.values()))
        check(self, h, re.search(r"residual (\d+) to", s)[1], residual)
        # 500 sats / 100k equal holders: floor 0, ceiling 100k, LR 500
        self.assertIn("floor allocates 0, ceiling allocates 100,000 "
                      "(200x), largest-remainder allocates 500 exactly", s)
        self.assertEqual(200, 100000 // 500)

        h, s = self.sec("Draw authorization")
        owed, fund = 25000000, 1250000
        m = re.search(r"owed ([\d,]+) deductible ([\d,]+) shortfall "
                      r"([\d,]+); 5%-target fund covers ([\d,]+), "
                      r"uncovered ([\d,]+), in-kind residual obligation "
                      r"([\d,]+)", s)
        ded = owed * 5 // 1000
        check(self, h, m[2], ded)
        check(self, h, m[4], owed * 5 // 100)
        check(self, h, m[5], num(m[3]) - fund)
        for gap, pre, post, covered, hair in re.findall(
                r"gap -([\d.]+)%: shortfall pre-deductible EUR "
                r"([\d,]+), post EUR ([\d,]+), covered EUR ([\d,]+), "
                r"haircut EUR ([\d,]+)", s):
            # EUR 10M supply, vault floor -50%, deductible 0.5%,
            # fund EUR 500,000
            pre_e = 10000000 * 2 * (float(gap) / 100 - 0.5)
            post_e = pre_e - 50000
            cov = min(post_e, 500000)
            for cell, exp in ((pre, pre_e), (post, post_e),
                              (covered, cov), (hair, post_e - cov)):
                check(self, h, cell, exp)
        check(self, h, re.search(r"HP share at 8% on EUR 10M is EUR "
                                 r"([\d,]+)/yr", s)[1],
              10000000 * 8 // 100 * 80 // 100)

        h, s = self.sec("PTAX")
        buy, sell = Fraction("5.679660"), Fraction("5.680340")
        mid = (buy + sell) / 2
        fix = 90000 * mid
        check(self, h, re.search(r"BTC/BRL: R\$ ([\d,]+\.\d+)", s)[1], fix)
        check(self, h, re.search(r"cross divergence ([\d.]+) bps", s)[1],
              (Fraction(512000) / fix - 1) * 10000)
        m = re.search(r"move the fix R\$ ([\d.]+) \(([\d.]+) bps\)", s)
        check(self, h, m[1], 90000 * (sell - buy) / 2)
        check(self, h, m[2], 90000 * (sell - buy) / 2 / fix * 10000)
        check(self, h, re.search(r"live median R\$ ([\d,]+\.\d+) = fix",
                                 s)[1], fix * Fraction(1005, 1000))
        self.assertIn("halts []", s)          # exactly +0.5% does not halt
        self.assertIn("1 halt (cross divergence)", s)

    def test_98_quadrature_floor_has_teeth_at_percent_scale(self):
        # Regression (B9 review): the floor once carried an absolute
        # -1.0, which made it negative -- toothless -- for every
        # LVR row whose exact value is under ~1.07 (% of TVL rows
        # run ~0.3). A printed tenth of the exact integral must fail.
        with self.assertRaises(AssertionError):
            check_quadrature(self, "regression", "0.032", 0.3223)
        COUNTS.pop("regression", None)

    def test_99_coverage_counts(self):
        # Filled from the run itself; asserted so coverage cannot
        # silently shrink. See EXPECTED below.
        self.maxDiff = None
        self.assertEqual(EXPECTED, COUNTS)


EXPECTED = {'== AMM re-centring cadence (DECISIONS.md section 11) == (bounds)': 27,
 '== AMM shoot-out: SATEUR/SATUSD, $1M pool, oracle 1.08 ==': 34,
 '== Attributed-claim authorization/cadence (DECISIONS.md section 17) ==': 18,
 '== Cost comparison: US$ 10,000 USD -> BRL (WHITEPAPER.md sections 2.1/6.1) ==': 8,
 '== Decision grid: open Phase 2 parameters (not adopted) ==': 158,
 '== Draw authorization and proof (DECISIONS.md section 19) ==': 16,
 '== Fees, 10,000 EUR / 30 days (WHITEPAPER.md sections 7/8) ==': 4,
 '== Forex DEX swaps (WHITEPAPER.md section 6.1) ==': 13,
 '== Forward hedge (WHITEPAPER.md section 6.2) ==': 3,
 '== In-kind insurance balance (DECISIONS.md section 12) ==': 26,
 '== Insurance-claim trigger (DECISIONS.md section 16) ==': 42,
 '== Per-holder haircut allocation (DECISIONS.md section 18) ==': 6,
 '== Phase 1 prototype vaults: US$ 100 SATUSD + EUR 100 SATEUR ==': 64,
 '== Pool re-examination: composed hybrid, stale centre ==': 149,
 '== Re-centring keeper pay (DECISIONS.md section 14) ==': 16,
 '== Reserve-split sweep: CL share, decided terms ==': 70,
 '== SATAUD design: mint 10,000 AUD at BTC/AUD 72,232.36 (Dec 2026) ==': 40,
 '== SATBRL design: mint R$ 10,000 at BTC/BRL 511,200 (Dec 2026) ==': 40,
 '== SATBRL oracle leg: PTAX settlement fix vs live spot (section 3.5) ==': 5,
 '== SATCAD design: mint 10,000 CAD at BTC/CAD 67,716.00 (Dec 2026) ==': 40,
 '== SATCHF design: mint 10,000 CHF at BTC/CHF 40,660 (Dec 2026) ==': 40,
 '== SATEUR vault: mint 10,000 EUR at BTC/EUR 83,333.33 ==': 30,
 '== SATGBP design: mint 10,000 GBP at BTC/GBP 36,538.46 (Dec 2026) ==': 40,
 '== SATJPY design: mint 1,000,000 JPY at BTC/JPY 14,458,500 (Dec 2026) ==': 40,
 '== SATMXN design: mint 10,000 MXN at BTC/MXN 974,951.15 (Dec 2026) ==': 40,
 '== SATNOK design: mint 10,000 NOK at BTC/NOK 468,407.00 (Dec 2026) ==': 40,
 '== SATNZD design: mint 10,000 NZD at BTC/NZD 87,946.68 (Dec 2026) ==': 40,
 '== SATSEK design: mint 10,000 SEK at BTC/SEK 491,881.50 (Dec 2026) ==': 40,
 '== SFD rates (illustrative, not live quotes) ==': 3,
 '== Unallocated-half LP attribution (DECISIONS.md section 13) ==': 8}

if __name__ == "__main__":
    unittest.main()
