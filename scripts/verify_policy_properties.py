#!/usr/bin/env python3
"""Exhaustive property verification of the SFD policy judges:
adversarial input types, judgement integrity and purity.

Phase 3 preparation (ROADMAP.md: formal verification), twelfth
part, done locally ahead of that phase and mirroring
scripts/verify_cadence_properties.py and its predecessors. This
is property verification over broad deterministic grids -- it
is NOT a formal proof and NOT an independent audit; both
Phase 3 audits and any mainnet step remain future and
owner-gated.

The subjects are the three pure policy-judge modules:

- prototype/recentre_policy.py (DECISIONS.md sections 11
  and 15): soft trigger clamp(50% of the effective CL
  half-width, 15 bps, 50 bps), hard override min(50 bps,
  75% of the effective half-width), the effective
  half-width floored at 25 bps (2026-12-17 adversarial
  audit P3, TASK-06: pre-fix, half-widths 1..19 bps had
  the hard override below the 15 bps floored soft trigger
  -- 0.75 bps at a 1 bp half-width -- so an emergency
  deviation could sit trapped in breaker_hold; with the
  floor every half-width up to 25 bps judges at soft 15 /
  hard 18.75 bps and hard >= soft everywhere), 24 h
  maximum centre age, 30 min minimum interval,
  fees-vs-cost guard, breaker stress-tier rule (refresh
  at min(soft trigger, hard override)).
- prototype/insurance_claim_policy.py (section 16): due at
  10,000 quote cents of claimable value at the booked centre
  or a 30-day-old oldest unclaimed accrual; zero never due.
- prototype/attributed_claim_policy.py (section 17): sats
  claims due at 100,000 sats or 30 days (365-day reminder
  for the unallocated-LP holder), the re-centring keeper's
  cents due at 5,000 quote cents at the booked centre or
  30 days; zero never due.

The sixth part (verify_cadence_properties.py, 523,381 checks)
already verifies these judges' decision logic as spec-level
relations: monotonicity, reason precedence, exact boundary
flips over the full grids. This part verifies the angles a
decision grid does not reach, with the specification (the
DECISIONS.md sections above and the module docstrings) as
oracle, never a judge formula reimplemented as its own
oracle:

- Adversarial malformed input at every parameter position:
  equal-valued type flips (float/Decimal/Fraction/int-subclass
  for an int, 1/0/"true" for a bool), bool for an int, strings,
  bytes, containers, NaN/infinity, objects whose __repr__ or
  __eq__ raises, a 100,000-character string, a 100,000-element
  list, and ints with 5,000 digits. Every one must refuse
  whole with exactly the module's own error type -- no leaked
  TypeError/AttributeError/ValueError/RuntimeError -- and the
  error message must stay bounded and name the parameter.
- Judgement integrity: a judgement is a spec-shaped value.
  Forged or type-flipped direct construction (due=1, an
  unknown reason, due contradicting reason, a float claimable
  equal to an int, a threshold no section uses, a reason its
  own claimable/deviation contradicts under the section 11
  precedence) must refuse with the module's error; genuine
  judgements are frozen, hashable, equal by value, and survive
  an asdict round trip, while a tampered asdict refuses.
  These modules serialize no state and keep no journal, so
  there is no journal replay to forge; the judgement value
  itself is the only artefact a caller can carry away.
- Exact rational intervals: the reported claimable is the
  exact spec value (base cents at the centre rate plus quote
  cents) floored, judged as claimable <= value < claimable+1
  over amount x rate grids including huge and sub-cent rates;
  the reported deviation satisfies the cross-multiplied
  integer identity of its spec definition.
- Exact one-step boundary flips (+-1 sat, +-1 second,
  threshold -/+ 1/k of a cent for many k, trigger/hard
  deviation points computed by hand), cross-judge relations
  between sections 16 and 17, purity/determinism/refusal
  atomicity (a malformed call changes nothing; the next valid
  call answers exactly as before; module constants never
  move), and huge-but-valid inputs (10**100000 sats) judged
  exactly with a bounded repr.

Defects found by this verification and fixed in the three
modules, each with regression tests: (1) error messages
rendered the malformed value with a bare repr, so an object
whose __repr__ raises leaked that foreign exception instead
of the module's error, and a negative int with more than
4,300 digits leaked ValueError from the int-to-string digit
limit (a huge string/container would also have built an
unbounded message); messages now render values bounded and
failure-proof. (2) The judgement dataclasses accepted any
field values, so a forged judgement (due="yes", an unknown
reason, a negative claimable, a float threshold) travelled
as if judged; construction now validates the spec shape and
refuses with the module's error, and repr is bounded so a
huge-but-valid claimable cannot crash a log line.

Honest scope: the judges are pure and their inputs are caller
assertions -- oracle rate, ages, breaker flags and fee
figures are not authenticated here; destination binding
(section 17), keeper pay (section 14) and the bound layer's
section 15 enforcement are outside these modules. Signet/test
design only: no mainnet, no token, no real funds.

Usage: python3 scripts/verify_policy_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import dataclasses
import inspect
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prototype"))

import attributed_claim_policy as attributed  # noqa: E402
import insurance_claim_policy as insurance  # noqa: E402
import recentre_policy as recentre  # noqa: E402

# Specification literals, by hand from DECISIONS.md sections
# 11, 15, 16 and 17.
SPEC_SATS_THRESHOLD = 100_000
SPEC_KEEPER_THRESHOLD = 5_000
SPEC_INSURANCE_THRESHOLD = 10_000
SPEC_MAX_UNCLAIMED_AGE = 30 * 24 * 3600
SPEC_LP_MAX_UNCLAIMED_AGE = 365 * 24 * 3600
SPEC_TRIGGER_FLOOR = Fraction(15)
SPEC_TRIGGER_CAP = Fraction(50)
SPEC_HARD_CAP = Fraction(50)
# Audit P3 effective-half-width floor: thresholds computed
# as if the half-width were at least 25 bps, so the hard
# override never falls below 75% of 25 = 18.75 bps.
SPEC_MIN_EFFECTIVE_HALF_WIDTH = 25
SPEC_HARD_FLOOR = Fraction(75, 4)
SPEC_MAX_CENTRE_AGE = 24 * 3600
SPEC_MIN_INTERVAL = 30 * 60
SPEC_BREAKER_CENTRE_MAX_AGE = 3600
MAX_MESSAGE_LEN = 200
MAX_REPR_LEN = 200


class Results:
    """Per-property check counts, worst measured values, failures.

    Refusals are counted separately (self.refusals) and never
    counted as passes of a property."""

    def __init__(self):
        self.counts = {}
        self.worst_max = {}
        self.worst_min = {}
        self.refusals = {}
        self.failures = []

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok:
            self.failures.append((name, counterexample))

    def measure_max(self, name, value, where):
        if name not in self.worst_max or value > self.worst_max[name][0]:
            self.worst_max[name] = (value, where)

    def measure_min(self, name, value, where):
        if name not in self.worst_min or value < self.worst_min[name][0]:
            self.worst_min[name] = (value, where)

    def refusal(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1


# ----------------------------------------------------------------
# Hostile values
# ----------------------------------------------------------------

class _BadRepr:
    def __repr__(self):
        raise RuntimeError("hostile repr")


class _BadEq:
    def __eq__(self, other):
        raise RuntimeError("hostile eq")

    __hash__ = object.__hash__


class _IntSub(int):
    pass


class _FractionSub(Fraction):
    pass


def _hostile_int_values():
    """Values that must refuse wherever a strict int is due,
    including equal-valued type flips of 0/1."""
    return [
        ("bool_true", True), ("bool_false", False),
        ("float_one", 1.0), ("float_zero", 0.0),
        ("float_nan", float("nan")), ("float_inf", float("inf")),
        ("str_digits", "100000"), ("str_empty", ""),
        ("bytes", b"1"), ("none", None),
        ("decimal", Decimal(1)), ("fraction", Fraction(1)),
        ("int_subclass", _IntSub(1)),
        ("list", [1]), ("dict", {"a": 1}), ("set", {1}),
        ("tuple", (1,)),
        ("bad_repr", _BadRepr()), ("bad_eq", _BadEq()),
        ("huge_str", "x" * 100_000),
        ("huge_list", [0] * 100_000),
        ("negative", -1),
        ("huge_negative", -(10 ** 5000)),
    ]


def _hostile_bool_values():
    return [
        ("int_one", 1), ("int_zero", 0),
        ("float_one", 1.0), ("str_true", "true"),
        ("none", None), ("int_subclass", _IntSub(1)),
        ("bad_repr", _BadRepr()), ("bad_eq", _BadEq()),
        ("huge_str", "x" * 100_000),
    ]


def _expect_refusal(r, kind, error_type, param_name, call, label):
    """The call must refuse with exactly error_type, a bounded
    message naming the parameter; counted as a refusal, and
    the no-leak/bounded/named properties as checks."""
    try:
        result = call()
    except Exception as exc:  # noqa: BLE001 - leak detection
        r.refusal(kind)
        r.check(kind + "_exact_error_type",
                type(exc) is error_type,
                f"{label}: leaked {type(exc).__name__}: {exc!r:.120}")
        message = str(exc)
        r.check(kind + "_message_bounded",
                len(message) <= MAX_MESSAGE_LEN,
                f"{label}: message {len(message)} chars")
        r.measure_max("measured_longest_error_message_chars",
                      Fraction(len(message)), f"{kind}/{label}")
        if param_name is not None:
            r.check(kind + "_message_names_parameter",
                    param_name in message,
                    f"{label}: message {message!r:.120}")
        return
    r.check(kind + "_exact_error_type", False,
            f"{label}: accepted, returned {result!r:.120}")


# ----------------------------------------------------------------
# Constants, error hierarchy, signatures
# ----------------------------------------------------------------

def check_constants_and_shape(r):
    r.check("constants",
            attributed.SATS_CLAIM_THRESHOLD_SATS == SPEC_SATS_THRESHOLD
            and attributed.RECENTRE_KEEPER_CLAIM_THRESHOLD_QUOTE_CENTS
            == SPEC_KEEPER_THRESHOLD
            and attributed.MAX_UNCLAIMED_AGE_SECONDS
            == SPEC_MAX_UNCLAIMED_AGE
            and attributed.UNALLOCATED_LP_MAX_UNCLAIMED_AGE_SECONDS
            == SPEC_LP_MAX_UNCLAIMED_AGE
            and insurance.CLAIM_THRESHOLD_QUOTE_CENTS
            == SPEC_INSURANCE_THRESHOLD
            and insurance.MAX_UNCLAIMED_AGE_SECONDS
            == SPEC_MAX_UNCLAIMED_AGE
            and recentre.TRIGGER_FLOOR_BPS == SPEC_TRIGGER_FLOOR
            and recentre.TRIGGER_CAP_BPS == SPEC_TRIGGER_CAP
            and recentre.HARD_CAP_BPS == SPEC_HARD_CAP
            and recentre.MIN_EFFECTIVE_HALF_WIDTH_BPS
            == SPEC_MIN_EFFECTIVE_HALF_WIDTH
            and recentre.MAX_CENTRE_AGE_SECONDS == SPEC_MAX_CENTRE_AGE
            and recentre.MIN_INTERVAL_SECONDS == SPEC_MIN_INTERVAL
            and recentre.BREAKER_CENTRE_MAX_AGE_SECONDS
            == SPEC_BREAKER_CENTRE_MAX_AGE)
    # Measured cross-section relations (not asserted by spec):
    r.measure_max("measured_insurance_over_keeper_threshold",
                  Fraction(SPEC_INSURANCE_THRESHOLD,
                           SPEC_KEEPER_THRESHOLD),
                  "section 16 threshold is twice section 17 keeper")
    errors = [attributed.AttributedClaimPolicyError,
              insurance.InsuranceClaimPolicyError,
              recentre.RecentringPolicyError]
    for error in errors:
        r.check("error_hierarchy",
                issubclass(error, Exception)
                and not issubclass(error, (ValueError, TypeError,
                                           KeyError)),
                f"{error.__name__} hierarchy")
    for i, left in enumerate(errors):
        for right in errors[i + 1:]:
            r.check("error_types_distinct",
                    not issubclass(left, right)
                    and not issubclass(right, left),
                    f"{left.__name__} vs {right.__name__}")
    # Signature shape: attributed ages are keyword-only (a
    # positional age is a caller bug the signature refuses);
    # insurance accepts its age positionally (measured
    # inconsistency between sections 16 and 17, harmless in
    # the bound layer which passes it by keyword).
    sig = inspect.signature(attributed.judge_sats_claim)
    r.check("signature_shape",
            sig.parameters["unclaimed_age_seconds"].kind
            is inspect.Parameter.KEYWORD_ONLY
            and sig.parameters["max_unclaimed_age_seconds"].kind
            is inspect.Parameter.KEYWORD_ONLY)
    sig = inspect.signature(
        attributed.judge_recentre_keeper_claim)
    r.check("signature_shape",
            sig.parameters["unclaimed_age_seconds"].kind
            is inspect.Parameter.KEYWORD_ONLY)
    sig = inspect.signature(insurance.judge)
    positional_age = sig.parameters["unclaimed_age_seconds"].kind \
        is inspect.Parameter.POSITIONAL_OR_KEYWORD
    r.measure_max("measured_insurance_age_positional",
                  Fraction(1 if positional_age else 0),
                  "insurance judge age positional, attributed "
                  "keyword-only")
    sig = inspect.signature(recentre.judge)
    r.check("signature_shape",
            sig.parameters["breaker_active"].default is False
            and sig.parameters["fees_accrued_cents"].default is None
            and sig.parameters["keeper_cost_cents"].default is None)


# ----------------------------------------------------------------
# Adversarial malformed matrix: every parameter position
# ----------------------------------------------------------------

def check_malformed_matrix(r, reduced):
    hostile = _hostile_int_values()
    if reduced:
        hostile = hostile[::3]
    # (kind, error, param, values, make_call)
    positions = []

    def add(kind, error, param, values, make):
        positions.append((kind, error, param, values, make))

    ae = attributed.AttributedClaimPolicyError
    ie = insurance.InsuranceClaimPolicyError
    re_ = recentre.RecentringPolicyError
    age_values = [(label, v) for label, v in hostile
                  if label != "none"]  # None age is legal
    positive_values = hostile + [("zero", 0)]

    add("sats_amount_malformed", ae, "claimable_sats", hostile,
        lambda v: attributed.judge_sats_claim(v))
    add("sats_age_malformed", ae, "unclaimed_age_seconds",
        age_values,
        lambda v: attributed.judge_sats_claim(
            1, unclaimed_age_seconds=v))
    add("sats_max_age_malformed", ae, "max_unclaimed_age_seconds",
        positive_values,
        lambda v: attributed.judge_sats_claim(
            1, max_unclaimed_age_seconds=v))
    add("keeper_base_malformed", ae, "base_claimable_cents",
        hostile,
        lambda v: attributed.judge_recentre_keeper_claim(v, 0, 1, 1))
    add("keeper_quote_malformed", ae, "quote_claimable_cents",
        hostile,
        lambda v: attributed.judge_recentre_keeper_claim(0, v, 1, 1))
    add("keeper_rate_num_malformed", ae, "centre_rate_num",
        positive_values,
        lambda v: attributed.judge_recentre_keeper_claim(1, 0, v, 1))
    add("keeper_rate_den_malformed", ae, "centre_rate_den",
        positive_values,
        lambda v: attributed.judge_recentre_keeper_claim(1, 0, 1, v))
    add("keeper_age_malformed", ae, "unclaimed_age_seconds",
        age_values,
        lambda v: attributed.judge_recentre_keeper_claim(
            1, 0, 1, 1, unclaimed_age_seconds=v))
    add("insurance_base_malformed", ie, "base_claimable_cents",
        hostile, lambda v: insurance.judge(v, 0, 1, 1))
    add("insurance_quote_malformed", ie, "quote_claimable_cents",
        hostile, lambda v: insurance.judge(0, v, 1, 1))
    add("insurance_rate_num_malformed", ie, "centre_rate_num",
        positive_values, lambda v: insurance.judge(1, 0, v, 1))
    add("insurance_rate_den_malformed", ie, "centre_rate_den",
        positive_values, lambda v: insurance.judge(1, 0, 1, v))
    add("insurance_age_malformed", ie, "unclaimed_age_seconds",
        age_values, lambda v: insurance.judge(1, 0, 1, 1, v))
    add("recentre_centre_num_malformed", re_, "centre_num",
        positive_values, lambda v: recentre.judge(v, 1, 1, 1, 50, 0))
    add("recentre_centre_den_malformed", re_, "centre_den",
        positive_values, lambda v: recentre.judge(1, v, 1, 1, 50, 0))
    add("recentre_oracle_num_malformed", re_, "oracle_num",
        positive_values, lambda v: recentre.judge(1, 1, v, 1, 50, 0))
    add("recentre_oracle_den_malformed", re_, "oracle_den",
        positive_values, lambda v: recentre.judge(1, 1, 1, v, 50, 0))
    hw_values = hostile + [("zero", 0), ("above_range", 10_000),
                           ("huge_positive", 10 ** 5000)]
    add("recentre_half_width_malformed", re_, "half_width_bps",
        hw_values, lambda v: recentre.judge(1, 1, 1, 1, v, 0))
    add("recentre_age_malformed", re_, "centre_age_seconds",
        hostile, lambda v: recentre.judge(1, 1, 1, 1, 50, v))
    bool_values = _hostile_bool_values()
    if reduced:
        bool_values = bool_values[::2]
    add("recentre_breaker_flag_malformed", re_, "breaker_active",
        bool_values,
        lambda v: recentre.judge(1, 1, 1, 1, 50, 0,
                                 breaker_active=v))
    add("recentre_booked_flag_malformed", re_,
        "centre_booked_during_breaker", bool_values,
        lambda v: recentre.judge(
            1, 1, 1, 1, 50, 0, breaker_active=True,
            centre_booked_during_breaker=v))
    add("recentre_fees_malformed", re_, "fees_accrued_cents",
        hostile,
        lambda v: recentre.judge(1, 1, 1, 1, 50, 0,
                                 fees_accrued_cents=v,
                                 keeper_cost_cents=1))
    add("recentre_cost_malformed", re_, "keeper_cost_cents",
        hostile,
        lambda v: recentre.judge(1, 1, 1, 1, 50, 0,
                                 fees_accrued_cents=1,
                                 keeper_cost_cents=v))
    for kind, error, param, values, make in positions:
        for label, value in values:
            _expect_refusal(r, kind, error, param,
                            lambda make=make, value=value: make(value),
                            f"{param}={label}")
    # Half a fees guard, each side, including a hostile other
    # side: the pair refusal is the module error either way.
    for label, fees, cost in (
            ("fees_only", 1, None), ("cost_only", None, 1),
            ("fees_hostile_alone", _BadRepr(), None),
            ("cost_hostile_alone", None, _BadRepr())):
        _expect_refusal(
            r, "recentre_fees_pair_malformed", re_,
            "fees_accrued_cents",
            lambda fees=fees, cost=cost: recentre.judge(
                1, 1, 1, 1, 50, 0, fees_accrued_cents=fees,
                keeper_cost_cents=cost), label)
    # Several malformed at once still refuse whole, one error.
    _expect_refusal(r, "sats_amount_malformed", ae, None,
                    lambda: attributed.judge_sats_claim(
                        _BadRepr(), unclaimed_age_seconds=_BadRepr(),
                        max_unclaimed_age_seconds=_BadRepr()),
                    "all_hostile")
    _expect_refusal(r, "recentre_rate_malformed", re_, None,
                    lambda: recentre.judge(
                        _BadRepr(), _BadRepr(), _BadRepr(),
                        _BadRepr(), _BadRepr(), _BadRepr(),
                        breaker_active=_BadRepr()),
                    "all_hostile")


# ----------------------------------------------------------------
# Judgement integrity: forgery, frozen, asdict round trip
# ----------------------------------------------------------------

def _forgery(r, kind, error, cls, fields, label):
    _expect_refusal(r, kind, error, None,
                    lambda: cls(**fields), label)


def check_judgement_integrity(r):
    ae = attributed.AttributedClaimPolicyError
    ie = insurance.InsuranceClaimPolicyError
    re_ = recentre.RecentringPolicyError

    genuine_attr = attributed.judge_sats_claim(SPEC_SATS_THRESHOLD)
    genuine_ins = insurance.judge(0, SPEC_INSURANCE_THRESHOLD, 1, 1)
    genuine_rec = recentre.judge(10_000, 1, 10_025, 1, 50, 3_600)
    for name, genuine in (("attributed", genuine_attr),
                          ("insurance", genuine_ins),
                          ("recentre", genuine_rec)):
        # Frozen, hashable, value equality, bounded repr,
        # asdict round trip to an equal judgement.
        try:
            genuine.due = not genuine.due
            frozen = False
        except dataclasses.FrozenInstanceError:
            frozen = True
        r.check("judgement_frozen", frozen, name)
        r.check("judgement_hashable_equal",
                hash(genuine) == hash(dataclasses.replace(genuine))
                and genuine == dataclasses.replace(genuine), name)
        r.check("judgement_repr_bounded",
                len(repr(genuine)) <= MAX_REPR_LEN,
                f"{name}: {repr(genuine)[:120]}")
        rebuilt = type(genuine)(**dataclasses.asdict(genuine))
        r.check("judgement_asdict_round_trip",
                rebuilt == genuine, name)
        # Tampered asdict: flip due, keep the reason.
        tampered = dataclasses.asdict(genuine)
        tampered["due"] = not tampered["due"]
        _forgery(r, f"{name}_judgement_forgery", 
                 {"attributed": ae, "insurance": ie,
                  "recentre": re_}[name],
                 type(genuine), tampered, "asdict_due_flip")

    attr_base = dict(due=True, reason="threshold",
                     claimable=SPEC_SATS_THRESHOLD,
                     threshold=SPEC_SATS_THRESHOLD,
                     max_unclaimed_age_seconds=SPEC_MAX_UNCLAIMED_AGE)
    attr_forgeries = [
        ("due_int", dict(due=1)), ("due_str", dict(due="yes")),
        ("due_none", dict(due=None)),
        ("reason_unknown", dict(reason="bogus")),
        ("reason_none", dict(reason=None)),
        ("reason_bytes", dict(reason=b"threshold")),
        ("due_reason_mismatch", dict(due=False)),
        ("claimable_float_equal",
         dict(claimable=float(SPEC_SATS_THRESHOLD))),
        ("claimable_bool", dict(claimable=True)),
        ("claimable_negative", dict(claimable=-1)),
        ("claimable_bad_repr", dict(claimable=_BadRepr())),
        ("threshold_float_equal",
         dict(threshold=float(SPEC_SATS_THRESHOLD))),
        ("threshold_not_a_section_value", dict(threshold=9_999)),
        ("threshold_zero", dict(threshold=0)),
        ("max_age_zero", dict(max_unclaimed_age_seconds=0)),
        ("max_age_float", dict(
            max_unclaimed_age_seconds=float(SPEC_MAX_UNCLAIMED_AGE))),
        ("threshold_reason_below",
         dict(claimable=SPEC_SATS_THRESHOLD - 1)),
        ("zero_reason_nonzero",
         dict(due=False, reason="zero", claimable=1)),
        ("max_age_reason_at_threshold", dict(reason="max_age")),
        ("not_due_reason_at_threshold",
         dict(due=False, reason="not_due")),
    ]
    for label, patch in attr_forgeries:
        _forgery(r, "attributed_judgement_forgery", ae,
                 attributed.AttributedClaimJudgement,
                 {**attr_base, **patch}, label)
    # Genuine-shape constructions the judges can produce,
    # including sub-cent max_age with a floored claimable of 0
    # and the keeper threshold, must be accepted.
    for label, fields in (
            ("keeper_threshold",
             dict(due=True, reason="threshold", claimable=5_000,
                  threshold=SPEC_KEEPER_THRESHOLD,
                  max_unclaimed_age_seconds=SPEC_MAX_UNCLAIMED_AGE)),
            ("subcent_max_age",
             dict(due=True, reason="max_age", claimable=0,
                  threshold=SPEC_KEEPER_THRESHOLD,
                  max_unclaimed_age_seconds=SPEC_MAX_UNCLAIMED_AGE)),
            ("lp_reminder",
             dict(due=True, reason="max_age", claimable=1,
                  threshold=SPEC_SATS_THRESHOLD,
                  max_unclaimed_age_seconds
                  =SPEC_LP_MAX_UNCLAIMED_AGE)),
            ("zero", dict(due=False, reason="zero", claimable=0,
                          threshold=SPEC_SATS_THRESHOLD,
                          max_unclaimed_age_seconds
                          =SPEC_MAX_UNCLAIMED_AGE))):
        built = attributed.AttributedClaimJudgement(**fields)
        r.check("judgement_genuine_shape_accepted",
                built.due is fields["due"], label)

    ins_base = dict(due=True, reason="threshold",
                    claimable_value_quote_cents
                    =SPEC_INSURANCE_THRESHOLD,
                    threshold_quote_cents=SPEC_INSURANCE_THRESHOLD,
                    max_unclaimed_age_seconds=SPEC_MAX_UNCLAIMED_AGE)
    ins_forgeries = [
        ("due_int", dict(due=1)),
        ("reason_unknown", dict(reason="bogus")),
        ("due_reason_mismatch", dict(due=False)),
        ("value_float_equal",
         dict(claimable_value_quote_cents
              =float(SPEC_INSURANCE_THRESHOLD))),
        ("value_negative",
         dict(claimable_value_quote_cents=-5)),
        ("threshold_keeper_value",
         dict(threshold_quote_cents=SPEC_KEEPER_THRESHOLD)),
        ("max_age_lp_value",
         dict(max_unclaimed_age_seconds
              =SPEC_LP_MAX_UNCLAIMED_AGE)),
        ("threshold_reason_below",
         dict(claimable_value_quote_cents
              =SPEC_INSURANCE_THRESHOLD - 1)),
        ("zero_reason_nonzero",
         dict(due=False, reason="zero",
              claimable_value_quote_cents=1)),
        ("not_due_at_threshold", dict(due=False, reason="not_due")),
    ]
    for label, patch in ins_forgeries:
        _forgery(r, "insurance_judgement_forgery", ie,
                 insurance.InsuranceClaimJudgement,
                 {**ins_base, **patch}, label)

    rec_base = dict(due=True, reason="trigger",
                    deviation_bps=Fraction(25),
                    trigger_bps=Fraction(25),
                    hard_bps=Fraction(75, 2))
    rec_forgeries = [
        ("due_int", dict(due=1)),
        ("reason_unknown", dict(reason="bogus")),
        ("due_reason_mismatch", dict(due=False)),
        ("deviation_int_equal", dict(deviation_bps=25)),
        ("deviation_float_equal", dict(deviation_bps=25.0)),
        ("deviation_fraction_subclass",
         dict(deviation_bps=_FractionSub(25))),
        ("deviation_negative", dict(deviation_bps=Fraction(-1))),
        ("trigger_below_floor", dict(trigger_bps=Fraction(14))),
        ("trigger_above_cap", dict(trigger_bps=Fraction(51))),
        ("hard_zero", dict(hard_bps=Fraction(0))),
        ("hard_just_below_floor",
         dict(hard_bps=Fraction(1874, 100))),
        ("hard_above_cap", dict(hard_bps=Fraction(51))),
        # The pre-audit-P3 narrow-pool shape this grid once
        # measured as genuine (1 bp half-width, hard 0.75
        # bps, a 10 bps deviation held above the hard
        # override) is now a shape no judge call can emit:
        # it must refuse, not travel as if judged.
        ("pre_floor_narrow_hold",
         dict(due=False, reason="breaker_hold",
              deviation_bps=Fraction(10),
              trigger_bps=Fraction(15),
              hard_bps=Fraction(3, 4))),
        ("breaker_hold_between_trigger_and_hard",
         dict(due=False, reason="breaker_hold",
              deviation_bps=Fraction(16),
              trigger_bps=Fraction(15),
              hard_bps=SPEC_HARD_FLOOR)),
        ("trigger_reason_below_trigger",
         dict(deviation_bps=Fraction(24))),
        ("trigger_reason_at_hard",
         dict(deviation_bps=Fraction(75, 2))),
        ("hard_reason_below_hard", dict(reason="hard_deviation")),
        ("max_age_reason_at_hard",
         dict(reason="max_age", deviation_bps=Fraction(75, 2))),
        ("not_due_at_trigger",
         dict(due=False, reason="not_due")),
        ("breaker_hold_at_trigger",
         dict(due=False, reason="breaker_hold")),
        ("min_interval_below_trigger",
         dict(due=False, reason="min_interval",
              deviation_bps=Fraction(10))),
        ("deferred_fees_at_hard",
         dict(due=False, reason="deferred_fees",
              deviation_bps=Fraction(40))),
    ]
    for label, patch in rec_forgeries:
        _forgery(r, "recentre_judgement_forgery", re_,
                 recentre.RecentreJudgement,
                 {**rec_base, **patch}, label)
    # The narrowest genuine shapes, taken from the judge
    # itself, not hand-built: since the audit P3 floor a
    # 1 bp half-width pool (legal in the bound layer, which
    # passes the pool's CL range straight to this judge) is
    # judged at soft 15 / hard 18.75 bps, exactly as 19 and
    # 25 bps pools are. The 10 bps deviation the pre-fix
    # judge held above a 0.75 bps hard override now sits
    # below both thresholds; the hold ends at the 15 bps
    # trigger (breaker_stress, never trapped), and 18.75
    # bps is the hard override outside a breaker. Direct
    # construction of the emitted shape must be accepted
    # and equal it.
    for hw in (1, 19, 25):
        hold = recentre.judge(
            10_000, 1, 10_010, 1, hw, 0, breaker_active=True,
            centre_booked_during_breaker=True)
        r.check("judgement_genuine_shape_accepted",
                hold.reason == "breaker_hold"
                and hold.deviation_bps == Fraction(10)
                and hold.trigger_bps == SPEC_TRIGGER_FLOOR
                and hold.hard_bps == SPEC_HARD_FLOOR
                and recentre.RecentreJudgement(
                    due=False, reason="breaker_hold",
                    deviation_bps=Fraction(10),
                    trigger_bps=Fraction(15),
                    hard_bps=SPEC_HARD_FLOOR) == hold,
                f"narrow breaker hold hw={hw}")
        r.check("recentre_narrow_pool_never_trapped",
                recentre.judge(
                    1_000_000, 1, 1_001_499, 1, hw, 0,
                    breaker_active=True,
                    centre_booked_during_breaker=True).reason
                == "breaker_hold"               # 14.99 bps
                and recentre.judge(
                    1_000_000, 1, 1_001_500, 1, hw, 0,
                    breaker_active=True,
                    centre_booked_during_breaker=True).reason
                == "breaker_stress"             # 15 bps
                and recentre.judge(1_000_000, 1, 1_001_875, 1,
                                   hw, 0).reason
                == "hard_deviation",            # 18.75 bps
                f"hw={hw}")
    r.measure_min("measured_narrow_pool_hard_override_bps",
                  hold.hard_bps,
                  "half-widths 1..25 bps: hard override at "
                  "18.75 bps, hold ends at the 15 bps trigger")


# ----------------------------------------------------------------
# Exact intervals and boundary flips
# ----------------------------------------------------------------

def check_exact_intervals(r, reduced):
    amounts = [0, 1, 2, 3, 5, 7, 11, 99, 999, 4_999, 5_000,
               9_999, 10_000, 65_537, 123_456, 10 ** 6,
               10 ** 12, 10 ** 30]
    rates = [(1, 1), (1, 3), (3, 7), (7, 3), (1, 1_000_000),
             (1_000_000, 1), (10 ** 12, 999_983), (999_983, 10 ** 12)]
    if reduced:
        amounts, rates = amounts[::2], rates[::2]
    for base in amounts:
        for quote in (0, 1, 4_999, 9_999):
            for num, den in rates:
                # Spec value definition (sections 16/17): base
                # cents at the centre rate plus quote cents.
                value = Fraction(base * num, den) + quote
                for name, judgement, threshold in (
                        ("insurance",
                         insurance.judge(base, quote, num, den),
                         SPEC_INSURANCE_THRESHOLD),
                        ("keeper",
                         attributed.judge_recentre_keeper_claim(
                             base, quote, num, den),
                         SPEC_KEEPER_THRESHOLD)):
                    reported = getattr(
                        judgement,
                        "claimable_value_quote_cents"
                        if name == "insurance" else "claimable")
                    reported_threshold = getattr(
                        judgement,
                        "threshold_quote_cents"
                        if name == "insurance" else "threshold")
                    r.check(f"{name}_claimable_floor_interval",
                            reported <= value < reported + 1
                            and reported_threshold == threshold,
                            f"base={base} quote={quote} "
                            f"rate={num}/{den}")
                    # Reason agrees with the exact value against
                    # the spec threshold (no age asserted here).
                    expected = ("zero" if value == 0 else
                                "threshold" if value >= threshold
                                else "not_due")
                    r.check(f"{name}_reason_matches_exact_value",
                            judgement.reason == expected
                            and judgement.due
                            == (expected == "threshold"),
                            f"base={base} quote={quote} "
                            f"rate={num}/{den} value={value}")
    # Deviation: cross-multiplied integer identity of the spec
    # definition |oracle/centre - 1| * 10,000 bps.
    centres = [(1, 1), (10_801, 10_000), (3, 7), (10 ** 9, 999_983)]
    oracles = [(1, 1), (10_025, 10_000), (7, 3), (1, 10 ** 6),
               (10 ** 6, 1), (999_983, 10 ** 9)]
    for c_num, c_den in centres:
        for o_num, o_den in oracles:
            for hw in (1, 20, 50, 100, 9_999):
                judgement = recentre.judge(c_num, c_den, o_num,
                                           o_den, hw, 3_600)
                lhs = abs(o_num * c_den - c_num * o_den) * 10_000
                rhs = judgement.deviation_bps * (c_num * o_den)
                r.check("recentre_deviation_exact_identity",
                        lhs == rhs
                        and type(judgement.deviation_bps) is Fraction,
                        f"centre={c_num}/{c_den} "
                        f"oracle={o_num}/{o_den} hw={hw}")
                r.check("recentre_thresholds_in_spec_clamp",
                        SPEC_TRIGGER_FLOOR <= judgement.trigger_bps
                        <= SPEC_TRIGGER_CAP
                        and SPEC_HARD_FLOOR <= judgement.hard_bps
                        <= SPEC_HARD_CAP
                        and judgement.hard_bps
                        >= judgement.trigger_bps,
                        f"hw={hw}")
    # Every legal half-width: thresholds stay in the spec
    # clamp, the hard override never sits below the soft
    # trigger (the audit P3 inversion), half-widths at or
    # under the 25 bps effective floor all judge at soft
    # 15 / hard 18.75 bps, and thresholds never decrease
    # as the pool widens.
    previous_trigger = previous_hard = Fraction(0)
    for hw in range(1, 10_000):
        judgement = recentre.judge(1, 1, 1, 1, hw, 0)
        r.check("recentre_thresholds_all_half_widths",
                SPEC_TRIGGER_FLOOR <= judgement.trigger_bps
                <= SPEC_TRIGGER_CAP
                and SPEC_HARD_FLOOR <= judgement.hard_bps
                <= SPEC_HARD_CAP
                and judgement.hard_bps >= judgement.trigger_bps
                and (hw > SPEC_MIN_EFFECTIVE_HALF_WIDTH
                     or (judgement.trigger_bps
                         == SPEC_TRIGGER_FLOOR
                         and judgement.hard_bps
                         == SPEC_HARD_FLOOR))
                and judgement.trigger_bps >= previous_trigger
                and judgement.hard_bps >= previous_hard,
                f"hw={hw}")
        previous_trigger = judgement.trigger_bps
        previous_hard = judgement.hard_bps


def check_boundary_flips(r):
    # Sats: +-1 sat and +-1 second, both maximum ages.
    for max_age in (SPEC_MAX_UNCLAIMED_AGE,
                    SPEC_LP_MAX_UNCLAIMED_AGE, 1):
        r.check("sats_boundary_flip",
                not attributed.judge_sats_claim(
                    SPEC_SATS_THRESHOLD - 1,
                    max_unclaimed_age_seconds=max_age).due
                and attributed.judge_sats_claim(
                    SPEC_SATS_THRESHOLD,
                    max_unclaimed_age_seconds=max_age).due)
        r.check("sats_age_boundary_flip",
                attributed.judge_sats_claim(
                    1, unclaimed_age_seconds=max_age - 1,
                    max_unclaimed_age_seconds=max_age).reason
                == "not_due"
                and attributed.judge_sats_claim(
                    1, unclaimed_age_seconds=max_age,
                    max_unclaimed_age_seconds=max_age).reason
                == "max_age")
    r.measure_min("measured_sats_smallest_accepted_max_age",
                  Fraction(1),
                  "caller-supplied maximum age, section 17 "
                  "callers pass 30/365 days")
    # Claim value threshold -/+ 1/k of a cent, exact.
    for k in (2, 3, 7, 10, 999, 1_000_000):
        for name, judge, threshold in (
                ("insurance", insurance.judge,
                 SPEC_INSURANCE_THRESHOLD),
                ("keeper",
                 attributed.judge_recentre_keeper_claim,
                 SPEC_KEEPER_THRESHOLD)):
            below = judge(1, threshold - 1, k - 1, k)
            exact = judge(1, threshold - 1, 1, 1)
            above = judge(1, threshold - 1, k + 1, k)
            r.check(f"{name}_fractional_threshold_flip",
                    below.reason == "not_due"
                    and exact.reason == "threshold"
                    and above.reason == "threshold",
                    f"k={k}")
    # Age flips for both claim shapes.
    for name, call in (
            ("insurance",
             lambda age: insurance.judge(0, 1, 1, 1, age)),
            ("keeper",
             lambda age: attributed.judge_recentre_keeper_claim(
                 0, 1, 1, 1, unclaimed_age_seconds=age))):
        r.check(f"{name}_age_boundary_flip",
                call(SPEC_MAX_UNCLAIMED_AGE - 1).reason == "not_due"
                and call(SPEC_MAX_UNCLAIMED_AGE).reason == "max_age")
    # Zero never due, however old, every shape.
    huge_age = 10 ** 18
    r.check("zero_never_due",
            attributed.judge_sats_claim(
                0, unclaimed_age_seconds=huge_age).reason == "zero"
            and attributed.judge_recentre_keeper_claim(
                0, 0, 1, 1,
                unclaimed_age_seconds=huge_age).reason == "zero"
            and insurance.judge(0, 0, 1, 1, huge_age).reason
            == "zero")
    # Recentre hand points: genesis trigger 25 / hard 37.5,
    # max age, min interval, breaker hour, fees equality.
    r.check("recentre_hand_points",
            recentre.judge(40_000, 1, 40_099, 1, 50, 3_600).reason
            == "not_due"          # 24.75 bps
            and recentre.judge(40_000, 1, 40_100, 1, 50,
                               3_600).reason == "trigger"   # 25
            and recentre.judge(40_000, 1, 40_149, 1, 50,
                               3_600).reason == "trigger"   # 37.25
            and recentre.judge(40_000, 1, 40_150, 1, 50,
                               3_600).reason == "hard_deviation")
    r.check("recentre_age_flips",
            recentre.judge(1, 1, 1, 1, 50,
                           SPEC_MAX_CENTRE_AGE - 1).reason
            == "not_due"
            and recentre.judge(1, 1, 1, 1, 50,
                               SPEC_MAX_CENTRE_AGE).reason
            == "max_age"
            and recentre.judge(40_000, 1, 40_100, 1, 50,
                               SPEC_MIN_INTERVAL - 1).reason
            == "min_interval"
            and recentre.judge(40_000, 1, 40_100, 1, 50,
                               SPEC_MIN_INTERVAL).reason
            == "trigger"
            and recentre.judge(
                1, 1, 1, 1, 50, SPEC_BREAKER_CENTRE_MAX_AGE - 1,
                breaker_active=True,
                centre_booked_during_breaker=True).reason
            == "breaker_hold"
            and recentre.judge(
                1, 1, 1, 1, 50, SPEC_BREAKER_CENTRE_MAX_AGE,
                breaker_active=True,
                centre_booked_during_breaker=True).reason
            == "breaker_stress")
    r.check("recentre_fees_flip",
            recentre.judge(40_000, 1, 40_100, 1, 50, 3_600,
                           fees_accrued_cents=99,
                           keeper_cost_cents=100).reason
            == "deferred_fees"
            and recentre.judge(40_000, 1, 40_100, 1, 50, 3_600,
                               fees_accrued_cents=100,
                               keeper_cost_cents=100).reason
            == "trigger")


def check_cross_judge_and_monotonicity(r, reduced):
    # Section 16 threshold is twice section 17's keeper
    # threshold at the same shape: insurance due by threshold
    # implies keeper due; keeper not due (no age) implies
    # insurance not due. Same reported value.
    step = 997 if not reduced else 4_999
    for quote in range(0, 20_001, step):
        ins = insurance.judge(0, quote, 1, 1)
        keep = attributed.judge_recentre_keeper_claim(0, quote, 1, 1)
        r.check("cross_judge_threshold_relation",
                ins.claimable_value_quote_cents == keep.claimable
                and (not ins.due or keep.due)
                and (keep.due or not ins.due),
                f"quote={quote}")
    # Monotonicity sweeps: due-ness never flips back.
    previous = False
    for sats in range(0, 200_001, 9_999):
        due = attributed.judge_sats_claim(sats).due
        r.check("sats_due_monotone", due or not previous,
                f"sats={sats}")
        previous = due
    previous = False
    for age in range(0, SPEC_MAX_CENTRE_AGE + 1, 3_601):
        due = recentre.judge(1, 1, 1, 1, 50, age).due
        r.check("recentre_due_monotone_in_age",
                due or not previous, f"age={age}")
        previous = due


# ----------------------------------------------------------------
# Purity, refusal atomicity, huge valid inputs
# ----------------------------------------------------------------

def _constants_snapshot():
    return {
        name: getattr(module, name)
        for module in (attributed, insurance, recentre)
        for name in dir(module)
        if name.isupper() and not name.startswith("_")
    }


def check_purity_and_huge(r):
    before = _constants_snapshot()
    baseline = (attributed.judge_sats_claim(50_000),
                insurance.judge(10, 20, 3, 7),
                recentre.judge(10_000, 1, 10_025, 1, 50, 3_600))
    hostile_list = [1, 2, 3]
    for call in (
            lambda: attributed.judge_sats_claim(_BadRepr()),
            lambda: insurance.judge(hostile_list, 0, 1, 1),
            lambda: recentre.judge(1, 1, 1, 1, 50, 0,
                                   breaker_active="yes")):
        try:
            call()
        except Exception:  # noqa: BLE001 - refusal expected
            pass
    after = (attributed.judge_sats_claim(50_000),
             insurance.judge(10, 20, 3, 7),
             recentre.judge(10_000, 1, 10_025, 1, 50, 3_600))
    r.check("purity_refusal_atomicity",
            baseline == after and hostile_list == [1, 2, 3]
            and _constants_snapshot() == before)
    for _ in range(50):
        r.check("determinism",
                attributed.judge_sats_claim(50_000) == baseline[0]
                and recentre.judge(10_000, 1, 10_025, 1, 50,
                                   3_600) == baseline[2])
    # Huge but valid: judged exactly, repr bounded, no digit
    # limit crash.
    huge_sats = attributed.judge_sats_claim(10 ** 100_000)
    r.check("huge_valid_exact",
            huge_sats.due and huge_sats.claimable == 10 ** 100_000
            and len(repr(huge_sats)) <= MAX_REPR_LEN)
    r.measure_max("measured_huge_claimable_bits",
                  Fraction(huge_sats.claimable.bit_length()),
                  "10**100000 sats judged exactly, repr bounded")
    huge_ins = insurance.judge(10 ** 3_000, 0, 10 ** 3_000, 1)
    r.check("huge_valid_exact",
            huge_ins.due
            and huge_ins.claimable_value_quote_cents == 10 ** 6_000
            and len(repr(huge_ins)) <= MAX_REPR_LEN)
    huge_rec = recentre.judge(10 ** 3_000, 1, 10 ** 3_000 + 1, 1,
                              50, 0)
    r.check("huge_valid_exact",
            huge_rec.deviation_bps
            == Fraction(10_000, 10 ** 3_000)
            and len(repr(huge_rec)) <= MAX_REPR_LEN)
    # Sub-cent value: reported 0, not "zero", due by age.
    subcent = insurance.judge(1, 0, 1, 1_000_000,
                              SPEC_MAX_UNCLAIMED_AGE)
    r.check("subcent_due_by_age",
            subcent.claimable_value_quote_cents == 0
            and subcent.reason == "max_age" and subcent.due)
    r.measure_min("measured_subcent_value_due_by_age",
                  Fraction(1, 1_000_000),
                  "quote cents of value due by asserted age "
                  "with reported claimable 0")


def run_all(reduced=False):
    r = Results()
    check_constants_and_shape(r)
    check_malformed_matrix(r, reduced)
    check_judgement_integrity(r)
    check_exact_intervals(r, reduced)
    check_boundary_flips(r)
    check_cross_judge_and_monotonicity(r, reduced)
    check_purity_and_huge(r)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD policy-judge property verification "
          "(oracle: DECISIONS.md sections 11, 15, 16, 17 and "
          "the module docstrings; adversarial types, judgement "
          "integrity, exact intervals, purity; decision logic "
          "grid in verify_cadence_properties.py)")
    for name in sorted(r.counts):
        print(f"  {name}: {r.counts[name]} checks")
    for name in sorted(r.worst_max):
        value, where = r.worst_max[name]
        print(f"  {name}: worst measured max {_fmt(value)} "
              f"at {where}")
    for name in sorted(r.worst_min):
        value, where = r.worst_min[name]
        print(f"  {name}: worst measured min {_fmt(value)} "
              f"at {where}")
    for kind in sorted(r.refusals):
        print(f"  refusals[{kind}]: {r.refusals[kind]} "
              "(counted separately, not property passes)")
    print(f"  TOTAL: {total} checks, {len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures:
            print(f"FAIL {name}: {counterexample}", file=sys.stderr)
        return 1
    print("All properties hold. Honest limits: property "
          "verification is not a formal proof and not an "
          "independent audit (Phase 3); the judges' inputs "
          "(oracle rate, ages, breaker flags, fee figures) "
          "are caller assertions; the claim judges are "
          "advisory and gate nothing; destination binding, "
          "keeper pay and the bound layer's partial "
          "enforcement are outside these modules.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
