"""SFD AMM re-centring cadence policy (DECISIONS.md sec. 11).

Why this module exists. The pool centre is booked from an
amm_rate oracle round (bound_amm.py), but how often
recentre() is called was unspecified: no trigger, no
maximum centre age, no guard against paying a keeper to
chase noise, and no rule for breakers beyond section 10's
pause-until-a-stress-tier-re-centring. The internal council
decided the cadence on 2026-12-16 (DECISIONS.md section
11); this module is that decision as a pure judge: given
the booked centre, the current oracle rate, the pool's
concentrated-liquidity half-width, the centre's age and
the breaker context, it answers whether a re-centring is
due and why. It keeps no journal and moves nothing.

The decided policy, exactly as recorded:

- Soft trigger: centre-vs-oracle deviation >=
  clamp(50% of the effective CL half-width, 15 bps, 50
  bps), where the effective half-width is floored at
  25 bps (2026-12-17 audit P3). At the genesis half-width
  of 50 bps the trigger is 25 bps.
- Maximum centre age: 24 hours. A centre that old is due
  for refresh however quiet the market has been; this is
  a hard deadline, not deferred by the fees guard.
- Minimum interval: 30 minutes between ordinary
  re-centrings, so a trigger that fires right after a
  booking waits instead of paying the keeper twice for
  one move. The max-age deadline is never inside the
  minimum interval (24 h > 30 min), so the interval only
  ever delays a soft trigger in this judge; section 15
  partially enforces the interval in the bound layer
  (refusing ordinary re-centrings inside it below the
  hard threshold), which is where the interval also
  covers not_due churn the judge alone would only
  leave unpaid.
- Fees-vs-cost guard: a soft-trigger re-centring is
  deferred while the fees accrued since the last booking
  are below the estimated keeper cost. The guard never
  defers the max-age deadline or the hard override.
- Hard override: deviation >= min(50 bps, 75% of the
  effective half-width) -- 37.5 bps at genesis, 18.75 bps
  at the 25 bps floor -- is due at once. The floor is
  what guarantees hard >= soft at every legal half-width:
  pre-fix, half-widths 1..19 bps had hard (75%) below the
  15 bps floored soft trigger, so an emergency deviation
  could sit trapped in breaker_hold. With the floor,
  soft = 15 and hard = 18.75 below 25 bps, soft = hw/2
  and hard = 3hw/4 (capped 50/50) above it.
  ignoring the guard and the minimum interval. The centre
  is most of the way to the edge of its range; waiting
  for fees or for the interval leaves swaps pricing
  against a stale centre near the range boundary.
- Breaker: no routine re-centring. Only a stress-tier
  booking is due: immediately if the current centre was
  not booked during this breaker, and as a refresh if a
  centre booked during the breaker is at least 1 hour
  old (section 10 trusts such a centre for at most the
  breaker's hour) or has drifted to
  min(soft trigger, hard override).
  Breaker bookings ignore the guard and the interval;
  reopening the pool is not deferred to save keeper cost.

Deviation is exact: |oracle / centre - 1| * 10,000 bps as
a Fraction, so a boundary case (exactly at the trigger)
is judged exactly, never by float rounding. Trigger and
hard thresholds are likewise exact Fractions. Malformed
input refuses whole by raising RecentringPolicyError:
rates are strict positive ints (bool is not an int), the
half-width a strict int in 1..9999 bps, the age a strict
int >= 0, the breaker flags strict bools, and the fees
guard figures come as a pair (both or neither) of strict
ints >= 0 -- half a guard is a caller bug, not a policy.

Honest limits. This is a pure policy judge, wired into
bound_amm.py three ways. Advisory: BoundAmm.recentre_due()
(mirrored as ComposedKeeper.pool_recentre_due())
derives the centre, half-width, centre age and
booked-during-breaker flag from the pool and asks this
judge, so a keeper can ask the pool whether a
re-centring is due; it journals nothing and gates
nothing. Binding for payout: who pays the
keeper is decided (DECISIONS.md section 14 -- the LP,
through a pre-funded bucket carved from the LP slice
of swap fees), and BoundAmm.recentre() judges due
eligibility with this judge from journaled inputs
(old centre, booked round rate, centre age, breaker
context, half-width, fees since the centre booking
valued at the new rate against the genesis bounty cap
as keeper cost) to decide the bounty, journaling the
keeper_id, reason and judging inputs for replay
re-judging. Binding partially for the re-centring
itself: cadence enforcement is decided (section 15,
option B -- partial, anti-abuse), and the bound layer
refuses pre-booking iff the reason is breaker_hold
under a claimed breaker, or no breaker is claimed,
the centre age is inside the 30-minute minimum
interval and the deviation is below the hard
threshold; the enforcement predicate lives in
bound_amm.py, this judge still only answers due-or-not
and why. Everything else applies: a non-due
re-centring at or past the interval applies and pays
0 (LP self-service). In
the advisory path the current oracle rate, now, the
breaker flag and the fee/cost figures remain caller
assertions, unauthenticated here, exactly as the
keeper context is in bound_amm.py; the decided 80/20/0
fee split is unchanged, the carve living inside the
LP slice. The measurement behind the numbers
is a seeded GBM simulation (simulate.py) with no jumps,
no weekend gaps and no booking latency; real FX gaps are
exactly what the hard override and the breaker rule exist
for, and the reopening gates in section 11 retest this
cadence against testnet data. Judgements are spec-shaped values: a forged or type-flipped construction refuses with the same error, and error messages render malformed values bounded and failure-proof (a hostile __repr__ or a huge int cannot leak a foreign exception), as verified by scripts/verify_policy_properties.py (Phase 3 preparation, twelfth part). Signet/test design only:
no mainnet, no token, no real funds.
"""

from dataclasses import dataclass
from fractions import Fraction

# DECISIONS.md section 11 (council, 2026-12-16). Trigger:
# clamp(50% of half-width, floor, cap); genesis 50 bps
# half-width gives the 25 bps trigger.
TRIGGER_HALF_WIDTH_FRACTION = Fraction(1, 2)
TRIGGER_FLOOR_BPS = Fraction(15)
TRIGGER_CAP_BPS = Fraction(50)
# Hard override: min(cap, 75% of effective half-width);
# 37.5 bps at genesis.
HARD_HALF_WIDTH_FRACTION = Fraction(3, 4)
HARD_CAP_BPS = Fraction(50)
# Effective half-width floor (audit P3): thresholds are
# computed as if the half-width were at least 25 bps, so
# hard >= soft for every legal half-width 1..9999.
MIN_EFFECTIVE_HALF_WIDTH_BPS = 25
# Maximum centre age: 24 hours, a hard deadline.
MAX_CENTRE_AGE_SECONDS = 24 * 3600
# Minimum interval between ordinary re-centrings.
MIN_INTERVAL_SECONDS = 30 * 60
# A centre booked during a breaker is trusted for at most
# the breaker's hour (DECISIONS.md section 10); at that
# age a stress-tier refresh is due.
BREAKER_CENTRE_MAX_AGE_SECONDS = 3600


class RecentringPolicyError(Exception):
    """Malformed input to the re-centring policy judge."""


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
class RecentreJudgement:
    """One cadence judgement: due or not, why, and the
    exact deviation and thresholds it was judged against,
    in basis points."""

    due: bool
    reason: str
    deviation_bps: Fraction
    trigger_bps: Fraction
    hard_bps: Fraction

    def __post_init__(self):
        # Spec-shaped value, as in attributed_claim_policy:
        # forged or type-flipped constructions refuse with
        # this module's error, including a reason its own
        # deviation/thresholds contradict (section 11
        # precedence: the hard override is judged before the
        # soft trigger and the max age, the breaker branch
        # before both; hard >= soft always since the audit
        # P3 effective-half-width floor). Only judge()
        # constructs these.
        if type(self.due) is not bool:
            raise RecentringPolicyError(
                f"due must be a strict bool, got {_show(self.due)}")
        if type(self.reason) is not str or self.reason not in (
                "breaker_stress", "hard_deviation", "trigger",
                "max_age", "breaker_hold", "min_interval",
                "deferred_fees", "not_due"):
            raise RecentringPolicyError(
                f"unknown reason {_show(self.reason)}")
        if self.due != (self.reason in (
                "breaker_stress", "hard_deviation", "trigger",
                "max_age")):
            raise RecentringPolicyError(
                f"due={self.due} contradicts reason "
                f"{_show(self.reason)}")
        for name in ("deviation_bps", "trigger_bps", "hard_bps"):
            if type(getattr(self, name)) is not Fraction:
                raise RecentringPolicyError(
                    f"{name} must be a Fraction, got "
                    f"{_show(getattr(self, name))}")
        if self.deviation_bps < 0:
            raise RecentringPolicyError(
                "deviation_bps must be >= 0, got "
                f"{_show(self.deviation_bps)}")
        if not TRIGGER_FLOOR_BPS <= self.trigger_bps \
                <= TRIGGER_CAP_BPS:
            raise RecentringPolicyError(
                f"trigger_bps {_show(self.trigger_bps)} outside "
                "the section 11 clamp")
        if not Fraction(75, 4) <= self.hard_bps <= HARD_CAP_BPS:
            raise RecentringPolicyError(
                f"hard_bps {_show(self.hard_bps)} outside the "
                "section 11 cap")
        dev, trig, hard = (self.deviation_bps, self.trigger_bps,
                           self.hard_bps)
        consistent = {
            "breaker_stress": True,
            "hard_deviation": dev >= hard,
            "trigger": trig <= dev < hard,
            "min_interval": trig <= dev < hard,
            "deferred_fees": trig <= dev < hard,
            "max_age": dev < hard,
            "not_due": dev < trig and dev < hard,
            "breaker_hold": dev < min(trig, hard),
        }[self.reason]
        if not consistent:
            raise RecentringPolicyError(
                f"reason {_show(self.reason)} contradicts "
                f"deviation {_show(dev)} against trigger "
                f"{_show(trig)} / hard {_show(hard)}")

    def __repr__(self):
        def show_frac(value):
            if max(value.numerator.bit_length(),
                   value.denominator.bit_length()) > 256:
                return "<Fraction with huge terms>"
            return repr(value)
        return (
            f"RecentreJudgement(due={self.due!r}, "
            f"reason={self.reason!r}, "
            f"deviation_bps={show_frac(self.deviation_bps)}, "
            f"trigger_bps={show_frac(self.trigger_bps)}, "
            f"hard_bps={show_frac(self.hard_bps)})")


def _strict_int(name, value):
    if type(value) is not int:
        raise RecentringPolicyError(
            f"{name} must be a strict int, got {_show(value)}")
    return value


def judge(centre_num, centre_den, oracle_num, oracle_den,
          half_width_bps, centre_age_seconds,
          breaker_active=False,
          centre_booked_during_breaker=False,
          fees_accrued_cents=None, keeper_cost_cents=None):
    """Judge whether a re-centring is due (section 11).

    Rates are exact rationals num/den. Reasons: due --
    "breaker_stress", "hard_deviation", "trigger",
    "max_age"; not due -- "breaker_hold", "min_interval",
    "deferred_fees", "not_due". When the soft trigger and
    the max age both hold, the reason is "max_age": the
    hard deadline is the binding one.
    """
    for name, value in (("centre_num", centre_num),
                        ("centre_den", centre_den),
                        ("oracle_num", oracle_num),
                        ("oracle_den", oracle_den)):
        _strict_int(name, value)
        if value <= 0:
            raise RecentringPolicyError(
                f"{name} must be positive, got {_show(value)}")
    _strict_int("half_width_bps", half_width_bps)
    if not 1 <= half_width_bps <= 9999:
        raise RecentringPolicyError(
            f"half_width_bps must be in 1..9999, "
            f"got {_show(half_width_bps)}")
    _strict_int("centre_age_seconds", centre_age_seconds)
    if centre_age_seconds < 0:
        raise RecentringPolicyError(
            f"centre_age_seconds must be >= 0, "
            f"got {_show(centre_age_seconds)}")
    for name, value in (
            ("breaker_active", breaker_active),
            ("centre_booked_during_breaker",
             centre_booked_during_breaker)):
        if type(value) is not bool:
            raise RecentringPolicyError(
                f"{name} must be a strict bool, got {_show(value)}")
    if (fees_accrued_cents is None) != (
            keeper_cost_cents is None):
        raise RecentringPolicyError(
            "fees_accrued_cents and keeper_cost_cents come "
            "as a pair or not at all")
    if fees_accrued_cents is not None:
        for name, value in (
                ("fees_accrued_cents", fees_accrued_cents),
                ("keeper_cost_cents", keeper_cost_cents)):
            _strict_int(name, value)
            if value < 0:
                raise RecentringPolicyError(
                    f"{name} must be >= 0, got {_show(value)}")

    centre = Fraction(centre_num, centre_den)
    oracle = Fraction(oracle_num, oracle_den)
    deviation_bps = abs(oracle / centre - 1) * 10000
    effective_half_width = max(
        half_width_bps, MIN_EFFECTIVE_HALF_WIDTH_BPS)
    trigger_bps = min(
        TRIGGER_CAP_BPS,
        max(TRIGGER_FLOOR_BPS,
            TRIGGER_HALF_WIDTH_FRACTION
            * effective_half_width))
    hard_bps = min(
        HARD_CAP_BPS,
        HARD_HALF_WIDTH_FRACTION * effective_half_width)

    def result(due, reason):
        return RecentreJudgement(
            due=due, reason=reason,
            deviation_bps=deviation_bps,
            trigger_bps=trigger_bps, hard_bps=hard_bps)

    if breaker_active:
        if (not centre_booked_during_breaker
                or centre_age_seconds
                >= BREAKER_CENTRE_MAX_AGE_SECONDS
                or deviation_bps
                >= min(trigger_bps, hard_bps)):
            return result(True, "breaker_stress")
        return result(False, "breaker_hold")

    if deviation_bps >= hard_bps:
        return result(True, "hard_deviation")

    soft = deviation_bps >= trigger_bps
    max_age = centre_age_seconds >= MAX_CENTRE_AGE_SECONDS
    if soft or max_age:
        if (centre_age_seconds < MIN_INTERVAL_SECONDS
                and not max_age):
            return result(False, "min_interval")
        if (soft and not max_age
                and fees_accrued_cents is not None
                and fees_accrued_cents < keeper_cost_cents):
            return result(False, "deferred_fees")
        return result(True, "max_age" if max_age else "trigger")

    return result(False, "not_due")
