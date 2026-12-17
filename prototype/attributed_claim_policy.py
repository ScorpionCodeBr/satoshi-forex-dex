"""SFD attributed-claim authorization/cadence policy
(DECISIONS.md section 17).

Why this module exists. Five claims pay an attributed
bucket or a named fund, whole-bucket only, the caller
receiving nothing: the executing keeper's roll-fee
remainder (claim_keeper_fees), the hedge provider's
stability-fee remainder (claim_hp_fees), one holder's
unallocated-LP slice (claim_unallocated_lp_for), the
re-centring keeper's bounty bucket
(claim_recentre_keeper_fees), and the unallocated
insurance slice into the fund
(claim_unallocated_insurance). Who may trigger them, what
proves the payee, at what cadence and whether the trigger
is paid was the open item sections 13 and 14 and the
insurance.py / composed.py headers repeated. The internal
council decided it 3-0 on 2026-12-16 (DECISIONS.md
section 17); this module is that decision's cadence as a
pure judge. It keeps no journal and moves nothing.

The decided policy, exactly as recorded:

- Trigger permissionless and unpaid. Anyone may trigger
  any of these claims, whole-bucket only; the caller
  controls neither amount nor destination and receives
  nothing, so there is no bounty -- a bounty would be a
  skim/tax on the beneficiary and a farming surface. The
  beneficiary normally self-triggers and bears the
  transaction cost. The unallocated-insurance claim,
  whose beneficiary is the fund, piggybacks unpaid on the
  re-centring keeper process like the section 16 pool
  insurance claim; unlike section 16's in-kind cents,
  these sats count toward coverage once claimed, which
  is why its cadence below is not stretched.
- Authentication binds identity to payout destination on
  the rollup, not the per-claim trigger. The identity
  ultimately is the destination/pubkey bound at or before
  the first credit; registration or change needs a
  domain-separated signature from the identity key plus
  proof of control of the new destination, under a
  timelock/two-step change with cancellation, claims
  during the window paying the old destination. If no
  destination is bound, a production attributed claim
  refuses and the amount stays claimable -- it never
  moves to the paid ledger and never to the triggerer.
  Unattributed (None) buckets have no payee, are never
  the triggerer's, and stay until bound or governance
  decides; legacy string buckets are paid-ledger-only
  until bound via an earning credential, retroactively
  unprovable. A signed self-claim only was rejected (hot
  key, liveness/key-loss stranding, replay/phishing
  surface, and it authenticates the string-binder, not
  the earner), as was an enforcement minimum (it strands
  exit/wind-down dust, the journals record no age, and a
  legacy-shape entry would bypass it). A recipient-set
  minimum/opt-out is an allowed production preference,
  not a protocol gate.
- Cadence advisory, no gate: due at the threshold OR at
  the maximum unclaimed age, whichever first; a claim
  below the threshold, at any age, still applies exactly
  as before section 17, and journals/replay are
  unchanged. Thresholds are per unit, with no conversion
  invented: 100,000 sats for the sats claims (0.001 BTC;
  US$ 47.50 at the paper's US$ 47,500 level, US$ 90 at
  the US$ 90,000 design base -- around the economics
  seat's US$ 50, where a US$ 0.10-1.00 claim cost is
  0.2-2%) and 5,000 quote cents for the re-centring
  keeper's cents valued at the booked centre. Maximum
  age 30 days for keeper/HP/recentre/unallocated-
  insurance; a 365-day reminder for the unallocated-LP
  holder, because dispersed small holders forced monthly
  would burn over 12% (a 0.1% holder accrues US$ 8/yr
  at the section 8 base; a US$ 1 claim is 12.5% of
  that). The age is a caller assertion: the journals
  record no timestamps, and none are added, because the
  judge is advisory. Zero claimable is never due,
  however old.

Value is exact: the re-centring keeper's base cents
times the booked centre rate (quote cents per base cent)
plus quote cents, as a Fraction, so a boundary case
(exactly 5,000) is judged exactly, never by float
rounding. The reported claimable is that exact value
floored to whole units. Malformed input refuses whole by
raising AttributedClaimPolicyError: claimable amounts are
strict ints >= 0 (bool is not an int), the rate strict
positive ints, the maximum age a strict positive int, and
the optional age a strict int >= 0 or None.

Honest limits. This is a pure policy judge, wired into
bound_amm.py as the advisory recentre_keeper_claim_due()
accessor and into composed.py as
pool_recentre_keeper_claim_due() / keeper_claim_due() /
hp_claim_due() / unallocated_insurance_claim_due() /
unallocated_lp_claim_due_for(), which derive the
claimable amounts (and, for the re-centring keeper, the
centre rate) themselves; the optional age remains a
caller assertion. It journals nothing and gates nothing:
the claims, their payouts, journal shapes and replay are
unchanged, so legacy journals load exactly as before.
The prototype cannot enforce destination binding: until
the rollup registry exists these claims are ledger moves,
not payment, and the earning-event identity is still a
caller-asserted string (an upstream forgery/squatting
surface the binding rule does not close). Permissionless
triggering can force timing (tax/accounting/dust/
privacy-linkage) on a beneficiary; the claim credits the
paid ledger and the actual transfer is owner-batched in
production. Who authorizes a draw / draw_in_kind is
decided in section 19 (the journaled gap event); what a
nonzero protocol budget would pay stays open.
Reopening at the section 8 gate-2 review (US$ 250k TVL /
six months), or earlier on forced-claim harm, destination
fraud, journal bloat or inactive balances; the threshold
rule of thumb is 50-100x the measured transaction cost,
dropping toward US$ 10 if cost settles at US$ 0.10.
Judgements are spec-shaped values: a forged or type-flipped construction refuses with the same error, and error messages render malformed values bounded and failure-proof (a hostile __repr__ or a huge int cannot leak a foreign exception), as verified by scripts/verify_policy_properties.py (Phase 3 preparation, twelfth part). Signet/test design only: no mainnet, no token, no real
funds.
"""

from dataclasses import dataclass
from fractions import Fraction

# DECISIONS.md section 17 (council, 2026-12-16): sats
# claims due at 100,000 sats claimable (0.001 BTC) or a
# 30-day-old unclaimed accrual; the re-centring keeper's
# in-kind cents due at 5,000 quote cents of value at the
# booked centre or 30 days; the unallocated-LP holder's
# reminder age is 365 days (dispersed small holders).
SATS_CLAIM_THRESHOLD_SATS = 100_000
RECENTRE_KEEPER_CLAIM_THRESHOLD_QUOTE_CENTS = 5_000
MAX_UNCLAIMED_AGE_SECONDS = 30 * 24 * 3600
UNALLOCATED_LP_MAX_UNCLAIMED_AGE_SECONDS = 365 * 24 * 3600


class AttributedClaimPolicyError(Exception):
    """Malformed input to the attributed-claim judge."""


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
class AttributedClaimJudgement:
    """One cadence judgement: due or not, why, and the
    claimable (exact value floored to whole units of the
    claim's own denomination), threshold and maximum
    unclaimed age it was judged against."""

    due: bool
    reason: str
    claimable: int
    threshold: int
    max_unclaimed_age_seconds: int

    def __post_init__(self):
        # A judgement is a spec-shaped value, not a bag of
        # fields: a forged or type-flipped construction
        # (due=1, an unknown reason, a float claimable equal
        # to an int, a threshold no section 17 judge uses,
        # a reason its own claimable contradicts) refuses
        # with this module's error instead of travelling as
        # if judged. Only the judges above construct these.
        if type(self.due) is not bool:
            raise AttributedClaimPolicyError(
                f"due must be a strict bool, got {_show(self.due)}")
        if type(self.reason) is not str or self.reason not in (
                "threshold", "max_age", "zero", "not_due"):
            raise AttributedClaimPolicyError(
                f"unknown reason {_show(self.reason)}")
        if self.due != (self.reason in ("threshold", "max_age")):
            raise AttributedClaimPolicyError(
                f"due={self.due} contradicts reason "
                f"{_show(self.reason)}")
        for name in ("claimable", "threshold",
                     "max_unclaimed_age_seconds"):
            if type(getattr(self, name)) is not int:
                raise AttributedClaimPolicyError(
                    f"{name} must be a strict int, got "
                    f"{_show(getattr(self, name))}")
        if self.claimable < 0:
            raise AttributedClaimPolicyError(
                f"claimable must be >= 0, got {_show(self.claimable)}")
        if self.threshold not in (
                SATS_CLAIM_THRESHOLD_SATS,
                RECENTRE_KEEPER_CLAIM_THRESHOLD_QUOTE_CENTS):
            raise AttributedClaimPolicyError(
                f"threshold {_show(self.threshold)} is no "
                "section 17 threshold")
        if self.max_unclaimed_age_seconds <= 0:
            raise AttributedClaimPolicyError(
                "max_unclaimed_age_seconds must be positive, got "
                f"{_show(self.max_unclaimed_age_seconds)}")
        if self.reason == "zero" and self.claimable != 0:
            raise AttributedClaimPolicyError(
                "reason 'zero' with a nonzero claimable")
        if self.reason == "threshold" \
                and self.claimable < self.threshold:
            raise AttributedClaimPolicyError(
                "reason 'threshold' below its threshold")
        if self.reason in ("max_age", "not_due") \
                and self.claimable >= self.threshold:
            raise AttributedClaimPolicyError(
                f"reason {_show(self.reason)} at or above "
                "its threshold")

    def __repr__(self):
        return (
            f"AttributedClaimJudgement(due={self.due!r}, "
            f"reason={self.reason!r}, "
            f"claimable={_show_int(self.claimable)}, "
            f"threshold={_show_int(self.threshold)}, "
            "max_unclaimed_age_seconds="
            f"{_show_int(self.max_unclaimed_age_seconds)})")


def _strict_int(name, value):
    if type(value) is not int:
        raise AttributedClaimPolicyError(
            f"{name} must be a strict int, got {_show(value)}")
    return value


def _check_age(unclaimed_age_seconds):
    if unclaimed_age_seconds is not None:
        _strict_int("unclaimed_age_seconds",
                    unclaimed_age_seconds)
        if unclaimed_age_seconds < 0:
            raise AttributedClaimPolicyError(
                "unclaimed_age_seconds must be >= 0, "
                f"got {_show(unclaimed_age_seconds)}")


def _judge(value, threshold, max_unclaimed_age_seconds,
           unclaimed_age_seconds):
    claimable = value.numerator // value.denominator

    def result(due, reason):
        return AttributedClaimJudgement(
            due=due, reason=reason, claimable=claimable,
            threshold=threshold,
            max_unclaimed_age_seconds=
            max_unclaimed_age_seconds)

    if value == 0:
        return result(False, "zero")
    if value >= threshold:
        return result(True, "threshold")
    if unclaimed_age_seconds is not None \
            and unclaimed_age_seconds \
            >= max_unclaimed_age_seconds:
        return result(True, "max_age")
    return result(False, "not_due")


def judge_sats_claim(claimable_sats, *,
                     unclaimed_age_seconds=None,
                     max_unclaimed_age_seconds=
                     MAX_UNCLAIMED_AGE_SECONDS):
    """Judge whether a sats attributed claim is due
    (section 17): the executing-keeper, hedge-provider
    and unallocated-insurance claims at the 30-day
    maximum age, the unallocated-LP holder claim passing
    UNALLOCATED_LP_MAX_UNCLAIMED_AGE_SECONDS. Reasons:
    due -- "threshold", "max_age"; not due -- "zero"
    (nothing claimable, however old), "not_due". When
    both due conditions hold the reason is "threshold":
    the amount rule is the primary cadence, the age rule
    its small-balance backstop.
    """
    _strict_int("claimable_sats", claimable_sats)
    if claimable_sats < 0:
        raise AttributedClaimPolicyError(
            f"claimable_sats must be >= 0, "
            f"got {_show(claimable_sats)}")
    _strict_int("max_unclaimed_age_seconds",
                max_unclaimed_age_seconds)
    if max_unclaimed_age_seconds <= 0:
        raise AttributedClaimPolicyError(
            "max_unclaimed_age_seconds must be positive, "
            f"got {_show(max_unclaimed_age_seconds)}")
    _check_age(unclaimed_age_seconds)
    return _judge(Fraction(claimable_sats),
                  SATS_CLAIM_THRESHOLD_SATS,
                  max_unclaimed_age_seconds,
                  unclaimed_age_seconds)


def judge_recentre_keeper_claim(base_claimable_cents,
                                quote_claimable_cents,
                                centre_rate_num,
                                centre_rate_den, *,
                                unclaimed_age_seconds=None):
    """Judge whether a re-centring keeper's bounty claim
    is due (section 17). The rate is the booked centre
    rate, quote cents per base cent, as an exact
    rational; the claimable value at that rate is judged
    against 5,000 quote cents, or a 30-day-old unclaimed
    accrual. Reasons as judge_sats_claim.
    """
    for name, value in (
            ("base_claimable_cents", base_claimable_cents),
            ("quote_claimable_cents",
             quote_claimable_cents)):
        _strict_int(name, value)
        if value < 0:
            raise AttributedClaimPolicyError(
                f"{name} must be >= 0, got {_show(value)}")
    for name, value in (("centre_rate_num", centre_rate_num),
                        ("centre_rate_den",
                         centre_rate_den)):
        _strict_int(name, value)
        if value <= 0:
            raise AttributedClaimPolicyError(
                f"{name} must be positive, got {_show(value)}")
    _check_age(unclaimed_age_seconds)
    value = (Fraction(base_claimable_cents * centre_rate_num,
                      centre_rate_den)
             + quote_claimable_cents)
    return _judge(
        value,
        RECENTRE_KEEPER_CLAIM_THRESHOLD_QUOTE_CENTS,
        MAX_UNCLAIMED_AGE_SECONDS, unclaimed_age_seconds)
