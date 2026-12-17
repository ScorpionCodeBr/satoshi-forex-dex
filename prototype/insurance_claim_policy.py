"""SFD insurance-claim cadence policy (DECISIONS.md sec. 16).

Why this module exists. The pool's insurance slice (20% of
swap fees, section 8) is paid in kind by claim_insurance_fees
(amm.py), exposed through bound_amm.py and credited to the
insurance fund's in-kind ledger by composed.py. The caller
receives nothing -- amount and destination are fixed by the
split -- so anyone may trigger it and no caller authorization
exists. Who triggers it in production, at what cadence, and
whether that trigger is paid was the open item sections 8,
10, 11 and 14 repeated. The internal council decided it on
2026-12-16 (DECISIONS.md section 16); this module is that
decision's cadence as a pure judge. It keeps no journal and
moves nothing.

The decided policy, exactly as recorded:

- No pay. There is no bounty for triggering the claim, no
  carve from any slice, and the caller still receives
  nothing. Delay costs the fund nothing measurable: the
  in-kind cents count zero toward coverage and the 5%
  target and are never converted (section 12), so an
  unclaimed slice understates no coverage figure, and the
  outstanding amount is already disclosed by the
  insurance_claimable accessor. The only cost of delay is
  availability for a same-currency draw_in_kind, and that
  is covered by claiming on demand first -- the claim is
  permissionless and never breaker-gated. Pay would buy
  speed nobody needs, from a slice that is either the
  fund's own (wrong-way) or the LP's recentre bucket
  (section 14, already sized to the re-centring duty).
- Production duty piggybacks on the re-centring keeper
  process: the keeper that already monitors the pool and
  is paid for its presence through the section 14 bucket
  checks this judge whenever it evaluates a re-centring
  (and at least daily) and triggers the claim when due,
  as an unpaid part of that duty. Anyone else may trigger
  it at any time; there is no designated or authorized
  claimer, and the claim is not made atomic inside
  recentre() -- the in-kind credit lives in composed.py,
  a zero-outstanding claim is common, and coupling the
  two transitions would change recentre's journal shape
  and failure semantics to save one call.
- Cadence: due when the claimable value at the booked
  centre rate reaches 10,000 quote cents, or when the
  oldest unclaimed accrual is 30 days old, whichever
  first. At the section 8/14 base scenario (US$ 1M TVL,
  US$ 25,000 gross swap fees/yr, swap stack only as
  corrected 2026-12-17, insurance slice US$ 5,000/yr =
  about US$ 13.70/day) the threshold binds every 7.3 days,
  about 50 claims/yr; at US$ 250k TVL every 29.2 days,
  barely before the age rule; at US$ 10k TVL the slice is
  about US$ 50/yr and the 30-day age sweep binds instead,
  about US$ 4.11 a month. The
  age is a caller assertion here (the keeper's wall clock
  since the oldest unclaimed fee, or since the last claim
  or genesis if that is all it tracks): the journals
  record no claim timestamps, and none are added, because
  the judge is advisory.
- No enforcement gate. A claim below the threshold, at
  any age, still applies exactly as before section 16,
  including a 1-cent claim and a claim during a breaker.
  A minimum-claimable gate would trap the slice exactly
  when a draw_in_kind needs it, would strand a wind-down
  residual below the gate, and could not be re-judged on
  replay for legacy-shape entries without a new journal
  field whose absence a forged entry could simply claim.
  Spam is self-funded: zero-outstanding claims refuse
  whole and journal nothing, and after the first cent
  each further cent of insurance allocation needs about
  5 cents of cumulative swap fees (the split remainder
  discipline), about US$ 100 of swap notional at the 5 bp
  fee, with the caller paying its own transaction cost.

Value is exact: base cents times the centre rate (quote
cents per base cent) plus quote cents, as a Fraction, so a
boundary case (exactly 10,000) is judged exactly, never by
float rounding. The reported claimable_value_quote_cents is
that exact value floored to whole cents. Malformed input
refuses whole by raising InsuranceClaimPolicyError: claimable
amounts are strict ints >= 0 (bool is not an int), the rate
strict positive ints, and the optional age a strict int
>= 0 or None.

Honest limits. This is a pure policy judge, wired into
bound_amm.py as the advisory insurance_claim_due() accessor
(mirrored as ComposedKeeper.pool_insurance_claim_due()),
which derives the claimable amounts and the centre rate
from the pool itself; the optional age remains a caller
assertion. It journals nothing and gates nothing: the claim
itself, its payout, its journal shapes and replay are
unchanged, so legacy journals load exactly as before. The
unpaid duty is a production-policy decision, not a code
guarantee: if no keeper runs, the slice simply waits,
disclosed and claimable by anyone, and nothing in coverage
or the target moves (section 12). Who authorizes a
draw_in_kind and what it pays are decided in section 19
(the uncovered residual of a journaled gap obligation).
Reopening at the section 8 gate-2 review (US$ 250k TVL /
six months) on measured transaction cost, claim latency,
draw_in_kind usage and journal growth. Signet/test design
only. Judgements are spec-shaped values: a forged or type-flipped construction refuses with the same error, and error messages render malformed values bounded and failure-proof (a hostile __repr__ or a huge int cannot leak a foreign exception), as verified by scripts/verify_policy_properties.py (Phase 3 preparation, twelfth part). No mainnet, no token, no real funds.
"""

from dataclasses import dataclass
from fractions import Fraction

# DECISIONS.md section 16 (council, 2026-12-16): claim when
# the claimable value at the centre rate reaches 10,000
# quote cents (about 5.2 days of accrual at the US$ 1M base
# scenario, 70 claims/yr), or when the oldest unclaimed
# accrual is 30 days old (the binding rule at small TVL,
# where the slice is about US$ 70/yr at US$ 10k).
CLAIM_THRESHOLD_QUOTE_CENTS = 10_000
MAX_UNCLAIMED_AGE_SECONDS = 30 * 24 * 3600


class InsuranceClaimPolicyError(Exception):
    """Malformed input to the insurance-claim policy judge."""


def _show(value):
    """Bounded, failure-proof rendering for error messages.

    A malformed value must refuse with this module's error
    type, never leak whatever its __repr__ raises (a hostile
    object, or ValueError from the int-to-string digit limit
    on a huge int), and never build an unbounded message
    from a huge string or container.
    """
    if type(value) is int and value.bit_length() > 256:
        return f"<int with {value.bit_length()} bits>"
    if isinstance(value, (str, bytes, list, tuple, dict, set,
                          frozenset)) and len(value) > 40:
        return (f"<{type(value).__name__} of length "
                f"{len(value)}>")
    try:
        text = repr(value)
    except Exception:
        return f"<unrepresentable {type(value).__name__}>"
    if len(text) > 80:
        return text[:77] + "..."
    return text


def _show_int(value):
    """Bounded rendering of a validated strict int."""
    if value.bit_length() > 256:
        return f"<int with {value.bit_length()} bits>"
    return str(value)


@dataclass(frozen=True, repr=False)
class InsuranceClaimJudgement:
    """One cadence judgement: due or not, why, and the
    claimable value (exact, floored to whole quote cents)
    and thresholds it was judged against."""

    due: bool
    reason: str
    claimable_value_quote_cents: int
    threshold_quote_cents: int
    max_unclaimed_age_seconds: int

    def __post_init__(self):
        # Spec-shaped value, as in attributed_claim_policy:
        # forged or type-flipped constructions refuse with
        # this module's error. Only judge() constructs these.
        if type(self.due) is not bool:
            raise InsuranceClaimPolicyError(
                f"due must be a strict bool, got {_show(self.due)}")
        if type(self.reason) is not str or self.reason not in (
                "threshold", "max_age", "zero", "not_due"):
            raise InsuranceClaimPolicyError(
                f"unknown reason {_show(self.reason)}")
        if self.due != (self.reason in ("threshold", "max_age")):
            raise InsuranceClaimPolicyError(
                f"due={self.due} contradicts reason "
                f"{_show(self.reason)}")
        for name in ("claimable_value_quote_cents",
                     "threshold_quote_cents",
                     "max_unclaimed_age_seconds"):
            if type(getattr(self, name)) is not int:
                raise InsuranceClaimPolicyError(
                    f"{name} must be a strict int, got "
                    f"{_show(getattr(self, name))}")
        if self.claimable_value_quote_cents < 0:
            raise InsuranceClaimPolicyError(
                "claimable_value_quote_cents must be >= 0, got "
                f"{_show(self.claimable_value_quote_cents)}")
        if self.threshold_quote_cents != CLAIM_THRESHOLD_QUOTE_CENTS:
            raise InsuranceClaimPolicyError(
                f"threshold {_show(self.threshold_quote_cents)} "
                "is not the section 16 threshold")
        if self.max_unclaimed_age_seconds != MAX_UNCLAIMED_AGE_SECONDS:
            raise InsuranceClaimPolicyError(
                "max_unclaimed_age_seconds "
                f"{_show(self.max_unclaimed_age_seconds)} is not "
                "the section 16 maximum age")
        if self.reason == "zero" \
                and self.claimable_value_quote_cents != 0:
            raise InsuranceClaimPolicyError(
                "reason 'zero' with a nonzero claimable value")
        if self.reason == "threshold" and \
                self.claimable_value_quote_cents \
                < self.threshold_quote_cents:
            raise InsuranceClaimPolicyError(
                "reason 'threshold' below its threshold")
        if self.reason in ("max_age", "not_due") and \
                self.claimable_value_quote_cents \
                >= self.threshold_quote_cents:
            raise InsuranceClaimPolicyError(
                f"reason {_show(self.reason)} at or above "
                "its threshold")

    def __repr__(self):
        return (
            f"InsuranceClaimJudgement(due={self.due!r}, "
            f"reason={self.reason!r}, "
            "claimable_value_quote_cents="
            f"{_show_int(self.claimable_value_quote_cents)}, "
            "threshold_quote_cents="
            f"{_show_int(self.threshold_quote_cents)}, "
            "max_unclaimed_age_seconds="
            f"{_show_int(self.max_unclaimed_age_seconds)})")


def _strict_int(name, value):
    if type(value) is not int:
        raise InsuranceClaimPolicyError(
            f"{name} must be a strict int, got {_show(value)}")
    return value


def judge(base_claimable_cents, quote_claimable_cents,
          centre_rate_num, centre_rate_den,
          unclaimed_age_seconds=None):
    """Judge whether an insurance claim is due (section 16).

    The rate is the booked centre rate, quote cents per
    base cent, as an exact rational. Reasons: due --
    "threshold", "max_age"; not due -- "zero" (nothing
    claimable, however old), "not_due". When both due
    conditions hold the reason is "threshold": the value
    rule is the primary cadence, the age rule its
    small-pool backstop.
    """
    for name, value in (
            ("base_claimable_cents", base_claimable_cents),
            ("quote_claimable_cents", quote_claimable_cents)):
        _strict_int(name, value)
        if value < 0:
            raise InsuranceClaimPolicyError(
                f"{name} must be >= 0, got {_show(value)}")
    for name, value in (("centre_rate_num", centre_rate_num),
                        ("centre_rate_den", centre_rate_den)):
        _strict_int(name, value)
        if value <= 0:
            raise InsuranceClaimPolicyError(
                f"{name} must be positive, got {_show(value)}")
    if unclaimed_age_seconds is not None:
        _strict_int("unclaimed_age_seconds",
                    unclaimed_age_seconds)
        if unclaimed_age_seconds < 0:
            raise InsuranceClaimPolicyError(
                "unclaimed_age_seconds must be >= 0, "
                f"got {_show(unclaimed_age_seconds)}")

    value = (Fraction(base_claimable_cents * centre_rate_num,
                      centre_rate_den)
             + quote_claimable_cents)
    value_cents = value.numerator // value.denominator

    def result(due, reason):
        return InsuranceClaimJudgement(
            due=due, reason=reason,
            claimable_value_quote_cents=value_cents,
            threshold_quote_cents=CLAIM_THRESHOLD_QUOTE_CENTS,
            max_unclaimed_age_seconds=
            MAX_UNCLAIMED_AGE_SECONDS)

    if base_claimable_cents == 0 \
            and quote_claimable_cents == 0:
        return result(False, "zero")
    if value >= CLAIM_THRESHOLD_QUOTE_CENTS:
        return result(True, "threshold")
    if unclaimed_age_seconds is not None \
            and unclaimed_age_seconds \
            >= MAX_UNCLAIMED_AGE_SECONDS:
        return result(True, "max_age")
    return result(False, "not_due")
