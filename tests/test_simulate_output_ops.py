"""Independent validation of simulate.py's printed operations sections.

Scope (the __main__ sections, in printed order):
  * Phase 1 prototype vaults (SATUSD + SATEUR, roll, funding)
  * AMM re-centring cadence        (DECISIONS.md section 11)
  * In-kind insurance balance     (DECISIONS.md section 12)
  * Unallocated-half LP attribution (DECISIONS.md section 13)
  * Re-centring keeper pay        (DECISIONS.md section 14)

Method -- deliberately non-circular:
  * simulate.py is NEVER imported; none of its constants or
    functions is read.  It is run once, as a user runs it, via
    subprocess (sys.executable), and only its printed text is
    parsed.
  * Every expected value is re-derived here from first principles
    (exact Fraction arithmetic where the quantity is exact;
    ledger conservation -- who pays each line, parts sum to the
    total) from published inputs hardcoded below as literals,
    each with its source in a comment.
  * Tolerance is exactly the rounding of the printed token
    (half a unit in its last printed decimal), or exact equality
    for integers that are counts/bps/dollars, not rounded floats.
  * The cadence table is seeded sampling.  The seeded path is NOT
    replicated here (that would copy the producer).  Its three
    output columns -- recentres/day, mean deviation, % time past
    25 bp -- are therefore NOT independently re-derivable and are
    locked only by: exact policy bounds (max-age floors, the
    sampled-deviation caps the trigger/hard-override impose, the
    minimum-interval cap on time past the trigger), integer-count
    consistency (events and steps are integers over 30 days /
    8,640 steps), closed-form Brownian sanity bands (barrier
    hitting rate, triangular occupation mean), and the table's
    own orderings.  Those 27 numbers are counted as "sampled",
    never as re-derived.  The keeper section's 15%-vol row is
    built from the sampled ratio, so it is counted "relational":
    checked against the range the printed cadence columns allow,
    and its bucket-per-event against the printed event count.
  * EXPECTED_COUNTS pins, per section, how many printed numbers
    were validated in each class (echoed inputs locked to their
    published literal / re-derived / relational / sampled), so a
    section silently losing or gaining a number fails.  Section
    numbers in headers (11, 12, 3.3, ...) are not counted; the
    headers themselves are locked verbatim.

Real defects found here were isolated in named expected-failure
tests and fixed on 2026-12-17, converted to the passing
regressions at the bottom at full strength: the keeper section
called US$ 35,000 "swap fees" although that is both fee stacks
(swap alone is US$ 25,000, and the decided carve is taken from
the LP slice of swap fees only), and its re-centring counts
mixed the council run (2.6/day -> 949/yr) with this run's table
(2.4/day), inflating the 15%-vol row.  The main keeper test now
re-derives the swap-fee base itself and pins both event counts
to the printed cadence table of the same run.

Honest limits: the cross-rate line can only prove internal
consistency (BTC/EUR is defined from EUR/USD, so the "check" is
a tautology about the oracle, not evidence); settlement rows
cover only moves at or above -50% (below that the residual would
go negative and no printed row exercises a floor); GBM cadence
sanity bands are order-of-magnitude theory, not proof of the
sampled digits; scenario inputs (vols, TVL, flow, depegs) are
assumptions, validated as echoed correctly, not as true.
"""
import math
import re
import subprocess
import sys
import unittest
from collections import Counter
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

HEADERS = [
    "== Phase 1 prototype vaults: US$ 100 SATUSD + EUR 100 SATEUR ==",
    "== AMM re-centring cadence (DECISIONS.md section 11) ==",
    "== In-kind insurance balance (DECISIONS.md section 12) ==",
    "== Unallocated-half LP attribution (DECISIONS.md section 13) ==",
    "== Re-centring keeper pay (DECISIONS.md section 14) ==",
]
SECTIONS = ["phase1", "cadence", "insurance", "lp", "keeper"]

# Printed numbers validated per section, by class.  See docstring.
EXPECTED_COUNTS = {
    "phase1":    {"inputs": 22, "rederived": 80,
                  "relational": 0, "sampled": 0},
    "cadence":   {"inputs": 33, "rederived": 1,
                  "relational": 0, "sampled": 27},
    "insurance": {"inputs": 19, "rederived": 31,
                  "relational": 0, "sampled": 0},
    "lp":        {"inputs": 5, "rederived": 18,
                  "relational": 0, "sampled": 0},
    "keeper":    {"inputs": 10, "rederived": 25,
                  "relational": 3, "sampled": 0},
}

# ---- published inputs, as literals ---------------------------------
# WHITEPAPER.md design base: BTC/USD 90,000, EUR/USD 1.08.
BTC_USD = F(90_000)
EUR_USD = F(108, 100)
BTC_EUR = BTC_USD / EUR_USD                    # 250,000/3
# PHASE1_PLAN.md WP2: mint US$ 100 / EUR 100, fallback 10/10,
# 10,000-sat fee budget per wallet; faucet denominations
# 10,000 sats, 1,000 sats, 0.00102 sBTC.
MINT = F(100)
FEE_BUDGET = F(1, 10_000)
# DECISIONS.md section 8 base scenario: TVL = supply US$ 1,000,000,
# 50x swap volume at a 5 bp swap fee (gross swap fees 2.50% of
# TVL), mint+redeem flow US$ 20,000,000/yr at 10 bp a leg, fee
# split LP/insurance/protocol 80/20/0, 50% of mint/redeem fees and
# 20% of the 3% stability fee to the fund, 5% fund target.
TVL = F(1_000_000)
SWAP_FEES_TRUE = TVL * F(250, 10_000)          # 25,000, swap only
FLOW = F(20_000_000)
LP_SHARE, INS_SHARE = F(80, 100), F(20, 100)


def _frac(token):
    return F(token.replace(",", "").replace("+", ""))


class OpsOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "simulate.py")],
            capture_output=True, text=True, timeout=300, cwd=ROOT)
        if proc.returncode != 0:
            raise AssertionError(
                f"simulate.py exited {proc.returncode}:\n{proc.stderr}")
        cls.lines = proc.stdout.splitlines()
        cls.text = {}
        starts = []
        for header in HEADERS:
            if cls.lines.count(header) != 1:
                raise AssertionError(f"header not unique: {header!r}")
            starts.append(cls.lines.index(header))
        if starts != sorted(starts):
            raise AssertionError("sections out of printed order")
        for name, start in zip(SECTIONS, starts):
            end = start + 1
            while end < len(cls.lines) and \
                    not cls.lines[end].startswith("== "):
                end += 1
            cls.text[name] = "\n".join(cls.lines[start:end])

    # -- counting check: tolerance = the token's print rounding ----
    def check(self, counts, cls_, token, expected, exact=False):
        counts[cls_] += 1
        got, expected = _frac(token), F(expected)
        if exact:
            self.assertEqual(got, expected, f"printed {token}")
            return
        decimals = len(token.split(".")[1]) if "." in token else 0
        tol = F(1, 2 * 10 ** decimals)
        self.assertLessEqual(
            abs(got - expected), tol,
            f"printed {token}, re-derived {float(expected)!r}")

    def finish(self, section, counts):
        got = {k: counts.get(k, 0)
               for k in ("inputs", "rederived", "relational", "sampled")}
        self.assertEqual(got, EXPECTED_COUNTS[section], section)

    def search(self, pattern, text):
        m = re.search(pattern, text, re.M)
        self.assertIsNotNone(m, f"line not found: {pattern}")
        return m

    # ==============================================================
    def test_headers_and_subheaders_exact(self):
        for exact in (
            "-- Prototype settlement rows (same percentages as "
            "section 3.3) --",
            "-- Manual roll at -30% (SATEUR, early-roll trigger) --",
            "-- Prototype funding (faucet math) --",
            "-- Cross-rate check (SATEUR/SATUSD must equal EUR/USD) --",
            "-- Scale invariance (US$ 10 / EUR 10 fallback scale) --",
            "Prototype rows match PHASE1_PLAN.md WP2 (SATUSD + "
            "SATEUR, single oracle, manual roll).",
        ):
            self.assertIn(exact, self.lines)
        self.assertRegex(
            self.text["cadence"],
            r"vol policy\s+recentres/day mean dev bp % time >25bp")
        self.assertRegex(
            self.text["insurance"],
            r"depeg\s+true cov\s+face over\s+haircut over\s+"
            r"assets/shortfall")
        for tail in (
            "Decided (section 12): in-kind counts zero toward "
            "coverage/target, no conversion; spent only in kind "
            "in the same currency.",
            "Decided (section 13): fee-per-share accumulator in "
            "sats at the mint/redeem event; snapshot-at-claim and "
            "collective-until-rollup rejected.",
            "Decided (section 14): LP pays via the pre-funded "
            "bucket; insurance slice, protocol reopen and unpaid "
            "cross-subsidy rejected.",
        ):
            self.assertIn(tail, "\n".join(self.lines))

    # ==============================================================
    def _settlement_row(self, counts, m, mint, p0):
        """One printed vault row, from the vault's own ledger.

        Both sides lock mint/p0, so the vault holds 2*mint/p0 and
        nothing else can be paid out.  The user is owed the mint
        in currency, i.e. mint/p1 BTC; the hedge provider takes
        the residual -- it, not the user, absorbs the move, at
        exactly twice the move in currency terms (for moves at or
        above -50%, where the residual is non-negative).
        """
        p0_t, p1_t, move_t, u_btc, u_ccy, h_btc, h_ccy, h_ret = \
            m.groups()
        move = _frac(move_t) / 100
        counts["inputs"] += 1                  # the scenario move
        p1 = p0 * (1 + move)
        total = 2 * mint / p0
        user = mint / p1
        hp = total - user
        self.assertGreaterEqual(hp, 0)
        self.assertEqual(user + hp, total)     # conservation
        for token, expected in (
                (p0_t, p0), (p1_t, p1), (u_btc, user),
                (u_ccy, mint), (h_btc, hp),
                (h_ccy, mint * (1 + 2 * move)),
                (h_ret, 200 * move)):
            self.check(counts, "rederived", token, expected)
        return user, hp

    def test_phase1_prototype_vaults(self):
        c, t = Counter(), self.text["phase1"]
        m = self.search(r"US\$ (\d+) SATUSD \+ EUR (\d+) SATEUR", t)
        for tok in m.groups():
            self.check(c, "inputs", tok, MINT, exact=True)

        sides = {}
        for label, p0 in (("SATUSD", BTC_USD), ("SATEUR", BTC_EUR)):
            m = self.search(
                rf"{label}: each side locks ([\d.]+) BTC, "
                rf"total ([\d.]+) BTC", t)
            sides[label] = MINT / p0
            self.check(c, "rederived", m.group(1), sides[label])
            self.check(c, "rederived", m.group(2), 2 * sides[label])

        row = (r"^{label}: P ([\d,]+\.\d+) -> ([\d,]+\.\d+) "
               r"\(([+-]\d+)%\) \| user ([\d.]+) BTC \((\d+) {ccy}\)"
               r" \| HP ([\d.]+) BTC \((\d+) {ccy}, ([+-][\d.]+)%\)$")
        moves_seen = []
        for label, ccy, p0 in (("SATUSD", "USD", BTC_USD),
                               ("SATEUR", "EUR", BTC_EUR)):
            rows = list(re.finditer(
                row.format(label=label, ccy=ccy), t, re.M))
            self.assertEqual(len(rows), 4, label)
            moves_seen.append([r.group(3) for r in rows])
            for r in rows:
                self._settlement_row(c, r, MINT, p0)
        # Same scenario grid for both currencies, incl. the -50%
        # wipe-out boundary and the +100% row.
        self.assertEqual(moves_seen[0], moves_seen[1])
        self.assertEqual(moves_seen[0], ["-10", "+10", "-50", "+100"])

        # Manual roll at -30%: the user's old payout is exactly a
        # new side at the new price (mint/p1 both ways), so only
        # the hedge provider must bring new money.
        m = self.search(r"Manual roll at (-\d+)%", t)
        self.check(c, "inputs", m.group(1), -30, exact=True)
        r = self.search(row.format(label="roll", ccy="EUR"), t)
        user_old, hp_old = self._settlement_row(c, r, MINT, BTC_EUR)
        p1 = BTC_EUR * F(70, 100)
        new_side = MINT / p1
        self.assertEqual(user_old, new_side)
        m = self.search(
            r"New vault at P ([\d,]+\.\d+): each side locks "
            r"([\d.]+) BTC; HP tops up ([\d.]+) BTC \(its ([\d.]+) "
            r"BTC from the old vault is not enough\)", t)
        for tok, exp in zip(m.groups(),
                            (p1, new_side, new_side - hp_old, hp_old)):
            self.check(c, "rederived", tok, exp)
        self.assertGreater(new_side - hp_old, 0)

        # Funding: one wallet carries one side of each vault, plus
        # its fee budget; both vaults are twice the collateral
        # (fee budgets are per wallet, not in the vaults).
        per_wallet = sides["SATUSD"] + sides["SATEUR"]
        m = self.search(
            r"Per wallet: ([\d.]+) BTC collateral \(\+ ([\d.]+) "
            r"fee budget = ([\d.]+) BTC\)", t)
        self.check(c, "rederived", m.group(1), per_wallet)
        self.check(c, "inputs", m.group(2), FEE_BUDGET, exact=True)
        self.check(c, "rederived", m.group(3), per_wallet + FEE_BUDGET)
        m = self.search(r"Both vaults, both sides: ([\d.]+) BTC", t)
        self.check(c, "rederived", m.group(1), 2 * per_wallet)
        m = self.search(
            r"Faucet requests per wallet: (\d+) at ([\d,]+) sats, "
            r"(\d+) at ([\d,]+) sats, (\d+) at ([\d.]+) sBTC "
            r"\([^)]*\)", t)
        need = per_wallet + FEE_BUDGET
        for req_t, denom_t, denom in (
                (m.group(1), m.group(2), F(10_000, 10 ** 8)),
                (m.group(3), m.group(4), F(1_000, 10 ** 8)),
                (m.group(5), m.group(6), F(102, 100_000))):
            # Requests are whole: the ceiling, and one fewer
            # request must genuinely fall short.
            n = math.ceil(need / denom)
            self.assertLess((n - 1) * denom, need)
            self.assertGreaterEqual(n * denom, need)
            self.check(c, "rederived", req_t, n, exact=True)
            self.check(c, "inputs", denom_t,
                       denom * 10 ** 8 if "," in denom_t else denom,
                       exact=True)

        # Cross-rate: internal consistency only (see docstring).
        m = self.search(
            r"\(BTC/USD\) / \(BTC/EUR\) = ([\d.]+) vs oracle "
            r"EUR/USD ([\d.]+)", t)
        self.check(c, "rederived", m.group(1), BTC_USD / BTC_EUR)
        self.check(c, "inputs", m.group(2), EUR_USD, exact=True)

        # Fallback scale: a tenth of the mint is a tenth of the
        # collateral, but the fee budget does not shrink.
        m = self.search(
            r"Scale invariance \(US\$ (\d+) / EUR (\d+) fallback", t)
        for tok in m.groups():
            self.check(c, "inputs", tok, 10, exact=True)
        m = self.search(
            r"US\$ (\d+) / EUR (\d+) per wallet: ([\d.]+) BTC "
            r"collateral, (\d+) requests at ([\d,]+) sats", t)
        self.check(c, "inputs", m.group(1), 10, exact=True)
        self.check(c, "inputs", m.group(2), 10, exact=True)
        self.check(c, "rederived", m.group(3), per_wallet / 10)
        self.check(c, "rederived", m.group(4),
                   math.ceil((per_wallet / 10 + FEE_BUDGET)
                             / F(10_000, 10 ** 8)), exact=True)
        self.check(c, "inputs", m.group(5), 10_000, exact=True)
        self.finish("phase1", c)

    # ==============================================================
    # DECISIONS.md section 11 policies.  Decided: 25 bp soft
    # trigger, 37.5 bp hard override (due at once, ignoring the
    # interval), 24 h max age, 30 min minimum interval.
    # Alternatives: 15 or 50 bp trigger, 4 h max age, neither
    # override nor interval.  5-minute steps, 30 days.
    POLICIES = {
        "decided": dict(trigger=25.0, max_age_h=24, hard=37.5,
                        min_interval_min=30),
        "alt15": dict(trigger=15.0, max_age_h=4, hard=None,
                      min_interval_min=0),
        "alt50": dict(trigger=50.0, max_age_h=4, hard=None,
                      min_interval_min=0),
    }
    DAYS, STEP_MIN = 30, 5
    STEPS = DAYS * 24 * 60 // STEP_MIN         # 8,640

    def _cadence_rows(self):
        rows = {}
        pat = (r"^\s+(\d+)% (decided|alt) (\d+)bp/(\d+)h\s+"
               r"([\d.]+)\s+([\d.]+)\s+([\d.]+)%$")
        for m in re.finditer(pat, self.text["cadence"], re.M):
            vol, kind = int(m.group(1)), m.group(2)
            trig, age = int(m.group(3)), int(m.group(4))
            key = "decided" if kind == "decided" else f"alt{trig}"
            rows[(vol, key)] = dict(
                tokens=m.groups(), trigger=trig, max_age_h=age,
                per_day=float(m.group(5)), mean=float(m.group(6)),
                pct_over=float(m.group(7)))
        return rows

    def test_cadence_sampled_columns_bounds_only(self):
        """Sampled columns, locked by bounds/theory -- not digits.

        NOT independently re-derivable, exactly: recentres/day,
        mean dev bp and % time >25bp, all nine rows (27 numbers).
        Reproducing them would mean re-running the producer's
        seeded path.  What is exact is what the policy forbids.
        """
        c, t = Counter(), self.text["cadence"]
        m = self.search(
            r"GBM, no jumps, (\d+)-min steps, (\d+) days, seed "
            r"(\d+); deviation sampled after judging", t)
        for tok, exp in zip(m.groups(), (5, 30, 20261216)):
            self.check(c, "inputs", tok, exp, exact=True)
        m = self.search(r"% time >(\d+)bp", t)
        self.check(c, "inputs", m.group(1), 25, exact=True)

        rows = self._cadence_rows()
        self.assertEqual(sorted(rows), sorted(
            (v, p) for v in (5, 8, 15) for p in self.POLICIES))
        for (vol, name), r in sorted(rows.items()):
            pol = self.POLICIES[name]
            self.check(c, "inputs", r["tokens"][0], vol, exact=True)
            self.check(c, "inputs", r["tokens"][2],
                       int(pol["trigger"]), exact=True)
            self.check(c, "inputs", r["tokens"][3],
                       pol["max_age_h"], exact=True)
            c["sampled"] += 3       # per_day, mean, pct_over

            # Integer consistency: events over 30 days, steps over
            # 8,640 -- the printed rounding must be reachable.
            events = [n for n in range(self.STEPS + 1)
                      if abs(n / self.DAYS - r["per_day"]) <= 0.05 + 1e-9]
            self.assertTrue(events, (vol, name, "events"))
            self.assertTrue(
                any(abs(k / self.STEPS * 100 - r["pct_over"])
                    <= 0.005 + 1e-9 for k in range(self.STEPS + 1)),
                (vol, name, "steps"))

            # Max-age floor: no gap may exceed the max age, so at
            # least 24/max_age events a day (1 decided, 6 alts),
            # up to the printed rounding.  Ceiling: one event a
            # step at most -- the hard override bypasses the
            # minimum interval, so 48/day is NOT a decided cap.
            floor_day = 24 / pol["max_age_h"]
            self.assertGreaterEqual(r["per_day"] + 0.05, floor_day)
            self.assertLessEqual(r["per_day"], 24 * 60 / self.STEP_MIN)
            self.assertGreaterEqual(max(events),
                                    floor_day * self.DAYS)

            # Sampled-deviation cap (deviation is sampled after
            # judging): an alternative either re-centred (0) or
            # was under its trigger; the decided policy can sit
            # past 25 bp only while the interval blocks it, and
            # never at/above the 37.5 bp hard override.
            cap = pol["hard"] or pol["trigger"]
            self.assertLess(r["mean"] - 0.05, cap)
            self.assertGreater(r["mean"], 0)
            if name == "alt15":
                # Under 15 bp always, so time past 25 bp is
                # exactly zero (one step would print 0.01%).
                self.assertEqual(r["pct_over"], 0.0)
            if name == "decided":
                # Only the 5 steps inside the 30-minute interval
                # after an event can be past the trigger.
                blocked = pol["min_interval_min"] // self.STEP_MIN - 1
                self.assertLessEqual(
                    r["pct_over"],
                    blocked * max(events) / self.STEPS * 100 + 0.005)

            # Closed-form sanity (labelled: theory, not the path).
            # Brownian log-price, annual vol s, barrier b: mean
            # hitting time b^2/s^2 years, so (s/b)^2 events a
            # year before the max-age floor; discrete 5-minute
            # watching and the interval only slow it.  A factor
            # band catches a units/vol error, nothing finer.
            s, b = vol / 100, pol["trigger"] / 10_000
            theory = max(floor_day, (s / b) ** 2 / 365)
            self.assertTrue(0.55 <= r["per_day"] / theory <= 1.65,
                            (vol, name, r["per_day"], theory))
            if name in ("decided", "alt15"):
                # Occupation of Brownian motion killed at +-b and
                # restarted at 0 is triangular: mean |x| = b/3.
                self.assertTrue(
                    0.65 <= r["mean"] / (pol["trigger"] / 3) <= 1.35,
                    (vol, name, r["mean"]))
            else:
                # 4 h max age truncates the triangle well below
                # b/3 at these vols; time past half the barrier
                # is under the untruncated (1-25/50)^2 = 25%,
                # with sampling margin.
                self.assertLess(r["mean"], pol["trigger"] / 3 + 2)
                self.assertLessEqual(r["pct_over"], 35.0)

        # The table's own orderings (empirical relations between
        # printed columns, not theorems: resets mean event counts
        # need not be monotone in vol for every path, and the
        # decided mean deviation in fact is not -- not asserted).
        for name in self.POLICIES:
            seq = [rows[(v, name)] for v in (5, 8, 15)]
            self.assertEqual([r["per_day"] for r in seq],
                             sorted(r["per_day"] for r in seq))
            self.assertEqual([r["pct_over"] for r in seq],
                             sorted(r["pct_over"] for r in seq))
        for name in ("alt15", "alt50"):
            seq = [rows[(v, name)]["mean"] for v in (5, 8, 15)]
            self.assertEqual(seq, sorted(seq))
        for v in (5, 8, 15):
            self.assertGreater(rows[(v, "alt15")]["per_day"],
                               rows[(v, "alt50")]["per_day"])
            self.assertLess(rows[(v, "alt15")]["mean"],
                            rows[(v, "alt50")]["mean"])
            self.assertLess(rows[(v, "decided")]["pct_over"],
                            rows[(v, "alt50")]["pct_over"])
        # The decision's point, in the printed numbers: at calm
        # vols the decided policy beats the 4 h floor outright.
        for v in (5, 8):
            self.assertLess(rows[(v, "decided")]["per_day"], 6.0)

        m = self.search(
            r"Decided cadence: centre held at the (\d+) bp trigger "
            r"without the (\d+) h max-age floor of (\d+) "
            r"recentres/day\.", t)
        self.check(c, "inputs", m.group(1), 25, exact=True)
        self.check(c, "inputs", m.group(2), 4, exact=True)
        self.check(c, "rederived", m.group(3), F(24, 4), exact=True)
        self.finish("cadence", c)

    # ==============================================================
    def test_in_kind_insurance_balance(self):
        # DECISIONS.md section 12 scenario: supply 1,000,000,000
        # cents, sats fund 300 bp, in-kind face 200 bp, 500 bp
        # target.  The sats do not depeg with the token; the
        # in-kind cents do, cent for cent.
        c, t = Counter(), self.text["insurance"]
        fund, face, target = F(300), F(200), F(500)
        m = self.search(
            r"supply ([\d,]+) cents, sats fund (\d+) bps, in-kind "
            r"face (\d+) bps, face sum (\d+) bps, (\d+)% haircut "
            r"sum (\d+) bps, target (\d+) bps", t)
        self.check(c, "inputs", m.group(1), 10 ** 9, exact=True)
        self.check(c, "inputs", m.group(2), fund, exact=True)
        self.check(c, "inputs", m.group(3), face, exact=True)
        self.check(c, "rederived", m.group(4), fund + face, exact=True)
        self.check(c, "inputs", m.group(5), 50, exact=True)
        self.check(c, "rederived", m.group(6), fund + face / 2,
                   exact=True)
        self.check(c, "inputs", m.group(7), target, exact=True)
        # Counting face declares the target exactly met: the trap.
        self.assertEqual(fund + face, target)

        rows = list(re.finditer(
            r"^\s+(\d+)%\s+(\d+)b\s+(-?\d+)b\s+(-?\d+)b\s+"
            r"([\d.]+)%$", t, re.M))
        self.assertEqual([r.group(1) for r in rows],
                         ["5", "10", "25", "50", "90"])
        for r in rows:
            d = _frac(r.group(1))
            c["inputs"] += 1
            true = fund + face * (100 - d) / 100
            shortfall = d * 100        # bp of supply gone
            self.check(c, "rederived", r.group(2), true, exact=True)
            self.check(c, "rederived", r.group(3),
                       fund + face - true, exact=True)
            # A 50% haircut overstates only past a 50% depeg and
            # understates before it: the sign must flip there.
            self.check(c, "rederived", r.group(4),
                       fund + face / 2 - true, exact=True)
            self.check(c, "rederived", r.group(5),
                       100 * true / shortfall)
            self.assertLess(true, target)

        m = self.search(
            r"conversion-at-face excess extracted, bps of supply: "
            r"\{(\d+): (\d+), (\d+): (\d+), (\d+): (\d+)\}", t)
        for i in (1, 3, 5):
            d = _frac(m.group(i))
            c["inputs"] += 1
            # Paid face for cents worth (100-d)%: the collateral
            # makes up the depegged part of the face.
            self.check(c, "rederived", m.group(i + 1), face * d / 100,
                       exact=True)

        m = self.search(
            r"caller price -(\d+)%/-(\d+)%: sats credited "
            r"\+([\d.]+)%/\+([\d.]+)%", t)
        for in_t, out_t in ((m.group(1), m.group(3)),
                            (m.group(2), m.group(4))):
            e = _frac(in_t) / 100
            c["inputs"] += 1
            # Cents divided by a price understated by e credits
            # 1/(1-e) times the sats -- more than e, always.
            self.check(c, "rederived", out_t, (1 / (1 - e) - 1) * 100)
            self.assertGreater(1 / (1 - e) - 1, e)

        m = self.search(
            r"counting face at inflow (\d+)/(\d+)/(\d+)/(\d+) "
            r"bps/yr: \[([\d.]+), ([\d.]+), ([\d.]+), ([\d.]+)\]", t)
        for i in range(4):
            inflow = _frac(m.group(i + 1))
            c["inputs"] += 1
            self.check(c, "rederived", m.group(i + 5), face / inflow)
        self.finish("insurance", c)

    # ==============================================================
    def test_unallocated_half_lp_attribution(self):
        # DECISIONS.md sections 8/13: a mint/redeem leg pays 10 bp;
        # half is allocated, the unallocated 5 bp splits 80/20, so
        # the LP slice is 4 bp of notional and insurance 1 bp.
        c, t = Counter(), self.text["lp"]
        leg_bp = F(10)
        lp_bp = leg_bp / 2 * LP_SHARE                  # 4
        ins_bp = leg_bp / 2 * INS_SHARE                # 1
        self.assertEqual(leg_bp / 2 + lp_bp + ins_bp, leg_bp)
        slice_usd = FLOW * lp_bp / 10_000              # 8,000
        swap_lp_bp = F(200)    # section 13: 2.00% swap-fee LP APR

        m = self.search(
            r"TVL \$([\d,]+), mint\+redeem flow \$([\d,]+)/yr, LP "
            r"slice (\d+) bp = \$([\d,]+)/yr = (\d+) bp APR; swap "
            r"LP APR (\d+) bp, total (\d+) bp attributed vs (\d+) "
            r"bp collective-until-rollup", t)
        self.check(c, "inputs", m.group(1), TVL, exact=True)
        self.check(c, "inputs", m.group(2), FLOW, exact=True)
        self.check(c, "rederived", m.group(3), lp_bp, exact=True)
        self.check(c, "rederived", m.group(4), slice_usd, exact=True)
        apr_bp = slice_usd / TVL * 10_000              # 80
        self.check(c, "rederived", m.group(5), apr_bp, exact=True)
        self.check(c, "inputs", m.group(6), swap_lp_bp, exact=True)
        self.check(c, "rederived", m.group(7), swap_lp_bp + apr_bp,
                   exact=True)
        self.check(c, "rederived", m.group(8), swap_lp_bp, exact=True)
        # Cross-check the echoed swap APR against section 8: 80%
        # of gross swap fees of 2.50% of TVL is 2.00% of TVL.
        self.assertEqual(SWAP_FEES_TRUE * LP_SHARE / TVL * 10_000,
                         swap_lp_bp)

        # Snapshot: shares at the claim instant are the only
        # ledger, so a 9x flash deposit owns 9/10 of a year it
        # never carried; incumbents get the rest, the exited LP
        # (no shares at the snapshot) exactly nothing.
        m = self.search(
            r"snapshot claim: flash \$([\d,]+) \((\d+)x pool\) "
            r"captures \$([\d,]+) \((\d+)%\) of the \$([\d,]+) "
            r"accumulated; incumbents \$([\d,]+), exited LP \$(\d+)",
            t)
        multiple = _frac(m.group(2))
        c["inputs"] += 1
        flash = multiple * TVL
        capture = slice_usd * flash / (TVL + flash)
        self.check(c, "rederived", m.group(1), flash, exact=True)
        self.check(c, "rederived", m.group(3), capture, exact=True)
        self.check(c, "rederived", m.group(4),
                   100 * flash / (TVL + flash), exact=True)
        self.check(c, "rederived", m.group(5), slice_usd, exact=True)
        self.check(c, "rederived", m.group(6), slice_usd - capture,
                   exact=True)
        self.check(c, "rederived", m.group(7), 0, exact=True)
        self.assertEqual(capture + (slice_usd - capture), slice_usd)

        # Accumulator, modelled from its ledger here (the script
        # only prints the result): index = accrued per share; a
        # late deposit is charged debt at the current index, so
        # claimable-from-the-past is identically zero for any
        # deposit size, and incumbents keep the whole slice.
        index = slice_usd / TVL
        late_claimable = flash * index - flash * index
        m = self.search(
            r"accumulator: late/flash deposit claimable from past "
            r"flow \$(\d+), incumbents keep \$([\d,]+);", t)
        self.check(c, "rederived", m.group(1), late_claimable,
                   exact=True)
        self.check(c, "rederived", m.group(2),
                   slice_usd - late_claimable, exact=True)

        # Wash round trip: two legs pay 20 bp; at most the LP
        # slice of each leg comes back, and only to a sole LP.
        # The other 12 bp is allocated half (10) + insurance (2):
        # somebody else is paid, so the wash cannot break even.
        m = self.search(
            r"wash round trip \$([\d,]+): fees (\d+) bp = "
            r"\$([\d,]+), max LP recapture (\d+) bp = \$([\d,]+) "
            r"\(sole LP\), net \$(-[\d,]+)", t)
        notional = _frac(m.group(1))
        self.check(c, "inputs", m.group(1), 1_000_000, exact=True)
        fees_bp, recap_bp = 2 * leg_bp, 2 * lp_bp
        self.assertEqual(fees_bp - recap_bp,
                         2 * (leg_bp / 2 + ins_bp))
        self.check(c, "rederived", m.group(2), fees_bp, exact=True)
        self.check(c, "rederived", m.group(3),
                   notional * fees_bp / 10_000, exact=True)
        self.check(c, "rederived", m.group(4), recap_bp, exact=True)
        self.check(c, "rederived", m.group(5),
                   notional * recap_bp / 10_000, exact=True)
        self.check(c, "rederived", m.group(6),
                   notional * (recap_bp - fees_bp) / 10_000,
                   exact=True)
        self.finish("lp", c)

    # ==============================================================
    def _keeper_printed(self):
        t = self.text["keeper"]
        head = self.search(
            r"TVL \$([\d,]+), swap fees \$([\d,]+)/yr: LP slice "
            r"\$([\d,]+) \(([\d.]+)% APR\), insurance \$([\d,]+), "
            r"protocol \$(\d+)", t)
        events = self.search(
            r"recentres (\d+)/yr at (\d+)% vol: bucket "
            r"\$([\d.]+)/recentre, bounty cap \$([\d.]+),", t)
        vol15 = self.search(
            r"(\d+)% vol: ([\d,]+)/yr recentres, bucket "
            r"\$([\d.]+)/recentre", t)
        return head, events, vol15

    def test_keeper_pay_arithmetic(self):
        """Keeper ledger from first principles (B9 correction).

        The fee base is re-derived, not echoed: gross swap fees
        are 2.50% of TVL = US$ 25,000, the carve comes out of
        the LP slice of that stack alone, insurance and protocol
        untouched, and both re-centring counts must be the
        printed cadence table's own counts annualised.
        """
        c, t = Counter(), self.text["keeper"]
        head, ev, vol15 = self._keeper_printed()
        fees = _frac(head.group(2))
        self.check(c, "inputs", head.group(1), TVL, exact=True)
        self.check(c, "rederived", head.group(2), SWAP_FEES_TRUE,
                   exact=True)
        lp, ins = fees * LP_SHARE, fees * INS_SHARE
        self.check(c, "rederived", head.group(3), lp, exact=True)
        self.check(c, "rederived", head.group(4), lp / TVL * 100)
        self.check(c, "rederived", head.group(5), ins, exact=True)
        self.check(c, "rederived", head.group(6), fees - lp - ins,
                   exact=True)

        # Fund timeline, re-derived from section 8 income, not
        # echoed: 50% of mint/redeem fees (US$ 20M x 10 bp) +
        # 20% of the 3% stability fee on supply (= TVL) + the
        # 20% insurance split of both stacks (swap 25,000 +
        # unallocated half 10,000), against a 5% target.
        mint_redeem_fees = FLOW * F(10, 10_000)        # 20,000
        income = (mint_redeem_fees / 2
                  + F(20, 100) * F(3, 100) * TVL
                  + INS_SHARE * (SWAP_FEES_TRUE + mint_redeem_fees / 2))
        timeline = F(5, 100) * TVL / income            # 50,000/23,000

        m = self.search(
            r"carve (\d+)% of LP slice = (\d+)% of fees = bucket "
            r"\$([\d,]+)/yr; LP net \$([\d,]+) = ([\d.]+)% APR; "
            r"insurance timeline unchanged ([\d.]+)y", t)
        carve = _frac(m.group(1)) / 100
        self.check(c, "inputs", m.group(1), 5, exact=True)
        bucket = lp * carve
        self.check(c, "rederived", m.group(2), bucket / fees * 100,
                   exact=True)
        self.check(c, "rederived", m.group(3), bucket, exact=True)
        self.check(c, "rederived", m.group(4), lp - bucket, exact=True)
        self.check(c, "rederived", m.group(5), (lp - bucket) / TVL * 100)
        self.check(c, "rederived", m.group(6), timeline)
        # Conservation: LP net + bucket + insurance = all fees.
        self.assertEqual((lp - bucket) + bucket + ins, fees)

        n = _frac(ev.group(1))
        # Sampled, so relational: the count must be an
        # annualisation the printed 8%-vol cadence column
        # allows (integer events over 30 days, x 365/30).
        c["relational"] += 1
        per_day_8 = self._cadence_rows()[(8, "decided")]["per_day"]
        allowed_8 = [round(k * 365 / 30) for k in range(self.STEPS + 1)
                     if abs(k / self.DAYS - per_day_8) <= 0.05 + 1e-9]
        self.assertIn(int(n), allowed_8,
                      f"8% count {n} not from the printed table")
        self.check(c, "inputs", ev.group(2), 8, exact=True)
        self.check(c, "rederived", ev.group(3), bucket / n)
        self.check(c, "inputs", ev.group(4), F(2), exact=True)
        self.assertLess(bucket / n, 2)     # cap does not bind here

        rows = list(re.finditer(
            r"keeper cost \$([\d.]+)/recentre = \$([\d,]+\.\d+)/yr: "
            r"(covered|NOT covered) by bucket \$([\d,]+); "
            r"([\d.]+)% of swap fees, ([\d.]+)% of the insurance "
            r"slice", t))
        self.assertEqual([r.group(1) for r in rows],
                         ["0.10", "1.00", "5.00"])
        for r in rows:
            cost = _frac(r.group(1))
            c["inputs"] += 1
            annual = cost * n              # events x cost/event
            self.check(c, "rederived", r.group(2), annual)
            self.assertEqual(r.group(3),
                             "covered" if annual <= bucket
                             else "NOT covered")
            self.check(c, "rederived", r.group(4), bucket, exact=True)
            self.check(c, "rederived", r.group(5), annual / fees * 100)
            self.check(c, "rederived", r.group(6), annual / ins * 100)

        # 15%-vol row: relational only, and now direct -- the
        # same run's own integer event count behind the printed
        # 7.8/day, annualised x 365/30, never another run's
        # count scaled by a ratio.
        self.check(c, "inputs", vol15.group(1), 15, exact=True)
        rows_c = self._cadence_rows()
        per_day_15 = rows_c[(15, "decided")]["per_day"]
        allowed_15 = [round(k * 365 / 30)
                      for k in range(self.STEPS + 1)
                      if abs(k / self.DAYS - per_day_15) <= 0.05 + 1e-9]
        printed_n15 = _frac(vol15.group(2))
        c["relational"] += 1
        self.assertIn(int(printed_n15), allowed_15,
                      f"15% count {printed_n15} not an annualisation "
                      f"of the printed cadence table")
        self.check(c, "relational", vol15.group(3),
                   bucket / printed_n15)

        # Launch scale: fees scale with TVL, frequency does not.
        m = self.search(
            r"US\$ (\d+)k TVL: fees \$([\d,]+)/yr, bucket "
            r"\$([\d,]+)/yr for (\d+) recentres", t)
        self.check(c, "inputs", m.group(1), 10, exact=True)
        small_fees = fees * F(10_000) / TVL
        self.check(c, "rederived", m.group(2), small_fees, exact=True)
        self.check(c, "rederived", m.group(3),
                   small_fees * LP_SHARE * carve, exact=True)
        self.check(c, "inputs", m.group(4), n, exact=True)
        self.assertLess(small_fees * LP_SHARE * carve / n, F(2, 100))
        self.finish("keeper", c)

    # ==============================================================
    # Fixed defects: regressions, assertions at full strength.
    # ==============================================================
    def test_regression_keeper_swap_fees_include_mint_redeem_stack(self):
        """Was: printed "swap fees $35,000/yr", both fee stacks.

        Section 8: gross swap fees are 2.50% of TVL = US$ 25,000
        (the LP section printed just above agrees: 80% of swap =
        200 bp APR = US$ 20,000).  US$ 35,000 = 25,000 swap +
        10,000 unallocated mint/redeem half ("across both
        stacks", section 8).  But section 14 carves the bucket
        from "the LP slice of swap fees" only, so the printed
        bucket US$ 1,400 overstated the swap-only US$ 1,000 by
        40% (LP slice 28,000 vs 20,000 swap; insurance 7,000 vs
        5,000 swap; US$ 10k-TVL bucket $14 vs $10).  Fixed
        2026-12-17 by using the swap stack and keeping the
        decided 5% carve -- no measured keeper cost justifies
        raising the parameter to restore a mistaken dollar
        figure (DECISIONS.md section 14 amendment); the
        downstream section 16/17 numbers moved with it.
        """
        head, _, _ = self._keeper_printed()
        self.assertEqual(
            _frac(head.group(2)), SWAP_FEES_TRUE,
            "printed swap fees include the unallocated "
            "mint/redeem half")

    def test_regression_keeper_recentres_mix_two_cadence_runs(self):
        """Was: 949/yr and 3,042/yr, neither from the table above.

        949 = 2.6/day x 365, the council run recorded in
        DECISIONS.md section 11; the cadence table printed in
        this same run says 2.4/day at 8% vol (864-888/yr allowing
        for rounding) and 7.8/day at 15% (about 2,847/yr).  The
        15% row scales the council 949 by this run's ratio,
        landing on 3,042 -- a count neither run produced
        (council: 7.6 x 365 = 2,774; this run: 2,847).  Fixed
        2026-12-17: both counts are this run's own cadence
        table annualised (888/yr and 2,847/yr), and this test
        pins them to the range the printed table allows.
        """
        _, ev, vol15 = self._keeper_printed()
        rows = self._cadence_rows()
        problems = []
        for vol, printed in ((8, _frac(ev.group(1))),
                             (15, _frac(vol15.group(2)))):
            per_day = rows[(vol, "decided")]["per_day"]
            lo = (per_day - 0.05) * 365
            hi = (per_day + 0.05) * 365
            if not lo <= float(printed) <= hi:
                problems.append(
                    f"{vol}% vol: printed {printed}/yr, table "
                    f"{per_day}/day allows {lo:.0f}-{hi:.0f}/yr")
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
