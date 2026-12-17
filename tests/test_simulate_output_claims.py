"""B9/P7 independent output validation, front D: claims, haircut,
draw, and the PTAX oracle leg (simulate.py, roughly lines
2368-2890; DECISIONS.md sections 16-20 and WHITEPAPER.md 3.5).

Method. simulate.py is never imported. It is run once, offline,
as a subprocess, and the five printed sections below are parsed
from that real output. Every substantive printed number is then
classified and counted in EXPECTED_COUNTS:

  inputs      published inputs locked against the literals in
              this file (TVLs, thresholds, costs, rates, dates);
  rederived   printed results recomputed here from first
              principles with exact Fractions / exact integer
              sats, never by copying the script's expressions
              into an oracle that would share its mistakes;
  relations   printed numbers that depend on a seeded sampled
              path upstream, checked only by bounds and by
              relations between printed columns, and labelled
              as such. The one case here is the re-centrings per
              year (the cadence section's own sampled count,
              annualised -- 888/yr since the 2026-12-17 B9 fix
              stopped it mixing two runs; the ops front pins it
              to the printed table): this file does not replay
              that path and does not claim the count is right,
              and checks only that it is at least the 365/yr a
              24-hour maximum age forces, identical in both rows,
              and that the money and percentage columns follow
              from the printed count.

Rounding. A number printed to k decimals must equal the exact
Fraction rounded half-up to k decimals (the convention section
17 states, and which every vector here satisfies, including the
exact halves 228.125 -> 228.13 and 9.125 -> 9.13). That is
tighter than a half-unit tolerance band: the printed digits
themselves are pinned. Sats, cents, counts and whole dollars are
exact integers with no tolerance at all.

Conservation and who keeps the residue, checked on the printed
columns themselves, not just on the re-derivation:
  * fee allocation: insurance = fee - floor(80% of fee), so the
    sub-cent rounding residue goes to insurance, not to the LP
    slice -- at a 1-cent cumulative fee insurance already has
    the whole cent and the LP slice has 0;
  * haircut: floors + residual = U exactly, final allocations
    sum to U, every holder within < 1 sat of exact pro-rata,
    residual sats to the largest exact remainders;
  * draw: collateral + deductible + covered + uncovered = owed;
    the holder bears deductible + uncovered, the fund never pays
    more than it holds, and the in-kind floor leaves any sub-cent
    remainder unconverted with the holder (the council vector is
    exact, so its remainder is 0 -- stated, not assumed);
  * PTAX: the midpoint is exact in twice-micro terms, either side
    alone moves the fix by exactly the half-spread, the +0.5%
    divergence boundary does not halt and one centavo past it
    does.

Defect found here, fixed 2026-12-17 and kept as a regression
below: the printed sentence "largest-remainder is not [escaped
by splitting] (exact sum)" was false as a universal claim. Exact
sum is a property of the aggregate; an individual holder can
still shift sats onto others by splitting into pieces whose
remainders all rank below the other holders'. Counterexample in
the regression test, which now asserts the corrected sentence
and the shift itself. DECISIONS.md section 18 itself claims only
exact sum and < 1 sat per holder, and the allocation is
reporting-only, never a debit -- which bounds the damage but did
not make the old sentence true.

Not validated here, exactly:
  * section/decision numbers in headers and "Decided" lines
    (locked as text where the header is locked, never counted);
  * the upstream sampled cadence behind the re-centring count,
    and every other
    section of simulate.py (other B9 fronts);
  * the provenance of the published inputs themselves (that gross
    swap fees are 2.50% of TVL at 50x volume, that a claim costs $0.10-1.00, the
    20/80 split, 50 bps deductible, 5% fund target, the PTAX
    buy/sell pair and the three live venue quotes): locked as
    inputs, not evidence;
  * qualitative printed claims with no number to check (delay is
    free, breaker never gates, authentication binds destination,
    escrow / single-use / single-shot, snapshot honesty, tie-break
    hash behaviour -- the dust vector ties everywhere but prints
    no winners, and the base vector does not tie at all);
  * distinctions the printed vectors cannot make: the three live
    PTAX quotes are symmetric, so median and mean coincide; the
    council in-kind conversion is exact, so floor and rounding
    coincide there (the floor residue is checked as arithmetic,
    not observed in the output);
  * the closing PTAX status line: the two 2026-12-17 dates, the
    wiring claims and the pending-Signet statement are status
    assertions about other code, not arithmetic this output can
    prove;
  * anything about real markets, real PTAX publication, or
    whether these policies are wise. Offline arithmetic only.
"""
import re
import subprocess
import sys
import unittest
from datetime import date
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

HEADERS = [
    "== Insurance-claim trigger (DECISIONS.md section 16) ==",
    "== Attributed-claim authorization/cadence "
    "(DECISIONS.md section 17) ==",
    "== Per-holder haircut allocation (DECISIONS.md section 18) ==",
    "== Draw authorization and proof (DECISIONS.md section 19) ==",
    "== SATBRL oracle leg: PTAX settlement fix vs live spot "
    "(section 3.5) ==",
]
KEYS = ["insurance_claim", "attributed_claim", "haircut", "draw",
        "ptax"]

# Printed numeric fields checked, by section and class. See the
# module docstring for the classes. Section labels are excluded;
# repeated printed fields are counted each time they are printed
# and checked (a drift in one copy must fail even if the other
# copy is right).
EXPECTED_COUNTS = {
    # 4 TVL rows (3 inputs + 6 derived each), 6 pay rows (the two
    # per-recentre rows are relations, count included), small-pool
    # sweep, allocation line, journal line, decided thresholds.
    "insurance_claim": {"inputs": 32, "rederived": 53,
                        "relations": 8},
    # 7 claimant rows, 2 threshold-value rows, claim-cost line,
    # small holder, unallocated insurance, decided thresholds.
    "attributed_claim": {"inputs": 28, "rederived": 35,
                         "relations": 0},
    # Dust vector, base vector (floors/remainders/finals), Sybil
    # floor vector.
    "haircut": {"inputs": 8, "rederived": 24, "relations": 0},
    # Council vector, stability drain, 3 gap rows.
    "draw": {"inputs": 6, "rederived": 20, "relations": 0},
    # Fix/median/divergence, half-spread, +0.5% boundary, staleness
    # (dates counted as locked inputs). Closing status line excluded.
    "ptax": {"inputs": 9, "rederived": 10, "relations": 0},
}

NUM = r"[\d,]+(?:\.\d+)?"
SECTIONS = {}


def setUpModule():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "simulate.py")],
        capture_output=True, text=True, timeout=300, cwd=ROOT)
    if proc.returncode != 0:
        raise AssertionError(
            f"simulate.py exited {proc.returncode}:\n{proc.stderr}")
    out = proc.stdout
    starts = []
    for header in HEADERS:
        if out.count(header) != 1:
            raise AssertionError(
                f"header occurs {out.count(header)} times: {header}")
        starts.append(out.index(header))
    if starts != sorted(starts):
        raise AssertionError("front-D sections out of order")
    for i, key in enumerate(KEYS):
        end = starts[i + 1] if i + 1 < len(starts) else len(out)
        SECTIONS[key] = out[starts[i]:end]


def F(text):
    return Fraction(text.replace(",", ""))


def round_half_up(value, places):
    """Exact half-up rounding of a Fraction (sign-symmetric)."""
    scale = 10 ** places
    scaled = Fraction(value) * scale
    if scaled >= 0:
        whole = (scaled.numerator * 2 + scaled.denominator) \
            // (2 * scaled.denominator)
    else:
        return -round_half_up(-value, places)
    return Fraction(whole, scale)


class Checker:
    """Counts every printed field it checks, by class."""

    def __init__(self, tc):
        self.tc = tc
        self.counts = {"inputs": 0, "rederived": 0, "relations": 0}

    def _eq(self, kind, printed, expected, places, label):
        expected = Fraction(expected)
        if places is not None:
            expected = round_half_up(expected, places)
        self.tc.assertEqual(expected, F(printed)
                            if isinstance(printed, str) else printed,
                            label)
        self.counts[kind] += 1

    def inp(self, printed, expected, label=""):
        self._eq("inputs", printed, expected, None, label)

    def der(self, printed, expected, places=None, label=""):
        self._eq("rederived", printed, expected, places, label)

    def rel(self, printed, expected, places=None, label=""):
        self._eq("relations", printed, expected, places, label)

    def rel_bound(self, printed, low, high, label=""):
        value = F(printed)
        self.tc.assertTrue(low <= value
                           and (high is None or value <= high),
                           f"{label}: {value} outside [{low}, {high}]")
        self.counts["relations"] += 1
        return value

    def finish(self, key):
        self.tc.assertEqual(EXPECTED_COUNTS[key], self.counts, key)


def one(tc, pattern, text, label=""):
    found = re.findall(pattern, text)
    tc.assertEqual(1, len(found), f"{label}: {pattern} -> {found}")
    return found[0]


# Published base scenario, as literals (DECISIONS.md sections
# 8/13/14 as corrected 2026-12-17, restated in the section 16-17
# comments): $1M TVL, gross SWAP fees 2.50% of TVL scaling with
# TVL (the swap stack only -- the old 3.5% added the unallocated
# mint/redeem half, which neither the keeper carve nor the pool
# insurance slice is taken from), 80/20 LP/insurance, keeper
# bucket 5% of the LP slice, $20M/yr mint+redeem flow.
BASE_TVL = 1_000_000
FEE_RATE = Fraction(25, 1000)
INSURANCE_SHARE = Fraction(20, 100)
BASE_FEES = BASE_TVL * FEE_RATE                       # 25,000
BASE_INSURANCE = BASE_FEES * INSURANCE_SHARE          # 5,000
BASE_BUCKET = BASE_FEES * Fraction(80, 100) * Fraction(5, 100)
YEAR = 365


class HeadersTest(unittest.TestCase):
    def test_five_sections_present_in_order_and_nonempty(self):
        self.assertEqual(KEYS, list(SECTIONS))
        for key, header in zip(KEYS, HEADERS):
            self.assertTrue(SECTIONS[key].startswith(header), key)
            # No section may silently shrink to its header.
            self.assertGreaterEqual(
                len([ln for ln in SECTIONS[key].splitlines()
                     if ln.strip()]), 5, key)


class InsuranceClaimTest(unittest.TestCase):
    ROW = (rf"TVL \$({NUM}): fees \$({NUM})/yr, insurance "
           rf"\$({NUM})/yr = \$({NUM})/day; US\$({NUM}) threshold "
           rf"in ({NUM}) days \(({NUM}) claims/yr\); ({NUM})-day "
           rf"accrual \$({NUM})")
    PAY = (rf"pay (daily|per recentre|threshold) \((\d+)/yr\) at "
           rf"\$({NUM})/claim = \$({NUM})/yr = ({NUM})% of the "
           rf"insurance slice, ({NUM})% of the keeper bucket")

    def test_all_printed_numbers(self):
        text = SECTIONS["insurance_claim"]
        c = Checker(self)
        rows = re.findall(self.ROW, text)
        self.assertEqual(4, len(rows))
        for row, tvl in zip(rows, (10_000, 250_000, 1_000_000,
                                   10_000_000)):
            (p_tvl, p_fees, p_ins, p_day, p_thr, p_days, p_claims,
             p_age, p_accrual) = row
            c.inp(p_tvl, tvl)
            c.inp(p_thr, 100)
            c.inp(p_age, 30)
            fees = tvl * FEE_RATE
            insurance = fees * INSURANCE_SHARE
            c.der(p_fees, fees)
            c.der(p_ins, insurance)
            c.der(p_day, insurance / YEAR, 2)
            # Days for the slice alone to reach the $100 threshold.
            c.der(p_days, Fraction(100) / (insurance / YEAR), 2)
            c.der(p_claims, insurance / 100, 1)
            c.der(p_accrual, insurance * 30 / YEAR, 2)

        pay = re.findall(self.PAY, text)
        self.assertEqual(6, len(pay))
        # Threshold cadence is derived ($5,000 / $100), daily is the
        # calendar, per-recentre is the sampled upstream count.
        expected_n = {"daily": YEAR,
                      "threshold": BASE_INSURANCE / 100}
        recentre_counts = []
        for (cadence, p_n, p_cost, p_annual, p_pct_i,
             p_pct_b), cost in zip(
                pay, (Fraction(1, 10), 1) * 3):
            c.inp(p_cost, cost)
            if cadence == "per recentre":
                # SEEDED SAMPLE, relations only: a 24-hour maximum
                # age forces at least one a day; nothing in this
                # section bounds it above, so no upper bound is
                # invented here.
                n = c.rel_bound(p_n, YEAR, None, "recentres/yr")
                recentre_counts.append(n)
                check = c.rel
            elif cadence == "daily":
                c.inp(p_n, expected_n[cadence])
                n, check = Fraction(YEAR), c.der
            else:
                c.der(p_n, expected_n[cadence])
                n, check = expected_n[cadence], c.der
            annual = n * cost
            check(p_annual, annual, 2)
            check(p_pct_i, annual / BASE_INSURANCE * 100, 2)
            check(p_pct_b, annual / BASE_BUCKET * 100, 2)
        self.assertEqual(recentre_counts[0], recentre_counts[1])

        # $10k pool: 12 monthly sweeps against its own $50 slice
        # and $10 bucket (both re-derived, not read off the row;
        # at $1 a claim the sweep exceeds the whole bucket).
        m = one(self, rf"US\$ ({NUM})k TVL monthly age sweep: "
                rf"\$({NUM})/yr at \$({NUM})/claim \(({NUM})% of "
                rf"slice, ({NUM})% of bucket\); \$({NUM})/yr at "
                rf"\$({NUM}) \(({NUM})% of slice, ({NUM})% of "
                rf"bucket\)", text, "small sweep")
        small_fees = 10_000 * FEE_RATE
        small_slice = small_fees * INSURANCE_SHARE
        small_bucket = small_fees * Fraction(80, 100) \
            * Fraction(5, 100)
        c.inp(m[0], 10)
        c.inp(m[2], Fraction(1, 10))
        c.inp(m[6], 1)
        for p_annual, p_slice, p_bucket, cost in (
                (m[1], m[3], m[4], Fraction(1, 10)),
                (m[5], m[7], m[8], Fraction(1))):
            annual = 12 * cost
            c.der(p_annual, annual, 2)
            c.der(p_slice, annual / small_slice * 100, 1)
            c.der(p_bucket, annual / small_bucket * 100, 1)

        # Spam cost: insurance keeps the rounding residue.
        m = one(self, r"insurance allocation at cumulative fee "
                r"(\d+)/(\d+)/(\d+)/(\d+)/(\d+) cents: "
                r"\[(\d+), (\d+), (\d+), (\d+), (\d+)\] -- each cent "
                rf"after the first needs ({NUM}) cents of fees, "
                rf"about \$({NUM}) notional at ({NUM}) bp",
                text, "allocation")
        for p_fee, fee in zip(m[:5], (1, 5, 6, 10, 11)):
            c.inp(p_fee, fee)
        for p_alloc, fee in zip(m[5:10], (1, 5, 6, 10, 11)):
            # LP slice is floored at 80%; insurance is the rest.
            c.der(p_alloc, fee - (fee * 80) // 100)
        c.der(m[10], 1 / INSURANCE_SHARE)          # 5 cents a cent
        c.der(m[11], Fraction(5, 100) / Fraction(5, 10_000))
        c.inp(m[12], 5)

        m = one(self, rf"honest cadence journal growth at base: "
                rf"({NUM}) claims x at most ({NUM}) entries = "
                rf"({NUM}) entries/yr", text, "journal")
        c.der(m[0], BASE_INSURANCE / 100)
        c.inp(m[1], 5)
        c.der(m[2], BASE_INSURANCE / 100 * 5)

        m = one(self, rf"due at US\$({NUM}) claimable value or "
                rf"({NUM})-day-old accrual", text, "decided")
        c.inp(m[0], 100)
        c.inp(m[1], 30)
        c.finish("insurance_claim")

    def test_trigger_boundaries_and_residue_owner(self):
        # On the printed columns: the $10k pool's 30-day accrual is
        # far under $100, so the age rule, not the threshold, is
        # what fires there; at $250k the threshold (29.20 days)
        # fires before the 30-day age. The crossover is exactly
        # where 30 days of slice equals $100.
        rows = re.findall(self.ROW, SECTIONS["insurance_claim"])
        days = [F(r[5]) for r in rows]
        accrual = [F(r[8]) for r in rows]
        self.assertGreater(days[0], 30)
        self.assertLess(accrual[0], 100)
        for d, a in zip(days[1:], accrual[1:]):
            self.assertLess(d, 30)
            self.assertGreater(a, 100)
        crossover_tvl = Fraction(100 * YEAR, 30) \
            / (FEE_RATE * INSURANCE_SHARE)
        self.assertTrue(10_000 < crossover_tvl < 250_000)
        # Residue owner, exhaustively for small cumulative fees:
        # LP floor + insurance = fee (nothing minted or lost), and
        # insurance is never under its exact 20% -- the sub-cent
        # residue is insurance's, at fee 1 the entire cent.
        for fee in range(0, 501):
            lp = fee * 80 // 100
            insurance = fee - lp
            self.assertEqual(fee, lp + insurance)
            self.assertGreaterEqual(insurance, fee * INSURANCE_SHARE)
            self.assertLess(insurance - fee * INSURANCE_SHARE, 1)
        self.assertEqual((0, 1), (1 * 80 // 100, 1 - 1 * 80 // 100))


class AttributedClaimTest(unittest.TestCase):
    def test_all_printed_numbers(self):
        text = SECTIONS["attributed_claim"]
        c = Checker(self)
        # First principles: roll keeper 0.5 bp of $1M, 52 rolls;
        # hedge providers 80% of a 3% stability fee; bucket as in
        # section 16; unallocated 4 bp / 1 bp of $20M flow.
        roll = BASE_TVL * Fraction(5, 100_000) * 52
        hp_total = BASE_TVL * Fraction(3, 100) * Fraction(80, 100)
        unalloc_lp = 20_000_000 * Fraction(4, 10_000)
        unalloc_ins = 20_000_000 * Fraction(1, 10_000)
        claimants = [
            ("roll keeper (weekly rolls)", None, roll),
            ("hedge provider, 10% share", 10, hp_total / 10),
            ("re-centring keeper bucket", None, BASE_BUCKET),
            ("unallocated LP, 10% holder", 10, unalloc_lp / 10),
            ("unallocated LP, 1% holder", 1, unalloc_lp / 100),
            ("unallocated LP, 0.1% holder", Fraction(1, 10),
             unalloc_lp / 1000),
            ("unallocated insurance into fund", None, unalloc_ins),
        ]
        for name, share, annual in claimants:
            m = one(self, re.escape(name) + rf": \$({NUM})/yr, "
                    rf"US\$({NUM}) in ({NUM}) days, \$({NUM})/month",
                    text, name)
            if share is not None:
                printed_share = re.search(
                    rf"({NUM})%", name).group(1)
                c.inp(printed_share, share, name)
            c.der(m[0], annual, label=name)
            c.inp(m[1], 50, name)
            # Half-up matters here: 228.125 and 9.125 are exact.
            c.der(m[2], Fraction(50 * YEAR) / annual, 2, name)
            c.der(m[3], annual / 12, 2, name)

        rows = re.findall(rf"({NUM}) sats at BTC \$({NUM}) = "
                          rf"\$({NUM})", text)
        self.assertEqual(2, len(rows))
        for (p_sats, p_btc, p_usd), btc in zip(rows, (47_500,
                                                      90_000)):
            c.inp(p_sats, 100_000)
            c.inp(p_btc, btc)
            c.der(p_usd, Fraction(100_000, 100_000_000) * btc, 2)

        m = one(self, rf"claim cost \$({NUM})-({NUM}) is "
                rf"({NUM})-({NUM})% of \$({NUM}); \$({NUM}) monthly "
                rf"is ({NUM})% of the roll keeper's year, ({NUM})% "
                rf"of the 10% hedge provider's, ({NUM})% of the "
                rf"re-centring bucket", text, "claim cost")
        c.inp(m[0], Fraction(1, 10))
        c.inp(m[1], 1)
        c.der(m[2], Fraction(1, 10) / 50 * 100, 1)
        c.der(m[3], Fraction(1, 50) * 100, 1)
        c.inp(m[4], 50)
        c.inp(m[5], 1)
        for printed, annual in zip(m[6:9], (roll, hp_total / 10,
                                            BASE_BUCKET)):
            c.der(printed, Fraction(12) / annual * 100, 2)

        m = one(self, rf"({NUM})% unallocated-LP holder: "
                rf"\$({NUM})/yr, a \$({NUM}) claim is ({NUM})% of a "
                rf"year's accrual -- ({NUM})-day reminder",
                text, "small holder")
        c.inp(m[0], Fraction(1, 10))
        c.der(m[1], unalloc_lp / 1000)
        c.inp(m[2], 1)
        c.der(m[3], Fraction(1) / (unalloc_lp / 1000) * 100, 1)
        c.inp(m[4], 365)

        m = one(self, rf"unallocated insurance: ({NUM}) claims/yr "
                rf"at \$({NUM}), ({NUM})-day accrual \$({NUM}); "
                rf"piggyback cost \$({NUM})-\$({NUM})/yr against "
                rf"the \$({NUM}) bucket", text, "unalloc insurance")
        c.der(m[0], unalloc_ins / 50)
        c.inp(m[1], 50)
        c.inp(m[2], 30)
        c.der(m[3], unalloc_ins * 30 / YEAR, 2)
        c.der(m[4], unalloc_ins / 50 * Fraction(1, 10), 2)
        c.der(m[5], unalloc_ins / 50 * 1, 2)
        c.der(m[6], BASE_BUCKET)

        m = one(self, rf"advisory cadence due at ({NUM}) sats / "
                rf"({NUM}) quote cents or ({NUM}) days "
                rf"\(({NUM})-day unallocated-LP reminder\)",
                text, "decided")
        for printed, value in zip(m, (100_000, 5_000, 30, 365)):
            c.inp(printed, value)
        c.finish("attributed_claim")

    def test_threshold_scale_is_honest(self):
        # The rows price a $50 scale, but the decided trigger is
        # 100,000 sats: $47.50 at the paper level and $90 at the
        # design base, both printed. So at the design base the
        # real sat threshold takes 1.8x the printed days -- the
        # output never says otherwise, and this pins the gap so a
        # reader (or a future edit) cannot quietly equate them.
        text = SECTIONS["attributed_claim"]
        values = [F(r[2]) for r in re.findall(
            rf"({NUM}) sats at BTC \$({NUM}) = \$({NUM})", text)]
        self.assertEqual([Fraction(95, 2), Fraction(90)], values)
        self.assertEqual(Fraction(9, 5), values[1] / 50)
        # 5,000 quote cents, by contrast, is $50 exactly.
        self.assertEqual(50, Fraction(5_000, 100))


def largest_remainder(uncovered, balances):
    """Independent exact implementation for checking printed
    vectors and the Sybil claim: Fraction shares, floor, then one
    sat each to the largest fractional parts (ties by larger
    balance, then name -- no printed vector ties)."""
    supply = sum(balances.values())
    exact = {h: Fraction(uncovered * b, supply)
             for h, b in balances.items()}
    alloc = {h: int(v) for h, v in exact.items()}  # floor, v >= 0
    residual = uncovered - sum(alloc.values())
    order = sorted(balances,
                   key=lambda h: (-(exact[h] - alloc[h]),
                                  -balances[h], h))
    for h in order[:residual]:
        alloc[h] += 1
    return alloc, exact, residual


class HaircutTest(unittest.TestCase):
    SNAPSHOT = {"whale": 50_000_000, "mid": 30_000_000,
                "small": 19_999_900, "tiny": 100}

    def test_all_printed_numbers(self):
        text = SECTIONS["haircut"]
        c = Checker(self)
        m = one(self, rf"U=({NUM}) sats over ({NUM}) holders of "
                rf"({NUM}) cents \(supply ({NUM})\): floor "
                rf"allocates ({NUM}), ceiling allocates ({NUM}) "
                rf"\(({NUM})x\), largest-remainder allocates "
                rf"({NUM}) exactly \(residual ({NUM}) < ({NUM}) "
                rf"holders\)", text, "dust vector")
        uncovered, holders, balance = 500, 100_000, 1_000
        supply = holders * balance
        exact_each = Fraction(uncovered * balance, supply)
        self.assertEqual(Fraction(1, 200), exact_each)  # 0.005 sat
        c.inp(m[0], uncovered)
        c.inp(m[1], holders)
        c.inp(m[2], balance)
        c.der(m[3], supply)
        c.der(m[4], holders * int(exact_each))
        ceiling_each = -(-exact_each.numerator // exact_each.denominator)
        c.der(m[5], holders * ceiling_each)
        c.der(m[6], Fraction(holders * ceiling_each, uncovered))
        # Largest-remainder on 100,000 identical holders: exactly
        # 500 of them get 1 sat (which 500 is the tie-break's
        # business, not printed and not checked), the rest 0.
        c.der(m[7], uncovered)
        c.der(m[8], uncovered - holders * int(exact_each))
        c.inp(m[9], holders)

        m = one(self, r"base vector U=([\d,]+): floors "
                r"\{'whale': (\d+), 'mid': (\d+), 'small': (\d+), "
                r"'tiny': (\d+)\} sum ([\d,]+), residual (\d+) to "
                r"largest remainders \{'whale': (\d+), 'mid': "
                r"(\d+), 'small': (\d+), 'tiny': (\d+)\} -> whale "
                r"([\d,]+) / mid ([\d,]+) / small ([\d,]+) / tiny "
                r"(\d+)", text, "base vector")
        uncovered = 100_003
        supply = sum(self.SNAPSHOT.values())
        self.assertEqual(100_000_000, supply)
        c.inp(m[0], uncovered)
        names = ["whale", "mid", "small", "tiny"]
        floors, remainders = {}, {}
        for i, name in enumerate(names):
            numerator = uncovered * self.SNAPSHOT[name]
            floors[name] = numerator // supply
            remainders[name] = numerator % supply
            c.der(m[1 + i], floors[name], label=f"floor {name}")
        c.der(m[5], sum(floors.values()))
        c.der(m[6], uncovered - sum(floors.values()))
        for i, name in enumerate(names):
            c.der(m[7 + i], remainders[name],
                  label=f"remainder {name}")
        alloc, exact, residual = largest_remainder(
            uncovered, self.SNAPSHOT)
        for i, name in enumerate(names):
            c.der(m[11 + i], alloc[name], label=f"final {name}")
        # Conservation on the printed finals, and < 1 sat each.
        self.assertEqual(uncovered,
                         sum(F(m[11 + i]) for i in range(4)))
        self.assertEqual(2, residual)
        for name in names:
            self.assertLess(abs(alloc[name] - exact[name]), 1)
        # The 2 residual sats went to mid and whale: small's
        # remainder is 300 short of whale's, so small -- not
        # the fund, not nobody -- is who the rounding leaves out.
        self.assertEqual(300,
                         remainders["whale"] - remainders["small"])
        self.assertEqual(floors["small"], alloc["small"])

        m = one(self, rf"Sybil floor escape at ({NUM}) sat/cent: "
                rf"one ({NUM})-cent holder exact ({NUM}) sats; "
                rf"split ({NUM}) x ({NUM}) cents, each exact "
                rf"({NUM}) sat, floor total ({NUM})",
                text, "sybil floor")
        rate = Fraction(1, 100)
        c.inp(m[0], rate)
        c.inp(m[1], 100_000)
        c.der(m[2], 100_000 * rate)
        c.der(m[3], Fraction(100_000, 10))
        c.inp(m[4], 10)
        c.der(m[5], 10 * rate)
        c.der(m[6], 10_000 * int(10 * rate))
        c.finish("haircut")

    def test_exact_sum_and_residual_bounds(self):
        # The properties DECISIONS.md section 18 actually claims,
        # on awkward snapshots: sum is U, 0 <= residual < N, every
        # holder within < 1 sat, U = 0 and U = supply included.
        snapshots = [
            self.SNAPSHOT,
            {"a": 1, "b": 2, "c": 3, "d": 999_994},
            {f"h{i}": i + 1 for i in range(97)},
        ]
        for snapshot in snapshots:
            for uncovered in (0, 1, 2, 96, 97, 500, 100_003,
                              sum(snapshot.values())):
                alloc, exact, residual = largest_remainder(
                    uncovered, snapshot)
                self.assertEqual(uncovered, sum(alloc.values()))
                self.assertTrue(0 <= residual < len(snapshot)
                                or uncovered == 0)
                for h in snapshot:
                    self.assertLess(abs(alloc[h] - exact[h]), 1)

    def test_regression_printed_sybil_claim_for_largest_remainder(self):
        # DEFECT, fixed 2026-12-17 (simulate.py sentence, not
        # DECISIONS.md 18): "floor-only allocation is escaped by
        # splitting, largest-remainder is not (exact sum)".
        # Counterexample, exact sats. Supply 30 cents, U = 3:
        # A holds 20, B and C 5 each. A whole: exact 2, B/C 0.5
        # each, residual 1 to B or C, A is allocated 2. A split
        # into five 4-cent pieces: each exact 0.4, B/C still 0.5,
        # floors all 0, residual 3 goes to B, C and one piece --
        # A is allocated 1, half its haircut, and the other sat
        # lands on B/C. The aggregate is still exactly 3, which
        # is all "exact sum" ever promised. Reporting-only bounds
        # the harm; it does not rescue the old sentence. This
        # regression asserts the corrected sentence is printed,
        # the old one is gone, and the shift really happens.
        text = SECTIONS["haircut"]
        self.assertNotIn("largest-remainder is not (exact sum)", text)
        self.assertIn("largest-remainder keeps the exact sum in "
                      "aggregate, but splitting can still shift sats "
                      "between holders", text)
        self.assertIn("reporting only, never a debit, is what "
                      "bounds the harm", text)
        whole, _, _ = largest_remainder(
            3, {"a": 20, "b": 5, "c": 5})
        split_balances = {f"a{i}": 4 for i in range(5)}
        split_balances.update({"b": 5, "c": 5})
        split, exact, _ = largest_remainder(3, split_balances)
        self.assertEqual(3, sum(split.values()))     # exact sum
        self.assertEqual(2, whole["a"])
        # Splitting halves A's allocation; B and C absorb the sat.
        self.assertEqual(
            1, sum(v for h, v in split.items() if h.startswith("a")))
        self.assertEqual(2, split["b"] + split["c"])
        # Each identity is still within one sat of exact -- the
        # only per-holder property largest-remainder promises.
        for h in split_balances:
            self.assertLess(abs(split[h] - exact[h]), 1)

class DrawTest(unittest.TestCase):
    def test_all_printed_numbers(self):
        text = SECTIONS["draw"]
        c = Checker(self)
        # Council vector from first principles: 1,000,000 cents
        # minted at P0 = 10,000,000 cents/BTC with 2x collateral,
        # gap price p1 = 4,000,000. Face is 0.1 BTC, collateral
        # 20,000,000 sats, owed at p1 is 0.25 BTC.
        cents, p0, p1 = 1_000_000, 10_000_000, 4_000_000
        sats = 100_000_000
        collateral = Fraction(cents, p0) * 2 * sats
        owed = Fraction(cents, p1) * sats
        deductible = owed * Fraction(50, 10_000)     # 50 bps
        shortfall = owed - collateral - deductible
        fund = owed * Fraction(5, 100)               # 5% target
        covered = min(fund, shortfall)
        uncovered = shortfall - covered
        in_kind_exact = uncovered * p1 / sats
        m = one(self, rf"council vector: owed ({NUM}) deductible "
                rf"({NUM}) shortfall ({NUM}); ({NUM})%-target fund "
                rf"covers ({NUM}), uncovered ({NUM}), in-kind "
                rf"residual obligation ({NUM}) cents", text,
                "council vector")
        c.der(m[0], owed)
        c.der(m[1], deductible)
        c.der(m[2], shortfall)
        c.inp(m[3], 5)
        c.der(m[4], covered)
        c.der(m[5], uncovered)
        c.der(m[6], int(in_kind_exact))              # floor, cents
        # Conservation on printed columns; holder bears deductible
        # plus uncovered; the in-kind floor happens to be exact
        # here, so no sub-cent residue is hidden in this vector.
        self.assertEqual(F(m[0]), collateral + F(m[1]) + F(m[4])
                         + F(m[5]))
        self.assertEqual(in_kind_exact, int(in_kind_exact))
        self.assertLessEqual(F(m[4]), fund)

        m = one(self, rf"stability_unpaid drain: HP share at "
                rf"({NUM})% on EUR ({NUM})M is EUR ({NUM})/yr vs a "
                rf"EUR ({NUM}) target fund", text, "drain")
        supply = 10_000_000
        c.inp(m[0], 8)
        c.inp(m[1], 10)
        hp_share = supply * Fraction(8, 100) * Fraction(80, 100)
        c.der(m[2], hp_share)
        c.der(m[3], supply * Fraction(5, 100))
        # "under one year": 500,000 / 640,000 of a year.
        self.assertLess(Fraction(supply * 5, 100) / hp_share, 1)

        rows = re.findall(
            rf"gap -({NUM})%: shortfall pre-deductible EUR ({NUM}), "
            rf"post EUR ({NUM}), covered EUR ({NUM}), haircut EUR "
            rf"({NUM})", text)
        self.assertEqual(3, len(rows))
        fund_eur = supply * Fraction(5, 100)
        deductible_eur = supply * Fraction(50, 10_000)
        for row, gap in zip(rows, (Fraction(105, 2), 55, 60)):
            c.inp(row[0], gap)
            ratio = 1 - Fraction(gap) / 100   # p1 / P0, exact
            # 2x collateral is worth 2r of face at the gap price.
            pre = max(Fraction(0), (1 - 2 * ratio) * supply)
            post = max(Fraction(0), pre - deductible_eur)
            covered = min(fund_eur, post)
            c.der(row[1], pre)
            c.der(row[2], post)
            c.der(row[3], covered)
            c.der(row[4], post - covered)
            # Printed-column conservation: deductible + covered +
            # haircut rebuilds the pre-deductible shortfall, and
            # the fund is never overdrawn.
            self.assertEqual(F(row[1]), deductible_eur + F(row[3])
                             + F(row[4]))
            self.assertLessEqual(F(row[3]), fund_eur)
        c.finish("draw")

    def test_deductible_and_fund_boundaries(self):
        # Boundaries the printed rows straddle, exact: the 50 bps
        # deductible absorbs gaps down to -50.25% (pre = 0.5% of
        # face), and the 5% fund then covers down to -52.75%;
        # one basis point of price past either, money moves. The
        # printed -52.5% row is inside the fund, -55% outside it.
        supply = Fraction(10_000_000)
        deductible = supply * Fraction(50, 10_000)
        fund = supply * Fraction(5, 100)

        def outcome(ratio):
            pre = max(Fraction(0), (1 - 2 * ratio) * supply)
            post = max(Fraction(0), pre - deductible)
            covered = min(fund, post)
            return post, covered, post - covered

        self.assertEqual((0, 0, 0), outcome(Fraction(4975, 10_000)))
        self.assertGreater(outcome(Fraction(4974, 10_000))[0], 0)
        post, covered, haircut = outcome(Fraction(4725, 10_000))
        self.assertEqual((fund, fund, 0), (post, covered, haircut))
        self.assertGreater(outcome(Fraction(4724, 10_000))[2], 0)
        # In-kind floor residue in general: converting uncovered
        # sats at p1 floors to whole cents, so up to just under
        # one cent of value stays unconverted -- with the holder,
        # never minted for the fund. 3,625,001 sats at the council
        # price is the printed 145,000 cents plus 0.04 cent.
        exact = Fraction(3_625_001 * 4_000_000, 100_000_000)
        self.assertEqual(145_000, int(exact))
        self.assertTrue(0 < exact - int(exact) < 1)


class PtaxTest(unittest.TestCase):
    def test_all_printed_numbers(self):
        text = SECTIONS["ptax"]
        c = Checker(self)
        btc_usd = 90_000
        buy = Fraction(5_679_660, 1_000_000)
        sell = Fraction(5_680_340, 1_000_000)
        midpoint = (buy + sell) / 2
        fix = btc_usd * midpoint
        # Three published live quotes; the median is the middle
        # one, not the mean (they coincide here only because the
        # quotes are symmetric -- noted, so this vector alone
        # cannot distinguish median from mean).
        quotes = sorted((511_900, 512_000, 512_100))
        median = Fraction(quotes[1])
        self.assertEqual(median, Fraction(sum(quotes), 3))
        m = one(self, rf"settlement BTC/BRL: R\$ ({NUM}) "
                rf"\(({NUM}) x midpoint\(({NUM}), ({NUM})\) = "
                rf"({NUM}) x ({NUM})\); live spot median "
                rf"\(mint/redeem\): R\$ ({NUM}); cross divergence "
                rf"({NUM}) bps", text, "fix")
        c.der(m[0], fix, 2)
        c.inp(m[1], btc_usd)
        c.inp(m[2], buy)
        c.inp(m[3], sell)
        c.inp(m[4], btc_usd)
        c.der(m[5], midpoint)
        c.der(m[6], median, 2)
        c.der(m[7], (median - fix) / fix * 10_000, 2)

        m = one(self, rf"either side alone would move the fix "
                rf"R\$ ({NUM}) \(({NUM}) bps\)", text, "half-spread")
        half_spread = btc_usd * (sell - buy) / 2
        c.der(m[0], half_spread, 2)
        c.der(m[1], half_spread / fix * 10_000, 2)
        # Buy-only and sell-only fixes straddle the midpoint fix by
        # exactly that amount; the midpoint favours neither party.
        self.assertEqual(fix - half_spread, btc_usd * buy)
        self.assertEqual(fix + half_spread, btc_usd * sell)

        m = one(self, rf"live median R\$ ({NUM}) = fix \+({NUM})% "
                rf"exactly: halts \[\]; R\$ ({NUM}): ({NUM}) halt "
                rf"\(cross divergence\)", text, "boundary")
        c.der(m[0], fix * Fraction(1005, 1000), 2)
        c.inp(m[1], Fraction(1, 2))
        c.der(m[2], fix * Fraction(1005, 1000)
              + Fraction(1, 100), 2)
        c.der(m[3], 1)

        m = one(self, r"PTAX dated (\d{4}-\d{2}-\d{2}) at "
                r"(\d{4}-\d{2}-\d{2}): leg None, halts \['ptax: "
                r"ptax_date (\d{4}-\d{2}-\d{2}) is (\d+) days old, "
                r"over the (\d+)-day PTAX freshness bound", text,
                "staleness")
        fix_date, at_date = date(2026, 11, 30), date(2026, 12, 8)
        for printed, expected in zip(m[:3], (fix_date, at_date,
                                             fix_date)):
            self.assertEqual(expected.isoformat(), printed)
            c.counts["inputs"] += 1
        c.der(m[3], (at_date - fix_date).days)
        c.inp(m[4], 7)
        c.finish("ptax")

    def test_boundaries_are_where_the_output_says(self):
        # +0.5% is 50 bps exactly and does not halt; one centavo
        # more is over, by an exact fraction of a basis point.
        # Freshness: 7 days is the bound, the printed 8 is past it.
        fix = Fraction(511_200)
        edge = fix * Fraction(1005, 1000)
        self.assertEqual(50, (edge - fix) / fix * 10_000)
        over = edge + Fraction(1, 100)
        self.assertGreater((over - fix) / fix * 10_000, 50)
        self.assertLess((over - fix) / fix * 10_000, 51)
        self.assertEqual(7, (date(2026, 12, 8)
                             - date(2026, 12, 1)).days)
        self.assertEqual(8, (date(2026, 12, 8)
                             - date(2026, 11, 30)).days)
        # Midpoint residue: buy+sell is even in micro here, so the
        # midpoint is a whole micro; an odd pair would sit on a
        # half-micro, which is why the leg carries twice-micro.
        self.assertEqual(0, (5_679_660 + 5_680_340) % 2)
        self.assertEqual(Fraction(568, 100),
                         Fraction(5_679_660 + 5_680_340, 2_000_000))


class CountsTest(unittest.TestCase):
    def test_expected_counts_cover_every_section(self):
        self.assertEqual(set(KEYS), set(EXPECTED_COUNTS))
        totals = {kind: sum(v[kind] for v in EXPECTED_COUNTS.values())
                  for kind in ("inputs", "rederived", "relations")}
        # 83 locked inputs, 142 re-derived, 8 sampled-path
        # relation fields: 233 printed fields in front D.
        self.assertEqual({"inputs": 83, "rederived": 142,
                          "relations": 8}, totals)


if __name__ == "__main__":
    unittest.main()
