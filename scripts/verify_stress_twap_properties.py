#!/usr/bin/env python3
"""Exhaustive property verification of the SFD stress-TWAP
selection: exact 20% boundaries, exact TWAP arithmetic,
fail-closed coverage, adversarial input types and selection
integrity.

Phase 3 preparation (ROADMAP.md: formal verification), done
locally ahead of that phase and mirroring
scripts/verify_policy_properties.py and its predecessors. This
is property verification over broad deterministic grids -- it
is NOT a formal proof and NOT an independent audit; both
Phase 3 audits and any mainnet step remain future and
owner-gated.

The subject is prototype/oracle/stress_twap.py (DECISIONS.md
section 3): the attested BTC/USD price is the plain 1-hour
TWAP normally and the TWAP of the last 15 minutes when the
within-hour spot move strictly exceeds 20% (exactly +/-20%
never fires, one cent past does); the circuit breaker reads
hour-over-hour plain 1-hour TWAPs only, independent of the
shortening; a stress hour without last-15-minute data refuses
(StressWindowDataMissing), never falls back; the amm_rate
purpose attests the latest fully covered 5-minute TWAP on the
per-minute grid.

The specification (DECISIONS.md section 3, whitepaper section
5 and the module docstring) is the oracle, never the module
reimplemented as its own oracle:

- Trigger boundaries are judged against exact rationals
  (|value - reference| / reference > 1/5) over tiny prices
  (1..300 cents), odd cents where 20% is not integral,
  plausible BTC prices and huge ints, at both boundaries
  +/-2 cents, plus explicit exactly-+/-20% / one-cent-past
  cases and monotonicity sweeps.
- The sample TWAP is judged against an exact trapezoid
  computed here by clipping every sample segment to the
  window (a different construction from any point-list
  trapezoid), rounded with the module's stated rule, round()
  -- half-even -- applied to the exact rational. Flat,
  linear, pseudo-random and irregularly spaced series,
  interpolated window bounds, exact half-cent sweeps at
  plausible prices, and flat series at 1 cent, 10**18+1 and
  10**400 cents. The Phase 1 float construction
  (oracle.twap) is cross-checked to agree within one cent at
  ordinary prices, which pins the geometry without making
  float noise the judge.
- Stress x breaker independence as a full matrix in both
  directions, gap/coverage edges (60s against 61s, inside
  the last 15 minutes against earlier, stress against
  normal, a gap straddling the stress bound, missing
  boundaries, off-window samples wild and malformed), and
  the 5-minute window against a brute-force grid search and
  against oracle.latest_full_window on bounded series.
- Adversarial malformed input at every parameter position
  and every container level: equal-valued type flips
  (float/Decimal/Fraction/int-subclass), bool, strings,
  dicts and sets as series or as pairs, generators (valid,
  empty, and one that raises), non-iterables, objects whose
  __repr__/__eq__ raises, huge strings, ints with 5,000
  digits. Every one must refuse whole with the module's own
  error (ValueError, or StressWindowDataMissing exactly
  where the spec names it) and a bounded message.
- Selection integrity: a selection is a spec-shaped value.
  Forged or type-flipped direct construction (stress with
  the 3600s window, a stress attested price that is not the
  quarter-hour TWAP, a normal one that is not the hour TWAP,
  stress without the quarter TWAP, an amm_rate window off
  the minute grid or not 300s) must refuse; genuine
  selections are frozen, hashable, equal by value, survive
  an asdict round trip, and repr stays bounded at huge
  prices. Purity: inputs unmutated, determinism, a malformed
  call changes nothing.

Defects found by this verification and fixed in
stress_twap.py, each with regression tests:

(1) The sample TWAPs went through float dollars (cents / 100,
oracle.twap, * 100, round()), so at an exact half cent --
reachable at ordinary BTC prices with a 30-cent move in one
minute sample -- float noise, not the stated round() rule,
picked the attested cent: 217 of 1,325 hour, 140 of 1,060
quarter-hour and 92 of 1,060 amm_rate half-cent cases at
$50,000-$150,000 landed one cent from the exact half-even
value, a flat 10**18+1 cents lost its cent, and 10**400
cents leaked OverflowError. Two honest implementations
could attest different prices for the same hour. The
trapezoid geometry is unchanged; the arithmetic is now exact
(fractions.Fraction) with round() on the exact rational.
Honest note: Phase 1 (oracle.build_round) still rounds a
float, so a Phase 1 and a Phase 2 reading of one exact
half-cent hour can differ by one cent; that is recorded
here, not fixed in oracle.py by this slice.

(2) select_amm_rate iterated the series twice, so a valid
generator was consumed by validation and then refused as
having no fully covered window; and its window search
(oracle.latest_full_window) steps 60s at a time across the
whole span, so two samples ten years apart took 10.0s of
CPU and a wider span effectively hangs. The series is
materialized once and the latest full window is found from
the grid timestamps actually present (judged equivalent to
oracle.latest_full_window on bounded series below). The
span-linear search remains in oracle.py for its own callers;
recorded as a finding, not fixed here.

(3) Malformed series leaked foreign exceptions or were
accepted in disguise: a non-iterable leaked TypeError, a
hostile __repr__/__iter__ leaked RuntimeError, a 5,000-digit
timestamp leaked the int-to-string digit-limit ValueError
with a foreign message, a 100,000-character sample built an
unbounded message, and dicts unpacked by key -- a dict
series and dict "pairs" attested a price. Int subclasses
passed as prices and timestamps. Series, pairs and scalars
are now strict, messages bounded and failure-proof.

(4) The selection dataclasses accepted any field values, so
a forged selection (stress=True with the 3600s window and
no quarter TWAP, an amm_rate price of -5 over a backwards
window) travelled as if selected -- and attestation_v2
takes a selection's price and window as signed facts.
Construction now validates the spec shape and refuses with
ValueError, and repr is bounded so a huge-but-valid price
cannot crash a log line (it raised the digit-limit
ValueError before).

Spec-correct behaviour documented, not "fixed": a gap
straddling the stress bound with at most 60s uncovered
inside the last 15 minutes refuses as a plain hour-gap
ValueError, not StressWindowDataMissing (the hour TWAP is
unattestable either way; nothing falls back); off-grid
samples inside an amm_rate window do not enter its TWAP (the
window is the per-minute grid by definition); a TWAP outside
the start/end range is legitimate; inputs are not
cross-checked against each other in the precomputed path.

Honest scope: the module is pure and its inputs are caller
assertions -- sample authenticity, source medians, keeper
cadence and pay, FROST wiring and the whitepaper section 5
policy the breaker flag triggers are outside it. The
selection shape cannot re-derive stress/breaker (the
boundary spots and previous TWAP are not carried), so a
shape-valid selection can still lie about its hour; the
validator's own readings remain the guard. At the time of
this slice, test and verifier fixtures outside the oracle
package still forged an amm_rate selection by replacing an
hourly selection's window with 300 (test_bound_amm,
test_bound_amm_lp, test_router, test_recentre_keeper,
test_pool_params, the composed/attribution tests,
verify_bound_amm_properties, verify_router_properties);
those files were owned by concurrent fronts, so this slice
migrates only test_attestation_v2 to the real selector and
the integrating round must migrate the rest the same way
before the suite is green. attestation_v2.build_round_v2
also does not check a selection's own twap_end against the
twap_end it is handed; recorded, not fixed here. Signet/test
design only: no mainnet, no token, no real funds.

Usage: python3 scripts/verify_stress_twap_properties.py
Exit 0 iff every property holds; nonzero with a
counterexample otherwise. Standard library only,
deterministic, offline.
"""

import dataclasses
import signal
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import oracle  # noqa: E402
import stress_twap as st  # noqa: E402

# Specification literals, by hand from DECISIONS.md section 3
# and whitepaper section 5.
SPEC_NORMAL = 3600
SPEC_STRESS = 900
SPEC_AMM = 300
SPEC_MAX_GAP = 60
SPEC_TRIGGER = Fraction(1, 5)
MAX_MESSAGE_LEN = 220
MAX_REPR_LEN = 400
BASE = 9_000_000  # $90,000 in cents, the design base


class Results:
    def __init__(self):
        self.counts = {}
        self.failures = []

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok:
            self.failures.append((name, counterexample))

    def refuses(self, name, fn, exc=ValueError, where="", contains=None):
        """fn must raise exactly exc, with a bounded message
        (and, where named, the module's own wording -- a foreign
        ValueError of the right type is still a leak)."""
        try:
            value = fn()
        except Exception as err:  # noqa: BLE001 - judging leaks
            self.check(name, type(err) is exc,
                       f"{where}: leaked {type(err).__name__}: "
                       f"{str(err)[:120]}")
            self.check(name, len(str(err)) <= MAX_MESSAGE_LEN,
                       f"{where}: message of {len(str(err))} chars")
            if contains is not None:
                self.check(name, contains in str(err),
                           f"{where}: foreign message {str(err)[:120]}")
            return
        try:
            shown = repr(value)[:120]
        except Exception:  # noqa: BLE001 - hostile repr in the value
            shown = f"<{type(value).__name__}>"
        self.check(name, False, f"{where}: accepted, returned {shown}")

    def guarded(self, name, fn, where=""):
        """fn() or a recorded failure: one defect must not stop
        the rest of the verification from being counted."""
        try:
            return fn()
        except Exception as err:  # noqa: BLE001
            self.check(name, False,
                       f"{where}: raised {type(err).__name__}: "
                       f"{str(err)[:100]}")
            return None


# ----------------------------------------------------------------
# Independent specification arithmetic
# ----------------------------------------------------------------

def spec_fires(reference, value):
    return abs(Fraction(value - reference, reference)) > SPEC_TRIGGER


def spec_twap_cents(samples, start, end):
    """Exact trapezoid TWAP by clipping each sample segment.

    Deliberately a different construction from a point-list
    trapezoid: every (t0, p0)-(t1, p1) segment is clipped to
    [start, end], its clipped end prices interpolated as
    exact rationals, and the areas summed. round() on the
    exact Fraction is the stated half-even rule.
    """
    area = Fraction(0)
    for (t0, p0), (t1, p1) in zip(samples, samples[1:], strict=False):
        a, b = max(t0, start), min(t1, end)
        if b <= a:
            continue
        pa = p0 + Fraction((p1 - p0) * (a - t0), t1 - t0)
        pb = p0 + Fraction((p1 - p0) * (b - t0), t1 - t0)
        area += Fraction(b - a) * (pa + pb) / 2
    return round(area / (end - start))


def spec_latest_window(samples):
    """Brute force: latest grid end whose 300s window is full."""
    by_ts = dict(samples)
    if not by_ts:
        return None
    end = max(by_ts) - (max(by_ts) % 60)
    while end - SPEC_AMM >= min(by_ts):
        if all(end - SPEC_AMM + 60 * i in by_ts for i in range(6)):
            return end - SPEC_AMM, end
        end -= 60
    return None


def lcg_series(seed, stamps, base=BASE, swing=400_000):
    """Deterministic pseudo-random prices at the given stamps."""
    state = seed
    out = []
    price = base
    for ts in stamps:
        state = (state * 6364136223846793005 + 1442695040888963407) \
            % (2 ** 64)
        price = max(100, price + (state % (2 * swing + 1)) - swing)
        out.append((ts, price))
    return out


class _BadRepr:
    def __repr__(self):
        raise RuntimeError("hostile repr")


class _BadEq:
    def __eq__(self, other):
        raise RuntimeError("hostile eq")

    __hash__ = object.__hash__


class _IntSub(int):
    pass


def hostile_cents():
    return [
        ("bool_true", True), ("bool_false", False),
        ("float", 9_000_000.0), ("float_nan", float("nan")),
        ("float_inf", float("inf")), ("str", "9000000"),
        ("bytes", b"1"), ("none", None),
        ("decimal", Decimal(BASE)), ("fraction", Fraction(BASE)),
        ("int_subclass", _IntSub(BASE)), ("list", [BASE]),
        ("dict", {"a": 1}), ("set", {1}), ("tuple", (BASE,)),
        ("bad_repr", _BadRepr()), ("bad_eq", _BadEq()),
        ("huge_str", "x" * 100_000), ("zero", 0), ("negative", -1),
        ("huge_negative", -(10 ** 5000)),
    ]


# ----------------------------------------------------------------
# 1. Trigger boundaries
# ----------------------------------------------------------------

def verify_triggers(r):
    name = "trigger_boundaries"
    references = list(range(1, 301)) + [
        301, 499, 501, 999, 1001, 12_345, 99_999, 100_001,
        5_037_777, 9_000_000, 9_000_001, 9_000_003, 14_999_999,
        10 ** 18 + 1, 10 ** 18 + 7, 10 ** 100 + 7, 10 ** 400 + 3,
    ] + list(range(5_000_000, 15_000_001, 251_111))
    for ref in references:
        up = Fraction(ref * 6, 5)
        down = Fraction(ref * 4, 5)
        candidates = {ref, 1, ref * 2, ref * 3 + 1}
        for bound in (up, down):
            floor = bound.numerator // bound.denominator
            candidates.update(floor + d for d in (-2, -1, 0, 1, 2, 3))
        for value in sorted(c for c in candidates if c > 0):
            want = spec_fires(ref, value)
            r.check(name, st.stress_window_fires(ref, value) is want,
                    f"stress ref={ref} value={value} want={want}")
            r.check(name, st.circuit_breaker_fires(ref, value) is want,
                    f"breaker ref={ref} value={value} want={want}")
    # Exactly +/-20% never fires; one cent past does, wherever
    # 20% is integral, tiny to huge.
    for ref in (5, 10, 15, 20, 100, 9_000_000, 10 ** 18,
                10 ** 100, 5 * 7 ** 40):
        for exact, past in ((ref * 6 // 5, ref * 6 // 5 + 1),
                            (ref * 4 // 5, ref * 4 // 5 - 1)):
            r.check("exactly_20pct", not st.stress_window_fires(ref, exact),
                    f"ref={ref} exact={exact}")
            r.check("exactly_20pct", st.stress_window_fires(ref, past),
                    f"ref={ref} past={past}")
            r.check("exactly_20pct",
                    not st.circuit_breaker_fires(ref, exact),
                    f"breaker ref={ref}")
            r.check("exactly_20pct", st.circuit_breaker_fires(ref, past),
                    f"breaker ref={ref} past={past}")
    # Tiny prices spelled out: from 1 cent any move fires; from
    # 4 cents +1 is +25%; from 5 cents +/-1 is exactly 20%.
    r.check("tiny_prices", st.stress_window_fires(1, 2))
    r.check("tiny_prices", not st.stress_window_fires(1, 1))
    r.check("tiny_prices", st.stress_window_fires(4, 5))
    r.check("tiny_prices", st.stress_window_fires(4, 3))
    r.check("tiny_prices", not st.stress_window_fires(5, 6))
    r.check("tiny_prices", not st.stress_window_fires(5, 4))
    # Monotonicity: walking away from the reference in either
    # direction, firing flips at most once and never back.
    for ref in (7, 99, 12_345, 9_000_001):
        for values in (range(ref, ref * 2 + 2, max(1, ref // 97)),
                       range(ref, 0, -max(1, ref // 97))):
            seen = [st.stress_window_fires(ref, v) for v in values if v > 0]
            r.check("trigger_monotonicity",
                    seen == sorted(seen), f"ref={ref}")


# ----------------------------------------------------------------
# 2. Precomputed selection: matrix and independence
# ----------------------------------------------------------------

def verify_selection_matrix(r):
    name = "selection_matrix"
    starts = (5, 99_999, BASE, 9_000_003, 10 ** 18 + 1)
    for start in starts:
        ends = [start, start * 6 // 5, start * 6 // 5 + 1,
                max(1, start * 4 // 5), max(1, start * 4 // 5 - 1),
                start * 2, max(1, start // 2)]
        for end in ends:
            for prev, hour in ((start, start), (start, start * 2),
                               (start * 2, start),
                               (start, start * 6 // 5 + 1),
                               (start, max(1, start * 4 // 5 - 1))):
                quarter = start + 12345
                sel = st.select_attested_price(
                    start, end, hour, quarter, prev)
                stress = spec_fires(start, end)
                breaker = spec_fires(prev, hour)
                r.check(name, sel.stress is stress,
                        f"start={start} end={end}")
                r.check(name, sel.breaker_active is breaker,
                        f"prev={prev} hour={hour}")
                r.check(name, sel.window_seconds
                        == (SPEC_STRESS if stress else SPEC_NORMAL))
                r.check(name, sel.attested_price_cents
                        == (quarter if stress else hour))
                r.check(name, sel.hour_twap_cents == hour
                        and sel.quarter_hour_twap_cents == quarter)
                r.check(name, ("circuit breaker" in sel.detail)
                        is breaker, f"detail={sel.detail!r}"[:160])
                if not stress:
                    bare = st.select_attested_price(
                        start, end, hour, None, prev)
                    r.check(name, bare.attested_price_cents == hour
                            and bare.quarter_hour_twap_cents is None)
                else:
                    r.refuses("fail_closed",
                              lambda s=start, e=end, h=hour, p=prev:
                              st.select_attested_price(s, e, h, None, p),
                              st.StressWindowDataMissing,
                              f"stress start={start} end={end} no quarter")
    # Independence, stated directly: the breaker never reads the
    # quarter TWAP or the boundary spots; stress never reads the
    # TWAPs. Vary each bystander's value across wild ranges.
    crash = dict(hour_start_cents=BASE, hour_end_cents=6_300_000,
                 hour_twap_cents=7_650_000,
                 previous_hour_twap_cents=BASE)
    for quarter in (1, 6_637_500, BASE, BASE * 10, 10 ** 30):
        sel = st.select_attested_price(
            quarter_hour_twap_cents=quarter, **crash)
        r.check("independence", sel.stress and not sel.breaker_active
                and sel.attested_price_cents == quarter,
                f"quarter={quarter}")
    for prev in (1, BASE, BASE * 10):
        for hour in (1, BASE, BASE * 10):
            sel = st.select_attested_price(BASE, BASE, hour, None, prev)
            r.check("independence", not sel.stress
                    and sel.window_seconds == SPEC_NORMAL
                    and sel.breaker_active is spec_fires(prev, hour),
                    f"prev={prev} hour={hour}")
    # Worked example (DECISIONS.md section 3): -30% linear hour
    # shortens without the breaker; the second such hour trips it.
    sel = st.select_attested_price(BASE, 6_300_000, 7_650_000,
                                   6_637_500, BASE)
    r.check("worked_example", (sel.window_seconds,
                               sel.attested_price_cents, sel.stress,
                               sel.breaker_active)
            == (900, 6_637_500, True, False))
    sel = st.select_attested_price(6_300_000, 4_410_000, 5_355_000,
                                   4_646_250, 7_650_000)
    r.check("worked_example", sel.stress and sel.breaker_active)
    # Unknown breaker state is not "inactive".
    r.refuses("fail_closed",
              lambda: st.select_attested_price(BASE, BASE, BASE, BASE),
              ValueError, "previous TWAP omitted")
    # A malformed quarter refuses even in a normal hour where it
    # is not needed: supplied data is never silently ignored.
    r.refuses("fail_closed",
              lambda: st.select_attested_price(BASE, BASE, BASE, -1, BASE),
              ValueError, "malformed quarter, normal hour")


# ----------------------------------------------------------------
# 3. Sample TWAPs against the exact trapezoid
# ----------------------------------------------------------------

def check_hour(r, name, samples, hour_end, prev, where=""):
    sel = st.select_from_samples(samples, hour_end, prev)
    inside = [s for s in samples
              if hour_end - SPEC_NORMAL <= s[0] <= hour_end]
    hour = spec_twap_cents(inside, hour_end - SPEC_NORMAL, hour_end)
    quarter = spec_twap_cents(inside, hour_end - SPEC_STRESS, hour_end)
    by_ts = dict(inside)
    stress = spec_fires(by_ts[hour_end - SPEC_NORMAL], by_ts[hour_end])
    r.check(name, sel.hour_twap_cents == hour,
            f"{where}: hour {sel.hour_twap_cents} != exact {hour}")
    r.check(name, sel.quarter_hour_twap_cents == quarter,
            f"{where}: quarter {sel.quarter_hour_twap_cents} "
            f"!= exact {quarter}")
    r.check(name, sel.stress is stress
            and sel.breaker_active is spec_fires(prev, hour)
            and sel.attested_price_cents
            == (quarter if stress else hour)
            and sel.window_seconds
            == (SPEC_STRESS if stress else SPEC_NORMAL), where)
    prices = [c for _, c in inside]
    r.check(name, min(prices) <= sel.hour_twap_cents <= max(prices),
            f"{where}: TWAP outside sample range")
    return sel


def verify_sample_twaps(r):
    grid = [60 * i for i in range(61)]
    # Flat series, tiny to absurd: the TWAP is the price, cent
    # for cent, where float dollars lost the cent or overflowed.
    for price in (1, 2, 99, BASE, 9_000_001, 10 ** 18 + 1,
                  10 ** 100 + 7, 10 ** 400, 10 ** 5000 + 1):
        sel = r.guarded("flat_exact",
                        lambda p=price: st.select_from_samples(
                            [(ts, p) for ts in grid], 3600, p),
                        f"price bits={price.bit_length()}")
        if sel is None:
            continue
        r.check("flat_exact", sel.hour_twap_cents == price
                and sel.quarter_hour_twap_cents == price
                and sel.attested_price_cents == price,
                f"price bits={price.bit_length()}")
    # Linear and pseudo-random hours, several hour ends
    # (including negative and off-grid ends), both directions.
    for hour_end in (3600, 0, -7200, 1_700_000_037):
        stamps = [hour_end - 3600 + 60 * i for i in range(61)]
        for seed in (1, 7, 42, 2026):
            check_hour(r, "random_hours",
                       lcg_series(seed + hour_end % 1000, stamps),
                       hour_end, BASE, f"end={hour_end} seed={seed}")
        for start, end in ((BASE, 6_300_000), (BASE, 11_700_000),
                           (5_037_777, 5_037_777 + 999_983),
                           (100, 61), (61, 100)):
            samples = [(ts, start + (end - start) * i // 60)
                       for i, ts in enumerate(stamps)]
            check_hour(r, "linear_hours", samples, hour_end, start,
                       f"{start}->{end} end={hour_end}")
    # Irregular spacing: gaps of 17..60s, no sample on the
    # stress bound (2700), so its price is interpolated exactly.
    stamps = [0]
    steps = (60, 17, 43, 60, 31, 29, 60, 59, 2, 60)
    i = 0
    while stamps[-1] < 3600:
        stamps.append(min(3600, stamps[-1] + steps[i % len(steps)]))
        i += 1
    r.check("irregular_hours", 2700 not in stamps
            and max(b - a for a, b in zip(stamps, stamps[1:], strict=False)) <= 60,
            "fixture must skip the stress bound within the gap rule")
    for seed in (3, 11, 99):
        check_hour(r, "irregular_hours", lcg_series(seed, stamps),
                   3600, BASE, f"seed={seed}")
    # Dense series: a sample every second of the hour.
    check_hour(r, "dense_hours",
               lcg_series(5, list(range(3601)), swing=2000),
               3600, BASE, "per-second")
    # Exact half cents at plausible prices. One interior minute
    # moved 30 cents makes the hour TWAP base +/- 1/2 cent
    # exactly (weight 60/3600); the quarter bound moved 15
    # cents does the same to the quarter (weight 30/900). The
    # stated round() rule on the exact rational is the judge;
    # float noise picked the other cent in 217/1,325 and
    # 140/1,060 of these cases before the fix.
    for base in range(5_000_000, 15_000_001, 37_777):
        for delta, idx in ((30, 30), (-30, 30), (30, 1), (90, 45),
                           (-90, 10)):
            samples = [(60 * j, base) for j in range(61)]
            samples[idx] = (60 * idx, base + delta)
            sel = st.select_from_samples(samples, 3600, base)
            want = round(Fraction(base) + Fraction(delta, 60))
            r.check("half_cent_hour", sel.hour_twap_cents == want,
                    f"base={base} delta={delta} idx={idx}: "
                    f"{sel.hour_twap_cents} != {want}")
        for delta, idx in ((15, 45), (-15, 45), (15, 60), (45, 45)):
            samples = [(60 * j, base) for j in range(61)]
            samples[idx] = (60 * idx, base + delta)
            sel = st.select_from_samples(samples, 3600, base)
            want = round(Fraction(base) + Fraction(delta, 30))
            r.check("half_cent_quarter",
                    sel.quarter_hour_twap_cents == want,
                    f"base={base} delta={delta} idx={idx}: "
                    f"{sel.quarter_hour_twap_cents} != {want}")
    # Geometry pinned to Phase 1: oracle.twap (float) agrees
    # within one cent at ordinary prices on the same series.
    for seed in (2, 13, 71):
        samples = lcg_series(seed, grid)
        sel = st.select_from_samples(samples, 3600, BASE)
        dollars = [(ts, c / 100) for ts, c in samples]
        for window, got in ((3600, sel.hour_twap_cents),
                            (900, sel.quarter_hour_twap_cents)):
            phase1 = round(oracle.twap(dollars, 3600 - window, 3600)
                           * 100)
            r.check("phase1_geometry", abs(got - phase1) <= 1,
                    f"seed={seed} window={window}: {got} vs {phase1}")
    # Boundary stress from samples: exactly -20% keeps the hour,
    # one cent lower at the close shortens it.
    for close, window in ((7_200_000, SPEC_NORMAL),
                          (7_199_999, SPEC_STRESS),
                          (10_800_000, SPEC_NORMAL),
                          (10_800_001, SPEC_STRESS)):
        samples = [(60 * j, BASE + (close - BASE) * j // 60)
                   for j in range(61)]
        samples[-1] = (3600, close)
        sel = check_hour(r, "sample_boundary", samples, 3600, BASE,
                         f"close={close}")
        r.check("sample_boundary", sel.window_seconds == window,
                f"close={close}")
    # Off-window samples: wild prices outside the hour change
    # nothing; malformed ones still refuse whole.
    inside = lcg_series(17, grid)
    plain = st.select_from_samples(inside, 3600, BASE)
    wild = [(-7200, 1), (-60, BASE * 100)] + inside \
        + [(3660, 1), (7200, BASE * 100)]
    r.check("off_window", st.select_from_samples(wild, 3600, BASE)
            == plain)
    for bad in ([(-60, 0)] + inside, inside + [(3660, 1.5)],
                [(-60.0, BASE)] + inside):
        r.refuses("off_window",
                  lambda b=bad: st.select_from_samples(b, 3600, BASE),
                  ValueError, "malformed off-window sample")


def verify_gaps(r):
    def series(end_price, shift=None, drop=()):
        samples = []
        for j in range(61):
            ts = 60 * j
            if ts in drop:
                continue
            if shift and ts == shift[0]:
                ts = shift[1]
            samples.append((ts, BASE + (end_price - BASE) * j // 60))
        samples[-1] = (samples[-1][0], end_price)
        return samples

    crash, calm = 6_300_000, 9_500_000
    # 60s everywhere is the grid itself: accepted, stress or not.
    for end in (crash, calm):
        r.check("gap_edges",
                st.select_from_samples(series(end), 3600, BASE)
                .window_seconds
                == (SPEC_STRESS if end == crash else SPEC_NORMAL))
    # 61s inside the last 15 minutes: named refusal in a stress
    # hour, plain hour-gap refusal in a normal one.
    r.refuses("gap_edges",
              lambda: st.select_from_samples(
                  series(crash, shift=(2820, 2821)), 3600, BASE),
              st.StressWindowDataMissing, "61s gap, last 15, stress")
    r.refuses("gap_edges",
              lambda: st.select_from_samples(
                  series(calm, shift=(2820, 2821)), 3600, BASE),
              ValueError, "61s gap, last 15, normal")
    # 61s earlier in the hour: the hour TWAP is unattestable
    # either way; plain refusal even when stress fires.
    for end in (crash, calm):
        r.refuses("gap_edges",
                  lambda e=end: st.select_from_samples(
                      series(e, shift=(600, 601)), 3600, BASE),
                  ValueError, f"61s gap, early, end={end}")
    # A whole missing minute (120s) in the last 15 of a crash.
    r.refuses("gap_edges",
              lambda: st.select_from_samples(
                  series(crash, drop=(3000,)), 3600, BASE),
              st.StressWindowDataMissing, "missing minute, crash")
    # Gap straddling the stress bound: 2680 -> 2760 leaves 60s
    # uncovered inside the last 15 minutes, so the named stress
    # refusal does not fire; the 80s hour gap still refuses
    # plain. Nothing falls back in either case.
    straddle = [(ts, c) for ts, c in series(crash)
                if ts not in (2700,)]
    straddle = [(2680 if ts == 2640 else ts, c) for ts, c in straddle]
    r.refuses("gap_edges",
              lambda: st.select_from_samples(straddle, 3600, BASE),
              ValueError, "gap straddling the stress bound")
    # Missing boundaries refuse: interpolating a boundary would
    # invent the trigger.
    good = series(crash)
    for samples, where in ((good[1:], "no hour_start"),
                           (good[:-1], "no hour_end"),
                           ([], "empty"),
                           (good[:30], "half an hour")):
        r.refuses("gap_edges",
                  lambda s=samples: st.select_from_samples(s, 3600, BASE),
                  ValueError, where)


# ----------------------------------------------------------------
# 4. The 5-minute amm_rate window
# ----------------------------------------------------------------

class _TooSlow(Exception):
    pass


def bounded_call(fn, seconds=5):
    """Run fn; a span-linear search must not hang the verifier."""
    def handler(signum, frame):
        raise _TooSlow()
    old = signal.signal(signal.SIGALRM, handler)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        return fn()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def verify_amm_rate(r):
    name = "amm_window"

    def judge(samples, where):
        want = spec_latest_window(samples)
        if want is None:
            r.refuses(name, lambda: st.select_amm_rate(samples),
                      ValueError, where)
            return
        sel = st.select_amm_rate(samples)
        grid = [(ts, dict(samples)[ts])
                for ts in range(want[0], want[1] + 1, 60)]
        r.check(name, (sel.twap_start, sel.twap_end) == want
                and sel.window_seconds == SPEC_AMM
                and sel.attested_price_cents
                == spec_twap_cents(grid, want[0], want[1]),
                f"{where}: {sel} want window {want}")
        # Equivalent to the Phase 1 search on bounded series.
        phase1 = oracle.latest_full_window(
            [(ts, c / 100) for ts, c in samples], SPEC_AMM)
        r.check("amm_phase1_equivalence",
                phase1 is not None and phase1[:2] == want, where)

    hour = lcg_series(23, [60 * i for i in range(61)])
    judge(hour, "full hour")
    judge(hour[:6], "exactly one window")
    judge(hour[:5], "one minute short")
    judge([s for s in hour if s[0] != 3540], "latest minute missing")
    judge([s for s in hour if s[0] not in (3540, 3480, 3420)],
          "fall back to an earlier full window")
    judge([(60 * i - 3600, BASE + i * 1000) for i in range(11)],
          "negative timestamps")
    judge(hour + [(3630, 1)], "trailing off-grid sample")
    judge([(30 + 60 * i, BASE) for i in range(20)],
          "off-grid series has no grid window")
    judge([(0, BASE), (300, BASE)], "bounds without minutes")
    for seed in range(30):
        stamps = [60 * i for i in range(40)
                  if (i * 2654435761 + seed * 97) % 7 != 3]
        judge(lcg_series(seed, stamps), f"gappy seed={seed}")
    # An off-grid spike inside the window is not a minute median
    # and does not enter the TWAP: the window is the grid.
    spiked = [(60 * i, BASE) for i in range(6)]
    spiked.insert(3, (150, BASE * 3))
    r.check(name, st.select_amm_rate(spiked).attested_price_cents
            == BASE, "off-grid spike")
    # Exact half cents: a window bound moved 5 cents (weight
    # 30/300) is base +/- 1/2 cent exactly.
    for base in range(5_000_000, 15_000_001, 37_777):
        for delta, idx in ((5, 0), (-5, 0), (5, 5), (15, 0)):
            samples = [(60 * j, base) for j in range(6)]
            samples[idx] = (60 * idx, base + delta)
            want = round(Fraction(base) + Fraction(delta, 10))
            r.check("half_cent_amm",
                    st.select_amm_rate(samples).attested_price_cents
                    == want, f"base={base} delta={delta} idx={idx}")
    for price in (1, 10 ** 18 + 1, 10 ** 400):
        got = r.guarded("flat_exact",
                        lambda p=price: st.select_amm_rate(
                            [(60 * i, p) for i in range(6)]),
                        f"amm price bits={price.bit_length()}")
        if got is not None:
            r.check("flat_exact", got.attested_price_cents == price,
                    f"amm price bits={price.bit_length()}")
    # A sparse series spanning millennia refuses at once; the
    # span-linear search this replaced needed 10.0s for ten
    # years and would not finish here.
    try:
        bounded_call(lambda: st.select_amm_rate(
            [(0, BASE), (10 ** 12, BASE)]))
        r.check("amm_sparse_span", False, "sparse series accepted")
    except ValueError:
        r.check("amm_sparse_span", True)
    except _TooSlow:
        r.check("amm_sparse_span", False,
                "sparse 10**12s span still searching after 5s")
    # A full window at the far end of a sparse series is found.
    far_start = 60 * 10 ** 10
    far = [(0, 1)] + [(far_start + 60 * i, BASE + i) for i in range(6)]
    sel = bounded_call(lambda: st.select_amm_rate(far))
    r.check("amm_sparse_span",
            (sel.twap_start, sel.twap_end)
            == (far_start, far_start + 300)
            and sel.attested_price_cents
            == spec_twap_cents(far[1:], far_start, far_start + 300))


# ----------------------------------------------------------------
# 5. Adversarial input
# ----------------------------------------------------------------

def verify_adversarial(r):
    name = "adversarial_scalars"
    good = dict(hour_start_cents=BASE, hour_end_cents=BASE,
                hour_twap_cents=BASE, quarter_hour_twap_cents=BASE,
                previous_hour_twap_cents=BASE)
    for label, bad in hostile_cents():
        for field in good:
            if field == "quarter_hour_twap_cents" and bad is None:
                continue  # omitted quarter is the normal-hour shape
            kwargs = dict(good, **{field: bad})
            r.refuses(name,
                      lambda k=kwargs: st.select_attested_price(**k),
                      ValueError, f"{field}={label}")
        r.refuses(name, lambda b=bad: st.stress_window_fires(b, BASE),
                  ValueError, f"stress ref {label}")
        r.refuses(name, lambda b=bad: st.circuit_breaker_fires(BASE, b),
                  ValueError, f"breaker value {label}")
    hour = [(60 * i, BASE) for i in range(61)]
    for label, bad in hostile_cents():
        if label in ("zero", "negative", "huge_negative"):
            continue  # an int hour_end; the missing-boundary case
        r.refuses(name,
                  lambda b=bad: st.select_from_samples(hour, b, BASE),
                  ValueError, f"hour_end {label}")
    # A huge int hour_end refuses with the module's own bounded
    # message, not the int-to-string digit limit.
    r.refuses(name, lambda: st.select_from_samples(hour, 10 ** 5000,
                                                   BASE),
              ValueError, "hour_end 10**5000", contains="no sample at")

    name = "adversarial_series"
    containers = [
        ("int", 123), ("bool", True), ("float", 1.5), ("none", None),
        ("str", "abcdef"), ("bytes", b"abcdef"),
        ("dict_series", {(60 * i, BASE): 1 for i in range(6)}),
        ("set_series", {(60 * i, BASE) for i in range(6)}),
        ("frozenset", frozenset((60 * i, BASE) for i in range(6))),
        ("bad_repr", _BadRepr()),
    ]
    for label, bad in containers:
        r.refuses(name, lambda b=bad: st.select_amm_rate(b),
                  ValueError, f"amm series {label}")
        r.refuses(name,
                  lambda b=bad: st.select_from_samples(b, 3600, BASE),
                  ValueError, f"hour series {label}")

    def raising():
        yield (0, BASE)
        raise RuntimeError("hostile iterator")

    class BadIter:
        def __iter__(self):
            raise RuntimeError("hostile iter")

    for label, make in (("raising_generator", raising),
                        ("bad_iter", BadIter)):
        r.refuses(name, lambda m=make: st.select_amm_rate(m()),
                  ValueError, label)
        r.refuses(name,
                  lambda m=make: st.select_from_samples(m(), 3600, BASE),
                  ValueError, label)
    # Generators and tuples are honest series: materialized once,
    # judged exactly like the list. (A valid generator was
    # refused as windowless before the fix.)
    amm = [(60 * i, BASE + i * 777) for i in range(11)]
    want = st.select_amm_rate(amm)
    for label, make in (("iterator", lambda: iter(amm)),
                        ("generator", lambda: (s for s in amm)),
                        ("tuple", lambda: tuple(amm)),
                        ("list pairs", lambda: [list(s) for s in amm])):
        got = r.guarded("honest_containers",
                        lambda m=make: st.select_amm_rate(m()), label)
        if got is not None:
            r.check("honest_containers", got == want, label)
    want_hour = st.select_from_samples(hour, 3600, BASE)
    r.check("honest_containers",
            st.select_from_samples(iter(hour), 3600, BASE) == want_hour
            and st.select_from_samples(tuple(hour), 3600, BASE)
            == want_hour)
    r.refuses(name, lambda: st.select_amm_rate(iter([])),
              ValueError, "empty generator")

    name = "adversarial_pairs"
    bad_pairs = [
        ("dict_pair", {0: 1, BASE: 2}), ("str_pair", "ab"),
        ("one_tuple", (0,)), ("three_tuple", (0, BASE, 1)),
        ("int", 5), ("none", None), ("bad_repr", _BadRepr()),
        ("set_pair", {0, BASE}), ("huge_str", ("x" * 100_000,)),
        ("generator_pair", (x for x in (0, BASE))),
    ]
    for label, bad in bad_pairs:
        r.refuses(name, lambda b=bad: st.select_amm_rate([b]),
                  ValueError, label)
        r.refuses(name,
                  lambda b=bad: st.select_from_samples([b], 3600, BASE),
                  ValueError, label)
    for label, bad in hostile_cents():
        r.refuses(name, lambda b=bad: st.select_amm_rate([(0, b)]),
                  ValueError, f"sample cents {label}")
        if label not in ("zero", "negative", "huge_negative"):
            r.refuses(name, lambda b=bad: st.select_amm_rate([(b, BASE)]),
                      ValueError, f"sample ts {label}")
    # Order and duplicates, including a 5,000-digit timestamp
    # whose rendering must stay bounded.
    for label, samples in (
            ("duplicate", [(0, BASE), (0, BASE)]),
            ("decreasing", [(60, BASE), (0, BASE)]),
            ("huge_decreasing", [(10 ** 5000, BASE), (0, BASE)]),
            ("duplicate_late", amm + [amm[-1]])):
        r.refuses(name, lambda s=samples: st.select_amm_rate(s),
                  ValueError, label, contains="strictly increasing")
    # Dicts that would attest if unpacked by key, and int
    # subclasses in a series that would otherwise succeed:
    # refusal must be for the shape, not for a missing window.
    r.refuses(name, lambda: st.select_amm_rate(
        [{60 * i: 1, BASE: 2} for i in range(6)]),
        ValueError, "dict pairs, full amm series")
    r.refuses(name, lambda: st.select_from_samples(
        [{60 * i: 1, BASE: 2} for i in range(61)], 3600, BASE),
        ValueError, "dict pairs, full hour")
    r.refuses(name, lambda: st.select_amm_rate(
        [(_IntSub(60 * i), BASE) for i in range(6)]),
        ValueError, "int-subclass timestamps, full series")
    r.refuses(name, lambda: st.select_amm_rate(
        [(60 * i, _IntSub(BASE)) for i in range(6)]),
        ValueError, "int-subclass prices, full series")


# ----------------------------------------------------------------
# 6. Selection integrity and purity
# ----------------------------------------------------------------

def verify_integrity(r):
    name = "selection_integrity"
    normal = dict(attested_price_cents=BASE, window_seconds=3600,
                  stress=False, breaker_active=False,
                  hour_twap_cents=BASE, quarter_hour_twap_cents=None)
    stress = dict(attested_price_cents=6_637_500, window_seconds=900,
                  stress=True, breaker_active=False,
                  hour_twap_cents=7_650_000,
                  quarter_hour_twap_cents=6_637_500)
    forged = [
        ("stress_3600", dict(stress, window_seconds=3600)),
        ("stress_no_quarter", dict(stress, quarter_hour_twap_cents=None)),
        ("stress_attests_hour", dict(stress,
                                     attested_price_cents=7_650_000)),
        ("stress_attests_other", dict(stress, attested_price_cents=1)),
        ("normal_900", dict(normal, window_seconds=900)),
        ("normal_300", dict(normal, window_seconds=300)),
        ("normal_attests_other", dict(normal, attested_price_cents=1)),
        ("normal_attests_quarter",
         dict(normal, quarter_hour_twap_cents=1,
              attested_price_cents=1)),
        ("window_float", dict(normal, window_seconds=3600.0)),
        ("window_bool", dict(normal, window_seconds=True)),
        ("stress_int", dict(normal, stress=0)),
        ("breaker_str", dict(normal, breaker_active="yes")),
        ("price_float", dict(normal, attested_price_cents=float(BASE),
                             hour_twap_cents=float(BASE))),
        ("price_subclass", dict(normal, attested_price_cents=_IntSub(BASE),
                                hour_twap_cents=_IntSub(BASE))),
        ("price_zero", dict(normal, attested_price_cents=0,
                            hour_twap_cents=0)),
        ("quarter_negative", dict(normal, quarter_hour_twap_cents=-1)),
        ("detail_int", dict(normal, detail=123)),
        ("detail_none", dict(normal, detail=None)),
        ("bad_repr_price", dict(normal, hour_twap_cents=_BadRepr())),
    ]
    for label, kwargs in forged:
        r.refuses(name, lambda k=kwargs: st.StressTwapSelection(**k),
                  ValueError, label)
    amm = dict(attested_price_cents=BASE, window_seconds=300,
               twap_start=3300, twap_end=3600)
    for label, kwargs in [
            ("amm_3600", dict(amm, window_seconds=3600)),
            ("amm_float_window", dict(amm, window_seconds=300.0)),
            ("amm_negative", dict(amm, attested_price_cents=-5)),
            ("amm_backwards", dict(amm, twap_start=3600, twap_end=3300)),
            ("amm_short", dict(amm, twap_start=3360)),
            ("amm_long", dict(amm, twap_start=3240)),
            ("amm_off_grid", dict(amm, twap_start=3330, twap_end=3630)),
            ("amm_float_ts", dict(amm, twap_end=3600.0)),
            ("amm_bool_ts", dict(amm, twap_start=True)),
            ("amm_subclass", dict(amm, attested_price_cents=_IntSub(BASE))),
    ]:
        r.refuses(name, lambda k=kwargs: st.AmmRateSelection(**k),
                  ValueError, label)
    # Genuine selections: frozen, hashable, equal by value,
    # asdict round trip; a tampered round trip refuses.
    sel = st.select_attested_price(BASE, 6_300_000, 7_650_000,
                                   6_637_500, BASE)
    rate = st.select_amm_rate([(60 * i, BASE + i) for i in range(6)])
    for value, cls in ((sel, st.StressTwapSelection),
                       (rate, st.AmmRateSelection)):
        r.check(name, cls(**dataclasses.asdict(value)) == value
                and hash(value) == hash(cls(**dataclasses.asdict(value))))
        try:
            value.window_seconds = 1
            r.check(name, False, "frozen selection mutated")
        except dataclasses.FrozenInstanceError:
            r.check(name, True)
    tampered = dataclasses.asdict(sel)
    tampered["window_seconds"] = 3600
    r.refuses(name, lambda: st.StressTwapSelection(**tampered),
              ValueError, "tampered asdict")
    # Huge-but-valid prices: repr bounded, never the digit limit.
    huge = st.select_attested_price(10 ** 5000, 10 ** 5000, 10 ** 5000,
                                    None, 10 ** 5000)
    try:
        text = repr(huge)
        r.check(name, len(text) <= MAX_REPR_LEN, f"repr {len(text)} chars")
    except Exception as err:  # noqa: BLE001
        r.check(name, False, f"repr raised {type(err).__name__}")
    huge_rate = r.guarded(name, lambda: st.select_amm_rate(
        [(60 * i, 10 ** 5000 + 1) for i in range(6)]), "huge amm")
    if huge_rate is None:
        return
    try:
        r.check(name, len(repr(huge_rate)) <= MAX_REPR_LEN
                and huge_rate.attested_price_cents == 10 ** 5000 + 1)
    except Exception as err:  # noqa: BLE001
        r.check(name, False, f"amm repr raised {type(err).__name__}")


def verify_purity(r):
    name = "purity"
    r.check("constants", (st.NORMAL_WINDOW_SECONDS,
                          st.STRESS_WINDOW_SECONDS,
                          st.AMM_RATE_WINDOW_SECONDS,
                          st.MAX_SAMPLE_GAP_SECONDS)
            == (SPEC_NORMAL, SPEC_STRESS, SPEC_AMM, SPEC_MAX_GAP))
    r.check("constants", issubclass(st.StressWindowDataMissing, ValueError))
    samples = lcg_series(31, [60 * i for i in range(61)])
    snapshot = list(samples)
    first = st.select_from_samples(samples, 3600, BASE)
    r.check(name, samples == snapshot, "input series mutated")
    r.check(name, st.select_from_samples(list(samples), 3600, BASE)
            == first, "determinism")
    # Refusal atomicity: malformed calls change nothing; the
    # next valid call answers exactly as before.
    for bad in (lambda: st.select_from_samples(123, 3600, BASE),
                lambda: st.select_amm_rate([(0, -1)]),
                lambda: st.select_attested_price(BASE, 1, BASE, None,
                                                 BASE)):
        try:
            bad()
        except Exception:  # noqa: BLE001 - refusal kind judged above
            pass
    r.check(name, st.select_from_samples(list(samples), 3600, BASE)
            == first, "valid call after refusals")
    r.check("constants", (st.NORMAL_WINDOW_SECONDS,
                          st.STRESS_WINDOW_SECONDS,
                          st.AMM_RATE_WINDOW_SECONDS,
                          st.MAX_SAMPLE_GAP_SECONDS)
            == (SPEC_NORMAL, SPEC_STRESS, SPEC_AMM, SPEC_MAX_GAP),
            "constants moved")


def main():
    r = Results()
    verify_triggers(r)
    verify_selection_matrix(r)
    verify_sample_twaps(r)
    verify_gaps(r)
    verify_amm_rate(r)
    verify_adversarial(r)
    verify_integrity(r)
    verify_purity(r)
    total = sum(r.counts.values())
    print("SFD stress-TWAP property verification (oracle: "
          "DECISIONS.md section 3 and whitepaper section 5; exact "
          "boundaries and trapezoid, fail-closed coverage, "
          "adversarial types, selection integrity)")
    for name in sorted(r.counts):
        print(f"  {name}: {r.counts[name]} checks")
    print(f"  TOTAL: {total} checks, {len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures[:40]:
            print(f"FAIL {name}: {counterexample}", file=sys.stderr)
        if len(r.failures) > 40:
            print(f"... and {len(r.failures) - 40} more failures",
                  file=sys.stderr)
        return 1
    print("All properties hold. Honest limits: property "
          "verification is not a formal proof and not an "
          "independent audit (Phase 3); samples and TWAPs are "
          "caller assertions, not authenticated data; the "
          "selection shape cannot re-derive stress/breaker; "
          "Phase 1 still rounds a float TWAP and can differ by "
          "one cent at an exact half cent; oracle.latest_full_"
          "window stays span-linear for its own callers; keeper "
          "cadence/pay and FROST wiring are outside the module.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
