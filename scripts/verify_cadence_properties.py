#!/usr/bin/env python3
"""Exhaustive property verification of the SFD cadence judges.

Phase 3 preparation (ROADMAP.md: formal verification), sixth
part, done locally ahead of that phase and mirroring
scripts/verify_cap_ladder_properties.py and its predecessors.
This is property verification over broad deterministic grids
-- it is NOT a formal proof and NOT an independent audit;
both Phase 3 audits and any mainnet step remain future and
owner-gated.

The subjects are the three pure cadence judges:

- prototype/recentre_policy.py (DECISIONS.md sections 11
  and 15): soft trigger clamp(50% of the CL half-width,
  15 bps, 50 bps), hard override min(50 bps, 75% of the
  half-width), 24 h maximum centre age, 30 min minimum
  interval, fees-vs-cost guard on the soft trigger only,
  breaker stress-tier rule (immediate if the centre was
  not booked during this breaker; refresh at 1 h of age or
  drift to the soft trigger). Section 15's partial
  enforcement lives in the bound layer, not in this judge;
  what is verified here is the judge section 15 consumes.
- prototype/insurance_claim_policy.py (section 16): due
  at 10,000 quote cents of claimable value at the booked
  centre or a 30-day-old oldest unclaimed accrual; zero
  never due; advisory, gates nothing.
- prototype/attributed_claim_policy.py (section 17): sats
  claims due at 100,000 sats or 30 days (365-day reminder
  for the unallocated-LP holder), the re-centring keeper's
  cents due at 5,000 quote cents at the booked centre or
  30 days; zero never due; advisory, gates nothing.

The oracle is the specification, not the implementation.
Thresholds, ages and reason precedence enter as hand-written
specification literals from the sections above; the reported
trigger/hard thresholds are taken as observed values and
judged by their spec bounds, monotonicity in the half-width
and hand-computed points, never recomputed from the judge's
clamp/min formulas as an oracle. Every grid point is checked
by spec-level relations (what each reason implies about the
inputs, and which reason the spec precedence requires), and
the grids are additionally judged by relations between
paired calls that need no decision table at all:
monotonicity of due-ness in deviation, centre age, fees
accrued, claimable amounts, rate and unclaimed age (and
anti-monotonicity in keeper cost); exact one-step flips at
every boundary (half a bp of deviation, one second of age,
one cent of fees or claimable, one sat); scale and direction
invariance of the exact rational inputs; determinism and
purity (a below-threshold claim judgement returns, it does
not refuse -- the advisory judges gate nothing); and
cross-judge consistency where sections 16 and 17 share a
shape at different thresholds.

Honest scope: the judges are pure and their inputs are
caller assertions -- the oracle rate, centre age, breaker
flag, fees/cost figures and unclaimed ages are not
authenticated here (section 15 notes `now` is fuzzed by
about 600 s of signed-TWAP freshness; the measured effect
of that fuzz on each age boundary is reported below, not
asserted away). Destination binding (section 17), keeper
pay (section 14) and the bound layer's section 15 refusal
predicate are outside these three modules and are not
verified here. Signet/test design only: no mainnet, no
token, no real funds.

Usage: python3 scripts/verify_cadence_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prototype"))

import attributed_claim_policy as attributed  # noqa: E402
import insurance_claim_policy as insurance  # noqa: E402
import recentre_policy as recentre  # noqa: E402

# Specification literals, by hand from DECISIONS.md sections
# 11, 15, 16 and 17.
SPEC_TRIGGER_FLOOR_BPS = Fraction(15)
SPEC_TRIGGER_CAP_BPS = Fraction(50)
SPEC_HARD_CAP_BPS = Fraction(50)
SPEC_MAX_CENTRE_AGE = 24 * 3600          # 86,400 s
SPEC_MIN_INTERVAL = 30 * 60              # 1,800 s
SPEC_BREAKER_CENTRE_MAX_AGE = 3600
SPEC_INSURANCE_THRESHOLD = 10_000        # quote cents
SPEC_SATS_THRESHOLD = 100_000            # sats
SPEC_KEEPER_THRESHOLD = 5_000            # quote cents
SPEC_MAX_UNCLAIMED_AGE = 30 * 24 * 3600          # 2,592,000 s
SPEC_LP_MAX_UNCLAIMED_AGE = 365 * 24 * 3600      # 31,536,000 s

RECENTRE_DUE_REASONS = {"breaker_stress", "hard_deviation",
                        "trigger", "max_age"}
RECENTRE_NOT_DUE_REASONS = {"breaker_hold", "min_interval",
                            "deferred_fees", "not_due"}
CLAIM_DUE_REASONS = {"threshold", "max_age"}
CLAIM_NOT_DUE_REASONS = {"zero", "not_due"}


class Results:
    """Per-property check counts, worst measured values, failures.

    Refusals are counted separately (self.refusals) and never
    counted as passes of a property."""

    def __init__(self):
        self.counts = {}
        self.worst = {}       # name -> (Fraction, description), max |.|
        self.worst_max = {}   # name -> (Fraction, description), signed max
        self.worst_min = {}   # name -> (Fraction, description), signed min
        self.refusals = {}    # kind -> count
        self.failures = []    # (property, counterexample text)

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok and len(self.failures) < 20:
            self.failures.append((name, counterexample))
        return ok

    def measure(self, name, value, description):
        value = abs(Fraction(value))
        if name not in self.worst or value > self.worst[name][0]:
            self.worst[name] = (value, description)

    def measure_max(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_max or value > self.worst_max[name][0]:
            self.worst_max[name] = (value, description)

    def measure_min(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_min or value < self.worst_min[name][0]:
            self.worst_min[name] = (value, description)

    def refuse(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1


# ----------------------------------------------------------------
# Re-centring judge: relational wrapper and grids (sections 11/15)
# ----------------------------------------------------------------

def recentre_call(r, deviation_bps, half_width, age,
                  breaker=False, booked=False,
                  fees=None, cost=None, direction=1, scale=1):
    """Call the judge at an exactly constructed deviation and
    check the spec relations between inputs and judgement.

    The deviation is constructed, not computed back: with
    centre = 10,000 * q and oracle = centre +/- p, the
    deviation is p/q bps by construction. The reported
    trigger/hard thresholds are observed values; the checks
    are what sections 11/15 say each reason implies, plus
    the spec precedence between reasons."""
    deviation_bps = Fraction(deviation_bps)
    p, q = deviation_bps.numerator, deviation_bps.denominator
    centre = 10_000 * q * scale
    oracle = centre + direction * p * scale
    judgement = recentre.judge(
        centre, 1, oracle, 1, half_width, age,
        breaker_active=breaker,
        centre_booked_during_breaker=booked,
        fees_accrued_cents=fees, keeper_cost_cents=cost)
    where = (f"dev={deviation_bps} hw={half_width} age={age} "
             f"breaker={breaker} booked={booked} "
             f"fees={fees} cost={cost} dir={direction}")
    trigger, hard = judgement.trigger_bps, judgement.hard_bps
    r.check("recentre_deviation_exact",
            judgement.deviation_bps == deviation_bps, where)
    r.check("recentre_threshold_bounds",
            SPEC_TRIGGER_FLOOR_BPS <= trigger <= SPEC_TRIGGER_CAP_BPS
            and Fraction(75, 4) <= hard <= SPEC_HARD_CAP_BPS
            and hard >= trigger, where)
    r.check("recentre_reason_known",
            judgement.reason in RECENTRE_DUE_REASONS
            | RECENTRE_NOT_DUE_REASONS
            and judgement.due
            == (judgement.reason in RECENTRE_DUE_REASONS),
            where)
    # What each reason implies about the inputs (section 11).
    reason = judgement.reason
    if reason == "breaker_stress":
        implied = breaker and (not booked
                               or age >= SPEC_BREAKER_CENTRE_MAX_AGE
                               or deviation_bps >= trigger)
    elif reason == "breaker_hold":
        implied = (breaker and booked
                   and age < SPEC_BREAKER_CENTRE_MAX_AGE
                   and deviation_bps < trigger)
    elif reason == "hard_deviation":
        implied = not breaker and deviation_bps >= hard
    elif reason == "trigger":
        implied = (not breaker and trigger <= deviation_bps < hard
                   and SPEC_MIN_INTERVAL <= age
                   < SPEC_MAX_CENTRE_AGE
                   and (fees is None or fees >= cost))
    elif reason == "max_age":
        implied = (not breaker and deviation_bps < hard
                   and age >= SPEC_MAX_CENTRE_AGE)
    elif reason == "min_interval":
        implied = (not breaker and trigger <= deviation_bps < hard
                   and age < SPEC_MIN_INTERVAL)
    elif reason == "deferred_fees":
        implied = (not breaker and trigger <= deviation_bps < hard
                   and SPEC_MIN_INTERVAL <= age
                   < SPEC_MAX_CENTRE_AGE
                   and fees is not None and fees < cost)
    else:  # not_due
        implied = (not breaker and deviation_bps < trigger
                   and deviation_bps < hard
                   and age < SPEC_MAX_CENTRE_AGE)
    r.check("recentre_reason_implies_spec", implied,
            f"{where} reason={reason} trigger={trigger} hard={hard}")
    # Spec precedence: the reason the sections require, given
    # the observed thresholds (breaker first; hard override
    # over interval and guard; max age over trigger, interval
    # and guard; interval before the fees guard).
    if breaker:
        expected = "breaker_stress" if (
            not booked or age >= SPEC_BREAKER_CENTRE_MAX_AGE
            or deviation_bps >= trigger) else "breaker_hold"
    elif deviation_bps >= hard:
        expected = "hard_deviation"
    elif deviation_bps >= trigger or age >= SPEC_MAX_CENTRE_AGE:
        if age < SPEC_MIN_INTERVAL \
                and age < SPEC_MAX_CENTRE_AGE:
            expected = "min_interval"
        elif deviation_bps >= trigger \
                and age < SPEC_MAX_CENTRE_AGE \
                and fees is not None and fees < cost:
            expected = "deferred_fees"
        elif age >= SPEC_MAX_CENTRE_AGE:
            expected = "max_age"
        else:
            expected = "trigger"
    else:
        expected = "not_due"
    r.check("recentre_reason_precedence",
            reason == expected,
            f"{where} reason={reason} expected={expected} "
            f"trigger={trigger} hard={hard}")
    return judgement


def check_recentre_constants(r):
    r.check("constants",
            recentre.MAX_CENTRE_AGE_SECONDS == SPEC_MAX_CENTRE_AGE
            and recentre.MIN_INTERVAL_SECONDS == SPEC_MIN_INTERVAL
            and recentre.BREAKER_CENTRE_MAX_AGE_SECONDS
            == SPEC_BREAKER_CENTRE_MAX_AGE)
    r.check("constants",
            insurance.CLAIM_THRESHOLD_QUOTE_CENTS
            == SPEC_INSURANCE_THRESHOLD
            and insurance.MAX_UNCLAIMED_AGE_SECONDS
            == SPEC_MAX_UNCLAIMED_AGE)
    r.check("constants",
            attributed.SATS_CLAIM_THRESHOLD_SATS
            == SPEC_SATS_THRESHOLD
            and attributed.RECENTRE_KEEPER_CLAIM_THRESHOLD_QUOTE_CENTS
            == SPEC_KEEPER_THRESHOLD
            and attributed.MAX_UNCLAIMED_AGE_SECONDS
            == SPEC_MAX_UNCLAIMED_AGE
            and attributed.UNALLOCATED_LP_MAX_UNCLAIMED_AGE_SECONDS
            == SPEC_LP_MAX_UNCLAIMED_AGE)
    # Genesis hand points from section 11: half-width 50 bps
    # gives a 25 bps trigger and a 37.5 bps hard override.
    genesis = recentre_call(r, 0, 50, 0)
    r.check("constants", genesis.trigger_bps == 25
            and genesis.hard_bps == Fraction(75, 2),
            f"genesis trigger={genesis.trigger_bps} "
            f"hard={genesis.hard_bps}")


def check_recentre_half_width_exhaustive(r, reduced):
    """Every legal half-width 1..9999 bps: threshold bounds,
    monotonicity in the half-width, hand-computed points, and
    the measured degenerate regimes (hard below the floored
    trigger; trigger and hard both capped)."""
    # Hand-computed from section 11's stated clamp/min at
    # named half-widths (spec points, not a formula oracle),
    # with the audit P3 effective-half-width floor of 25 bps:
    # below 25 soft=15/hard=18.75; floor binds to 30, cap
    # binds from 100; hard reaches its 50 cap at 67.
    hand_points = {
        1: (15, Fraction(75, 4)), 19: (15, Fraction(75, 4)),
        20: (15, Fraction(75, 4)), 25: (15, Fraction(75, 4)),
        30: (15, Fraction(45, 2)),
        31: (Fraction(31, 2), Fraction(93, 4)),
        50: (25, Fraction(75, 2)), 66: (33, Fraction(99, 2)),
        67: (Fraction(67, 2), 50), 99: (Fraction(99, 2), 50),
        100: (50, 50), 9_999: (50, 50),
    }
    widths = range(1, 10_000, 7) if reduced else range(1, 10_000)
    prev_trigger = prev_hard = None
    hard_below_trigger = hard_equals_trigger = 0
    trigger_at_floor = trigger_at_cap = hard_at_cap = 0
    first_hard_not_below = None
    for half_width in widths:
        judgement = recentre_call(r, 0, half_width, 0)
        trigger, hard = judgement.trigger_bps, judgement.hard_bps
        if prev_trigger is not None:
            r.check("recentre_thresholds_monotone_in_half_width",
                    trigger >= prev_trigger and hard >= prev_hard,
                    f"hw={half_width} trigger {prev_trigger}->{trigger} "
                    f"hard {prev_hard}->{hard}")
        prev_trigger, prev_hard = trigger, hard
        if hard < trigger:
            hard_below_trigger += 1
        elif hard == trigger:
            hard_equals_trigger += 1
            if first_hard_not_below is None:
                first_hard_not_below = half_width
        elif first_hard_not_below is None:
            first_hard_not_below = half_width
        trigger_at_floor += trigger == SPEC_TRIGGER_FLOOR_BPS
        trigger_at_cap += trigger == SPEC_TRIGGER_CAP_BPS
        hard_at_cap += hard == SPEC_HARD_CAP_BPS
        if half_width in hand_points:
            want_trigger, want_hard = hand_points[half_width]
            r.check("recentre_threshold_hand_points",
                    trigger == want_trigger and hard == want_hard,
                    f"hw={half_width} trigger={trigger} hard={hard}")
        r.measure_max("measured_recentre_trigger_minus_hard_bps",
                      trigger - hard, f"hw={half_width}")
    if not reduced:
        # Measured regimes over the whole legal range: since
        # the audit P3 floor, hard is never below the soft
        # trigger; both caps coincide for wide pools.
        r.check("measured_recentre_degenerate_half_widths",
                hard_below_trigger == 0
                and first_hard_not_below == 1
                and hard_equals_trigger == (9_999 - 100 + 1)
                and trigger_at_floor == 30
                and trigger_at_cap == 9_999 - 100 + 1
                and hard_at_cap == 9_999 - 67 + 1,
                f"hard<trigger {hard_below_trigger}, "
                f"hard==trigger {hard_equals_trigger}, "
                f"floor {trigger_at_floor}, caps "
                f"{trigger_at_cap}/{hard_at_cap}")
        r.measure_max("measured_recentre_hard_below_trigger_widths",
                      hard_below_trigger,
                      "no half-width: hard >= soft everywhere "
                      "since the audit P3 floor")
        r.measure_max("measured_recentre_trigger_equals_hard_widths",
                      hard_equals_trigger,
                      "half-widths 100..9999 bps: trigger "
                      "equals hard, soft reason unreachable")


def check_recentre_grid(r, reduced):
    """Deviation x age x breaker grid at named half-widths,
    with due-ness monotonicity in deviation and in age
    checked between neighbouring grid points."""
    half_widths = [1, 19, 20, 30, 50, 67, 100, 9_999] if reduced \
        else [1, 2, 5, 10, 19, 20, 21, 29, 30, 31, 49, 50, 51,
              66, 67, 68, 99, 100, 101, 200, 1_000, 9_999]
    step = Fraction(2) if reduced else Fraction(1, 2)
    deviations = [step * i for i in range(int(60 / step) + 1)] \
        + [Fraction(75), Fraction(100), Fraction(250),
           Fraction(1_000), Fraction(5_000)]
    ages = [0, 1_799, 1_800, 3_599, 3_600, 86_399, 86_400, 10**9]
    breaker_states = [(False, False), (True, True), (True, False)]
    for half_width in half_widths:
        for breaker, booked in breaker_states:
            # Monotone in deviation at each age; monotone in
            # age at each deviation (due never un-fires as the
            # centre ages or drifts further, in any context).
            due_by_age = {}
            for age in ages:
                prev_due = False
                for deviation in deviations:
                    judgement = recentre_call(
                        r, deviation, half_width, age,
                        breaker=breaker, booked=booked)
                    r.check("recentre_due_monotone_in_deviation",
                            judgement.due or not prev_due,
                            f"hw={half_width} age={age} "
                            f"dev={deviation} breaker={breaker} "
                            f"booked={booked}")
                    prev_due = judgement.due
                    due_by_age.setdefault(deviation, []).append(
                        judgement.due)
            for deviation, dues in due_by_age.items():
                r.check("recentre_due_monotone_in_age",
                        dues == sorted(dues),
                        f"hw={half_width} dev={deviation} "
                        f"breaker={breaker} booked={booked} "
                        f"dues={dues}")


def check_recentre_fees_grid(r, reduced):
    """Fees guard: defers only the soft trigger, never the
    hard override, max age or a breaker booking; due-ness
    monotone in fees accrued, anti-monotone in keeper cost."""
    half_widths = [50, 100] if reduced else [1, 20, 30, 50, 67, 100]
    deviations = [0, Fraction(29, 2), 15, 25, Fraction(75, 2),
                  50, 100]
    ages = [0, 1_799, 1_800, 86_399, 86_400]
    fee_pairs = [(None, None), (0, 0), (0, 1), (99, 100),
                 (100, 100), (101, 100), (10**12, 1),
                 (1, 10**12)]
    for half_width in half_widths:
        for deviation in deviations:
            for age in ages:
                for fees, cost in fee_pairs:
                    recentre_call(r, deviation, half_width, age,
                                  fees=fees, cost=cost)
                    recentre_call(r, deviation, half_width, age,
                                  breaker=True, booked=True,
                                  fees=fees, cost=cost)
    # Paired monotonicity at the genesis soft trigger.
    prev_due = False
    for fees in [0, 1, 50, 99, 100, 101, 10**6]:
        judgement = recentre_call(r, 25, 50, 3_600,
                                  fees=fees, cost=100)
        r.check("recentre_due_monotone_in_fees",
                judgement.due or not prev_due, f"fees={fees}")
        prev_due = judgement.due
    prev_due = True
    for cost in [0, 1, 50, 100, 101, 10**6]:
        judgement = recentre_call(r, 25, 50, 3_600,
                                  fees=100, cost=cost)
        r.check("recentre_due_antitone_in_keeper_cost",
                prev_due or not judgement.due, f"cost={cost}")
        prev_due = judgement.due
    # Measured: the guard can defer a soft trigger from the
    # end of the minimum interval until the max-age deadline
    # and no longer -- at 86,400 s the same fees/cost pair is
    # due by max_age however far fees lag cost.
    deferred = recentre_call(r, 25, 50, SPEC_MAX_CENTRE_AGE - 1,
                             fees=0, cost=10**12)
    deadline = recentre_call(r, 25, 50, SPEC_MAX_CENTRE_AGE,
                             fees=0, cost=10**12)
    r.check("measured_fees_guard_bounded_by_max_age",
            deferred.reason == "deferred_fees"
            and deadline.reason == "max_age" and deadline.due,
            f"deferred={deferred.reason} deadline={deadline.reason}")
    r.measure_max("measured_fees_guard_max_deferral_seconds",
                  SPEC_MAX_CENTRE_AGE - SPEC_MIN_INTERVAL,
                  "soft trigger deferred from 1,800 s to the "
                  "86,400 s max-age deadline")


def check_recentre_boundaries(r, reduced):
    """Exact one-step flips at every boundary, direction and
    scale invariance, and the measured age-fuzz windows."""
    # Deviation flips at the observed trigger and hard
    # thresholds (half a bp below vs exactly at), genesis
    # terms, past the interval, no guard figures.
    probe = recentre_call(r, 0, 50, 3_600)
    for threshold, at_reason in ((probe.trigger_bps, "trigger"),
                                 (probe.hard_bps, "hard_deviation")):
        below = recentre_call(r, threshold - Fraction(1, 2), 50, 3_600)
        at = recentre_call(r, threshold, 50, 3_600)
        r.check("recentre_deviation_boundary_flip",
                at.reason == at_reason and at.due
                and below.reason != at_reason,
                f"threshold={threshold} below={below.reason} "
                f"at={at.reason}")
    # Age flips: minimum interval (soft trigger), max age
    # (quiet centre), breaker refresh (booked, quiet).
    flips = [
        (dict(deviation_bps=25, half_width=50), 1_799, 1_800,
         "min_interval", "trigger"),
        (dict(deviation_bps=0, half_width=50), 86_399, 86_400,
         "not_due", "max_age"),
        (dict(deviation_bps=0, half_width=50, breaker=True,
              booked=True), 3_599, 3_600,
         "breaker_hold", "breaker_stress"),
    ]
    for kwargs, before_age, at_age, before_reason, at_reason in flips:
        before = recentre_call(r, age=before_age, **kwargs)
        at = recentre_call(r, age=at_age, **kwargs)
        r.check("recentre_age_boundary_flip",
                before.reason == before_reason and not before.due
                and at.reason == at_reason and at.due,
                f"{kwargs} {before_age}:{before.reason} "
                f"{at_age}:{at.reason}")
    # Fees flip: one cent below cost defers, at cost is due.
    below = recentre_call(r, 25, 50, 3_600, fees=99, cost=100)
    at = recentre_call(r, 25, 50, 3_600, fees=100, cost=100)
    r.check("recentre_fees_boundary_flip",
            below.reason == "deferred_fees"
            and at.reason == "trigger" and at.due,
            f"below={below.reason} at={at.reason}")
    # Direction and scale invariance: the same deviation
    # magnitude up or down, and centre/oracle scaled by any
    # factor, judge identically (exact rational arithmetic).
    for deviation in [0, Fraction(1, 3), 15, 25, Fraction(75, 2),
                      50, 1_000, 9_999]:
        up = recentre_call(r, deviation, 50, 3_600)
        down = recentre_call(r, deviation, 50, 3_600, direction=-1)
        scaled = recentre_call(r, deviation, 50, 3_600, scale=97)
        r.check("recentre_direction_scale_invariance",
                up == down == scaled,
                f"dev={deviation} up={up.reason} "
                f"down={down.reason} scaled={scaled.reason}")
    # Measured age fuzz (section 15: `now` fuzzed by about
    # 600 s): each age boundary flips exactly once inside a
    # +/-600 s window, so a centre whose true age is up to
    # 600 s short of a boundary can be judged past it, and
    # one up to 600 s past it can be judged short of it.
    # The judgement is a step function of asserted age; the
    # fuzz moves the step, it does not soften it.
    for kwargs, boundary in (
            (dict(deviation_bps=25, half_width=50), 1_800),
            (dict(deviation_bps=0, half_width=50), 86_400),
            (dict(deviation_bps=0, half_width=50, breaker=True,
                  booked=True), 3_600)):
        dues = [recentre_call(r, age=age, **kwargs).due
                for age in range(boundary - 600, boundary + 601, 60)]
        flips_seen = sum(1 for a, b in zip(dues, dues[1:], strict=False) if a != b)
        r.check("measured_age_fuzz_single_flip",
                flips_seen == 1 and not dues[0] and dues[-1],
                f"boundary={boundary} dues={dues}")
        r.measure_max("measured_age_fuzz_window_seconds", 600,
                      f"asserted age within 600 s of the "
                      f"{boundary} s boundary can flip the "
                      "judgement (section 15 TWAP freshness)")
    # Measured degenerate regimes, named (audit P3 fixed):
    # at half-width 1 bp the 25 bps effective floor gives
    # soft 15 / hard 18.75, so a 1 bp deviation is not_due
    # and a breaker hold -- no emergency is trapped; at
    # half-width 100 bps trigger and hard coincide at 50,
    # so the soft reason never fires and 49.5 bps is
    # simply not due.
    narrow = recentre_call(r, 1, 1, 3_600)
    narrow_breaker = recentre_call(r, 1, 1, 0, breaker=True,
                                   booked=True)
    wide_below = recentre_call(r, Fraction(99, 2), 100, 3_600)
    wide_at = recentre_call(r, 50, 100, 3_600)
    r.check("measured_degenerate_regime_judgements",
            narrow.reason == "not_due"
            and narrow_breaker.reason == "breaker_hold"
            and wide_below.reason == "not_due"
            and wide_at.reason == "hard_deviation",
            f"narrow={narrow.reason} "
            f"narrow_breaker={narrow_breaker.reason} "
            f"wide_below={wide_below.reason} wide_at={wide_at.reason}")
    r.measure_min("measured_narrow_pool_hard_override_bps",
                  narrow.hard_bps,
                  "half-width 1 bp: hard override at 18.75 bps "
                  "vs 15 bps floored trigger (audit P3 floor)")


# ----------------------------------------------------------------
# Claim judges: relational wrappers and grids (sections 16/17)
# ----------------------------------------------------------------

def claim_relations(r, prefix, judgement, value, threshold,
                    max_age, age, where):
    """Spec relations for one claim judgement: reported
    threshold/age are the spec literals, the reported
    claimable is the exact value floored, each reason
    implies its spec condition, and the spec precedence
    (zero, then threshold, then max age) holds."""
    r.check(f"{prefix}_reported_thresholds",
            judgement.threshold == threshold
            and judgement.max_unclaimed_age_seconds == max_age,
            where)
    reported = judgement.claimable
    r.check(f"{prefix}_reported_value_floored",
            reported <= value < reported + 1
            and type(reported) is int,
            f"{where} value={value} reported={reported}")
    r.check(f"{prefix}_reason_known",
            judgement.reason in CLAIM_DUE_REASONS
            | CLAIM_NOT_DUE_REASONS
            and judgement.due
            == (judgement.reason in CLAIM_DUE_REASONS),
            where)
    reason = judgement.reason
    if reason == "zero":
        implied = value == 0
    elif reason == "threshold":
        implied = value >= threshold
    elif reason == "max_age":
        implied = (0 < value < threshold and age is not None
                   and age >= max_age)
    else:  # not_due
        implied = (0 < value < threshold
                   and (age is None or age < max_age))
    r.check(f"{prefix}_reason_implies_spec", implied,
            f"{where} reason={reason} value={value} age={age}")
    if value == 0:
        expected = "zero"
    elif value >= threshold:
        expected = "threshold"
    elif age is not None and age >= max_age:
        expected = "max_age"
    else:
        expected = "not_due"
    r.check(f"{prefix}_reason_precedence",
            reason == expected,
            f"{where} reason={reason} expected={expected} "
            f"value={value} age={age}")
    if value == 0:
        r.check(f"{prefix}_zero_never_due", not judgement.due,
                where)
    return judgement


def insurance_call(r, base, quote, rate_num, rate_den, age=None):
    judgement = insurance.judge(base, quote, rate_num, rate_den,
                                unclaimed_age_seconds=age)
    # The spec's value definition (section 16): base cents at
    # the booked centre rate plus quote cents, exact.
    value = Fraction(base * rate_num, rate_den) + quote
    adapted = _ClaimView(judgement.claimable_value_quote_cents,
                         judgement.threshold_quote_cents,
                         judgement.max_unclaimed_age_seconds,
                         judgement.due, judgement.reason)
    claim_relations(r, "insurance", adapted, value,
                    SPEC_INSURANCE_THRESHOLD,
                    SPEC_MAX_UNCLAIMED_AGE, age,
                    f"base={base} quote={quote} "
                    f"rate={rate_num}/{rate_den} age={age}")
    return judgement


def keeper_call(r, base, quote, rate_num, rate_den, age=None):
    judgement = attributed.judge_recentre_keeper_claim(
        base, quote, rate_num, rate_den, unclaimed_age_seconds=age)
    value = Fraction(base * rate_num, rate_den) + quote
    claim_relations(r, "keeper", judgement, value,
                    SPEC_KEEPER_THRESHOLD,
                    SPEC_MAX_UNCLAIMED_AGE, age,
                    f"base={base} quote={quote} "
                    f"rate={rate_num}/{rate_den} age={age}")
    return judgement


def sats_call(r, sats, age=None, max_age=SPEC_MAX_UNCLAIMED_AGE):
    judgement = attributed.judge_sats_claim(
        sats, unclaimed_age_seconds=age,
        max_unclaimed_age_seconds=max_age)
    claim_relations(r, "sats", judgement, Fraction(sats),
                    SPEC_SATS_THRESHOLD, max_age, age,
                    f"sats={sats} age={age} max_age={max_age}")
    return judgement


class _ClaimView:
    """Field-name adapter so section 16's judgement (whose
    reported value is named claimable_value_quote_cents) is
    judged by the same relations as section 17's."""

    def __init__(self, claimable, threshold, max_age, due, reason):
        self.claimable = claimable
        self.threshold = threshold
        self.max_unclaimed_age_seconds = max_age
        self.due = due
        self.reason = reason


def check_claim_grids(r, reduced):
    """Amount x rate x age grids for the two in-kind claim
    judges and amount x age x max-age for the sats judge,
    with monotonicity sweeps and exact boundary flips."""
    rates = [(1, 1), (3, 2), (1, 3), (108, 100), (1, 1_000_000),
             (1_000_000, 1), (9_999, 10_000)]
    ages = [None, 0, SPEC_MAX_UNCLAIMED_AGE - 1,
            SPEC_MAX_UNCLAIMED_AGE, 10**12]
    amounts = [0, 1, 100, 3_333, 4_999, 5_000, 9_999, 10_000,
               30_000, 10**12]
    if reduced:
        rates = rates[:4]
        amounts = [0, 1, 4_999, 5_000, 9_999, 10_000]
    for base in amounts:
        for quote in amounts:
            for rate_num, rate_den in rates:
                for age in ages:
                    insurance_call(r, base, quote,
                                   rate_num, rate_den, age)
                    keeper_call(r, base, quote,
                                rate_num, rate_den, age)
    # Cross-judge consistency (sections 16 vs 17): same
    # amounts and rate, no age asserted -- the keeper's
    # 5,000-cent threshold fires strictly before insurance's
    # 10,000, and insurance due implies keeper due.
    for quote in range(0, 20_001, 250 if not reduced else 1_000):
        ins = insurance_call(r, 0, quote, 1, 1)
        keep = keeper_call(r, 0, quote, 1, 1)
        r.check("claim_cross_judge_consistency",
                keep.due or not ins.due,
                f"quote={quote} insurance={ins.reason} "
                f"keeper={keep.reason}")
    # Monotone sweeps: due flips at most once as the amount
    # grows, and the flip is exactly at the spec threshold.
    for call, threshold, name in (
            (lambda q: insurance_call(r, 0, q, 1, 1),
             SPEC_INSURANCE_THRESHOLD, "insurance"),
            (lambda q: keeper_call(r, 0, q, 1, 1),
             SPEC_KEEPER_THRESHOLD, "keeper")):
        step = 100 if not reduced else 500
        prev_due, first_due = False, None
        for quote in range(0, 2 * threshold + 1, step):
            judgement = call(quote)
            r.check(f"{name}_due_monotone_in_amount",
                    judgement.due or not prev_due,
                    f"quote={quote}")
            if judgement.due and first_due is None:
                first_due = quote
            prev_due = judgement.due
        r.check(f"{name}_threshold_flip_exact",
                first_due == threshold
                and not call(threshold - 1).due
                and call(threshold).due,
                f"first_due={first_due} threshold={threshold}")
    # Fractional value at the boundary: rate 1/3, base
    # 29,999 is 9,999.66.. (reported 9,999, not due), base
    # 30,000 is exactly 10,000 (due); rate 3/2, base 6,666
    # is 9,999 and 6,667 is 10,000.5 (reported 10,000, due).
    frac_cases = [(29_999, 1, 3, 9_999, False),
                  (30_000, 1, 3, 10_000, True),
                  (6_666, 3, 2, 9_999, False),
                  (6_667, 3, 2, 10_000, True)]
    for base, rate_num, rate_den, reported, due in frac_cases:
        judgement = insurance_call(r, base, 0, rate_num, rate_den)
        r.check("insurance_fractional_boundary",
                judgement.claimable_value_quote_cents == reported
                and judgement.due == due,
                f"base={base} rate={rate_num}/{rate_den} "
                f"reported={judgement.claimable_value_quote_cents}")
    # Age flips and the age assertion: one second short of
    # 30 days is not due, at 30 days a single cent is due by
    # age alone, and with no age asserted it never is.
    for call, name in ((lambda age: insurance_call(r, 0, 1, 1, 1, age),
                        "insurance"),
                       (lambda age: keeper_call(r, 0, 1, 1, 1, age),
                        "keeper"),
                       (lambda age: sats_call(r, 1, age), "sats")):
        before = call(SPEC_MAX_UNCLAIMED_AGE - 1)
        at = call(SPEC_MAX_UNCLAIMED_AGE)
        unasserted = call(None)
        r.check(f"{name}_age_boundary_flip",
                before.reason == "not_due"
                and at.reason == "max_age" and at.due
                and unasserted.reason == "not_due",
                f"before={before.reason} at={at.reason} "
                f"unasserted={unasserted.reason}")
    # Sats grid: amounts around the threshold, ages around
    # both maximum ages, and caller-supplied maximum ages.
    sats_amounts = [0, 1, 99_999, 100_000, 100_001, 10**15]
    sats_ages = [None, 0, SPEC_MAX_UNCLAIMED_AGE - 1,
                 SPEC_MAX_UNCLAIMED_AGE,
                 SPEC_LP_MAX_UNCLAIMED_AGE - 1,
                 SPEC_LP_MAX_UNCLAIMED_AGE, 10**12]
    for max_age in (SPEC_MAX_UNCLAIMED_AGE,
                    SPEC_LP_MAX_UNCLAIMED_AGE):
        for sats in sats_amounts:
            for age in sats_ages:
                sats_call(r, sats, age, max_age)
    # The unallocated-LP reminder: at 30 days a small holder
    # balance is not due under the 365-day rule, though the
    # same balance and age are due under the 30-day rule.
    lp = sats_call(r, 1, SPEC_MAX_UNCLAIMED_AGE,
                   SPEC_LP_MAX_UNCLAIMED_AGE)
    professional = sats_call(r, 1, SPEC_MAX_UNCLAIMED_AGE)
    lp_at = sats_call(r, 1, SPEC_LP_MAX_UNCLAIMED_AGE,
                      SPEC_LP_MAX_UNCLAIMED_AGE)
    r.check("sats_lp_reminder_age",
            lp.reason == "not_due"
            and professional.reason == "max_age"
            and lp_at.reason == "max_age",
            f"lp={lp.reason} professional={professional.reason} "
            f"lp_at={lp_at.reason}")
    # Measured: the sats judge accepts any positive maximum
    # age the caller passes -- it does not restrict the
    # caller to the two section 17 values, so a caller
    # passing 1 second makes 1 sat due at age 1. Advisory
    # only (it gates nothing), but the cadence is exactly
    # as strong as the caller's parameter.
    eager = sats_call(r, 1, 1, max_age=1)
    r.check("measured_sats_caller_max_age_unrestricted",
            eager.reason == "max_age" and eager.due,
            f"max_age=1 age=1 reason={eager.reason}")
    r.measure_min("measured_sats_smallest_accepted_max_age", 1,
                  "judge_sats_claim accepts max_age=1 s; only "
                  "the section 17 callers pass 30/365 days")
    # Measured sub-cent value: 1 base cent at rate 1/1,000,000
    # is worth 0.000001 quote cents -- reported claimable
    # floors to 0, yet the reason is not "zero" (the amounts
    # are nonzero) and an asserted 30-day age makes it due
    # with a reported claimable of 0.
    for call, name in (
            (lambda age: insurance_call(r, 1, 0, 1, 1_000_000, age),
             "insurance"),
            (lambda age: keeper_call(r, 1, 0, 1, 1_000_000, age),
             "keeper")):
        quiet = call(None)
        aged = call(SPEC_MAX_UNCLAIMED_AGE)
        reported = getattr(quiet, "claimable",
                           getattr(quiet,
                                   "claimable_value_quote_cents",
                                   None))
        r.check(f"measured_{name}_subcent_reported_zero",
                reported == 0 and quiet.reason == "not_due"
                and aged.reason == "max_age" and aged.due,
                f"{name} reported={reported} quiet={quiet.reason} "
                f"aged={aged.reason}")
    r.measure_max("measured_subcent_value_due_by_age",
                  Fraction(1, 1_000_000),
                  "quote cents of value due by asserted age "
                  "with reported claimable 0")
    # Zero never due, however old, at any rate (also covered
    # in the grid; named here at the extremes).
    for age in (None, 0, SPEC_MAX_UNCLAIMED_AGE, 10**18):
        r.check("claim_zero_never_due_named",
                insurance_call(r, 0, 0, 10**12, 1, age).reason
                == "zero"
                and keeper_call(r, 0, 0, 1, 10**12, age).reason
                == "zero"
                and sats_call(r, 0, age).reason == "zero",
                f"age={age}")
    # Advisory gates nothing: below-threshold judgements
    # return a judgement (they do not refuse), and repeated
    # calls are identical -- the judges are pure.
    first = insurance_call(r, 0, 1, 1, 1)
    second = insurance_call(r, 0, 1, 1, 1)
    r.check("claim_advisory_pure_and_ungated",
            first == second and not first.due
            and sats_call(r, 1) == sats_call(r, 1)
            and recentre_call(r, 0, 50, 0)
            == recentre_call(r, 0, 50, 0),
            "below-threshold judgement returned, deterministic")


# ----------------------------------------------------------------
# Malformed input: every field of every judge refuses whole
# ----------------------------------------------------------------

def _refuses(r, kind, error_type, call):
    try:
        call()
    except error_type:
        r.refuse(kind)
        return
    except Exception as exc:  # wrong refusal type is a failure
        r.check("malformed_refused_with_policy_error", False,
                f"{kind} raised {type(exc).__name__}: {exc}")
        return
    r.check("malformed_refused", False, f"{kind} did not refuse")


def check_malformed(r, reduced):
    bad_ints = [True, False, 1.5, "100", None, [1], {"x": 1}]
    # Re-centring judge.
    good = dict(centre_num=10_000, centre_den=1, oracle_num=10_000,
                oracle_den=1, half_width_bps=50,
                centre_age_seconds=3_600)
    for field in ("centre_num", "centre_den", "oracle_num",
                  "oracle_den"):
        for bad in bad_ints + [0, -1]:
            kwargs = {**good, field: bad}
            _refuses(r, "recentre_rate_malformed",
                     recentre.RecentringPolicyError,
                     lambda kwargs=kwargs: recentre.judge(**kwargs))
    for bad in bad_ints + [0, -1, 10_000, 10**12]:
        kwargs = {**good, "half_width_bps": bad}
        _refuses(r, "recentre_half_width_malformed",
                 recentre.RecentringPolicyError,
                 lambda kwargs=kwargs: recentre.judge(**kwargs))
    for bad in bad_ints + [-1]:
        kwargs = {**good, "centre_age_seconds": bad}
        _refuses(r, "recentre_age_malformed",
                 recentre.RecentringPolicyError,
                 lambda kwargs=kwargs: recentre.judge(**kwargs))
    for field in ("breaker_active", "centre_booked_during_breaker"):
        for bad in (1, 0, "yes", None, 1.0):
            kwargs = {**good, field: bad}
            _refuses(r, "recentre_flag_malformed",
                     recentre.RecentringPolicyError,
                     lambda kwargs=kwargs: recentre.judge(**kwargs))
    # Half a fees guard is a caller bug, either half.
    for fees, cost in ((100, None), (None, 100)):
        kwargs = {**good, "fees_accrued_cents": fees,
                  "keeper_cost_cents": cost}
        _refuses(r, "recentre_fees_pair_malformed",
                 recentre.RecentringPolicyError,
                 lambda kwargs=kwargs: recentre.judge(**kwargs))
    for fees, cost in [(bad, 100) for bad in bad_ints[2:] + [-1]] \
            + [(100, bad) for bad in bad_ints[2:] + [-1]] \
            + [(True, 100), (100, False)]:
        kwargs = {**good, "fees_accrued_cents": fees,
                  "keeper_cost_cents": cost}
        _refuses(r, "recentre_fees_malformed",
                 recentre.RecentringPolicyError,
                 lambda kwargs=kwargs: recentre.judge(**kwargs))
    # Insurance judge.
    for base, quote in [(bad, 0) for bad in bad_ints + [-1]] \
            + [(0, bad) for bad in bad_ints + [-1]]:
        _refuses(r, "insurance_amount_malformed",
                 insurance.InsuranceClaimPolicyError,
                 lambda b=base, q=quote: insurance.judge(b, q, 1, 1))
    for rate_num, rate_den in [(bad, 1) for bad in bad_ints + [0, -1]] \
            + [(1, bad) for bad in bad_ints + [0, -1]]:
        _refuses(r, "insurance_rate_malformed",
                 insurance.InsuranceClaimPolicyError,
                 lambda n=rate_num, d=rate_den:
                 insurance.judge(1, 1, n, d))
    for bad in [b for b in bad_ints if b is not None] + [-1]:
        _refuses(r, "insurance_age_malformed",
                 insurance.InsuranceClaimPolicyError,
                 lambda bad=bad: insurance.judge(
                     1, 1, 1, 1, unclaimed_age_seconds=bad))
    # Attributed judges.
    for bad in bad_ints + [-1]:
        _refuses(r, "sats_amount_malformed",
                 attributed.AttributedClaimPolicyError,
                 lambda bad=bad: attributed.judge_sats_claim(bad))
    for bad in bad_ints + [0, -1]:
        _refuses(r, "sats_max_age_malformed",
                 attributed.AttributedClaimPolicyError,
                 lambda bad=bad: attributed.judge_sats_claim(
                     1, max_unclaimed_age_seconds=bad))
    for bad in [b for b in bad_ints if b is not None] + [-1]:
        _refuses(r, "sats_age_malformed",
                 attributed.AttributedClaimPolicyError,
                 lambda bad=bad: attributed.judge_sats_claim(
                     1, unclaimed_age_seconds=bad))
        _refuses(r, "keeper_age_malformed",
                 attributed.AttributedClaimPolicyError,
                 lambda bad=bad:
                 attributed.judge_recentre_keeper_claim(
                     1, 1, 1, 1, unclaimed_age_seconds=bad))
    for base, quote in [(bad, 0) for bad in bad_ints + [-1]] \
            + [(0, bad) for bad in bad_ints + [-1]]:
        _refuses(r, "keeper_amount_malformed",
                 attributed.AttributedClaimPolicyError,
                 lambda b=base, q=quote:
                 attributed.judge_recentre_keeper_claim(b, q, 1, 1))
    for rate_num, rate_den in [(bad, 1) for bad in bad_ints + [0, -1]] \
            + [(1, bad) for bad in bad_ints + [0, -1]]:
        _refuses(r, "keeper_rate_malformed",
                 attributed.AttributedClaimPolicyError,
                 lambda n=rate_num, d=rate_den:
                 attributed.judge_recentre_keeper_claim(1, 1, n, d))


def run_all(reduced=False):
    r = Results()
    check_recentre_constants(r)
    check_recentre_half_width_exhaustive(r, reduced)
    check_recentre_grid(r, reduced)
    check_recentre_fees_grid(r, reduced)
    check_recentre_boundaries(r, reduced)
    check_claim_grids(r, reduced)
    check_malformed(r, reduced)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD cadence-judge property verification "
          "(oracle: DECISIONS.md sections 11, 15, 16, 17; "
          "spec literals for thresholds, ages and reason "
          "precedence; no judge formula reimplemented as its "
          "own oracle)")
    for name in sorted(r.counts):
        line = f"  {name}: {r.counts[name]} checks"
        if name in r.worst:
            value, where = r.worst[name]
            line += f", worst measured {_fmt(value)} at {where}"
        if name in r.worst_max:
            value, where = r.worst_max[name]
            line += f", worst measured max {_fmt(value)} at {where}"
        if name in r.worst_min:
            value, where = r.worst_min[name]
            line += f", worst measured min {_fmt(value)} at {where}"
        print(line)
    measured_only = (set(r.worst) | set(r.worst_max) | set(r.worst_min)) \
        - set(r.counts)
    for name in sorted(measured_only):
        for label, table in (("worst measured", r.worst),
                             ("worst measured max", r.worst_max),
                             ("worst measured min", r.worst_min)):
            if name in table:
                value, where = table[name]
                print(f"  {name}: {label} {_fmt(value)} at {where}")
    for kind in sorted(r.refusals):
        print(f"  refusals[{kind}]: {r.refusals[kind]} "
              "(counted separately, not property passes)")
    print(f"  TOTAL: {total} checks, {len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures:
            print(f"FAIL {name}: {counterexample}", file=sys.stderr)
        return 1
    print("All properties hold on the grid. Honest limits: property "
          "verification over a grid is not a formal proof and not "
          "an independent audit (Phase 3); the judges' inputs "
          "(oracle rate, centre age, breaker flag, fees/cost, "
          "unclaimed ages) are caller assertions, with age fuzz "
          "of about 600 s moving each age boundary's step; the "
          "claim judges are advisory and gate nothing; "
          "destination binding, keeper pay and the bound "
          "layer's partial enforcement are outside these "
          "modules.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
