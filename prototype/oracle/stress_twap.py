# SFD Phase 2 stress-TWAP selection (DECISIONS.md section 3).
#
# Pure, deterministic selection of the attested BTC/USD price for one
# hour. This module is NOT wired into signing: Phase 1 keeps the
# plain 1-hour TWAP, and oracle.build_round / verify_round still
# require twap_window_seconds == 3600. The Phase 2 attestation
# format that carries the signed window length (3600 or 900) now
# exists as attestation_v2.py (builder + validator, judged against
# this module's stress/breaker readings); wiring it into FROST
# signing is the remaining Phase 2 step. The amm_rate purpose
# attests the whitepaper section 5 five-minute TWAP instead:
# select_amm_rate below produces that 300s selection from the
# same per-minute samples; how often it is called (cadence) and
# who pays the keeper stay unspecified.
#
# Two different 20% triggers, kept apart on purpose (DECISIONS.md
# section 3):
#
#   1. Window shortening (stress) reads the within-hour spot move:
#      price at the start of the hour against price at the end.
#      Strictly over 20% attests the TWAP of the last 15 minutes of
#      the hour instead of the 1-hour TWAP; exactly +/-20% does not
#      fire. Applies to settlement and roll-check attestations alike.
#   2. Circuit breaker reads hour-over-hour TWAP: this hour's plain
#      1-hour TWAP against the previous hour's plain 1-hour TWAP,
#      strictly over 20%. Never the shortened attested price, never
#      the within-hour move. This module only reports the flag; the
#      policy it triggers is the whitepaper's (section 5: a >20% BTC
#      move in 1 hour pauses minting for 1 hour and requires 6-of-7
#      signatures for settlement), enforced by the Phase 2 caller,
#      not here.
#
# So a -30% crash hour from a flat $90,000 (linear path) fires
# shortening at once -- last-15-minute TWAP $66,375, not the 1-hour
# $76,500 -- but not the breaker: $76,500 is only -15% against the
# previous hour's $90,000. The breaker fires at the next hourly
# check if the move continues. The converse also happens: a slow
# drift can trip the breaker in an hour whose within-hour move never
# exceeds 20%, leaving the attested price the 1-hour TWAP.
#
# SFD specifics (DECISIONS.md section 3): the shortening applies to
# the BTC/USD leg only. The EUR/USD leg (daily reference fix plus
# live feeds), the derived BTC/EUR cross, and the 0.5%
# cross-divergence halt are unchanged; a stress hour shortens one
# leg of the cross and the halt remains the guard if the legs
# disagree. Nothing here touches the EUR leg.
#
# All prices are integer USD cents and both trigger comparisons use
# integer cross-multiplication (|end - start| * 5 > start), so the
# 20% boundary is exact: exactly +/-20% does not fire, one cent past
# it does, with no floating-point boundary error.
#
# Fail-closed: if stress fires but the 15-minute TWAP is missing
# (precomputed input) or the last-15-minute samples are missing or
# gapped (sample input), StressWindowDataMissing is raised. There
# is deliberately no fallback to the 1-hour TWAP in a stress hour:
# that fallback would silently restore the lag loss the decision
# removes. In a normal hour the 15-minute TWAP is not needed and
# may be omitted.
#
# The sample TWAPs are exact too: the Phase 1 trapezoid
# geometry (oracle.twap, linear interpolation at the window
# bounds) computed in fractions.Fraction over integer cents,
# with round() -- half-even -- on the exact rational. Float
# dollars decided an exact half cent, reachable at ordinary
# BTC prices, by summation noise, so two honest
# implementations could attest different cents for one hour;
# Phase 1 still rounds a float and can differ by that cent.
# Series, pairs and scalars are strict (a generator is
# materialized once; dicts, sets, int subclasses and hostile
# objects refuse whole with ValueError and a bounded message),
# the 5-minute window is found from the grid timestamps
# present rather than by stepping across the span, and the
# selection dataclasses are spec-shaped values a forged
# construction cannot travel as. Verified by
# scripts/verify_stress_twap_properties.py (Phase 3
# preparation), which also records the honest limits.
#
# Signet/test design only. No mainnet, no token, no real funds.

from dataclasses import dataclass
from fractions import Fraction

NORMAL_WINDOW_SECONDS = 3600
STRESS_WINDOW_SECONDS = 900
AMM_RATE_WINDOW_SECONDS = 300
# Per-minute medians are the Phase 1 sample shape (oracle.py
# latest_full_window); a wider gap inside a window means the TWAP
# would be interpolation across missing minutes, not data.
MAX_SAMPLE_GAP_SECONDS = 60


class StressWindowDataMissing(ValueError):
    """Stress fired but the 15-minute window data is unavailable.

    Raised instead of falling back to the 1-hour TWAP. The caller
    must not attest this hour until the last-15-minute data exists.
    """


def _show(value):
    """Bounded, failure-proof rendering for error messages.

    A malformed value must refuse with this module's error,
    never leak whatever its __repr__ raises (a hostile object,
    or the int-to-string digit limit on a huge int), and never
    build an unbounded message from a huge string or container.
    """
    if type(value) is int and value.bit_length() > 256:
        return f"<int with {value.bit_length()} bits>"
    if isinstance(value, (str, bytes, list, tuple, dict, set,
                          frozenset)) and len(value) > 40:
        return f"<{type(value).__name__} of length {len(value)}>"
    try:
        text = repr(value)
    except Exception:
        return f"<unrepresentable {type(value).__name__}>"
    return text[:77] + "..." if len(text) > 80 else text


def _show_int(value):
    """Bounded rendering of a validated strict int."""
    if value.bit_length() > 256:
        return f"<int with {value.bit_length()} bits>"
    return str(value)


def _require_positive_cents(name, value):
    # Strict int: bool and int subclasses are not prices, and an
    # equal-valued float/Decimal/Fraction is a type flip.
    if type(value) is not int or value <= 0:
        raise ValueError(
            f"{name} must be a positive integer (USD cents), "
            f"got {_show(value)}")
    return value


def _require_int(name, value):
    if type(value) is not int:
        raise ValueError(f"{name} must be a strict int, got {_show(value)}")
    return value


@dataclass(frozen=True, repr=False)
class StressTwapSelection:
    """Which BTC/USD price one hour attests, and the breaker state.

    ``window_seconds`` is the window the Phase 2 attestation format
    must carry (3600 normal, 900 stress). ``stress`` (window
    shortening) and ``breaker_active`` (whitepaper section 5 mint
    pause + 6-of-7 settlement) are independent: either can be true
    without the other. ``hour_twap_cents`` is always the plain
    1-hour TWAP (the breaker's input), even when the attested price
    is the shortened one. ``quarter_hour_twap_cents`` is None only
    in a normal hour where it was not supplied.
    """

    attested_price_cents: int
    window_seconds: int
    stress: bool
    breaker_active: bool
    hour_twap_cents: int
    quarter_hour_twap_cents: int | None
    detail: str = ""

    def __post_init__(self):
        # Spec-shaped value: attestation_v2 takes a selection's
        # price and window as signed facts, so a forged or
        # type-flipped construction (stress with the 3600s
        # window, an attested price that is neither window's
        # TWAP) refuses here. Stress/breaker themselves cannot
        # be re-derived -- the boundary spots and previous TWAP
        # are not carried -- so shape is what is judged.
        _require_positive_cents("attested_price_cents",
                                self.attested_price_cents)
        _require_positive_cents("hour_twap_cents", self.hour_twap_cents)
        if self.quarter_hour_twap_cents is not None:
            _require_positive_cents("quarter_hour_twap_cents",
                                    self.quarter_hour_twap_cents)
        _require_int("window_seconds", self.window_seconds)
        for name in ("stress", "breaker_active"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(
                    f"{name} must be a strict bool, "
                    f"got {_show(getattr(self, name))}")
        if type(self.detail) is not str:
            raise ValueError(f"detail must be a string, "
                             f"got {_show(self.detail)}")
        if self.stress:
            if self.window_seconds != STRESS_WINDOW_SECONDS:
                raise ValueError(
                    "a stress selection carries the "
                    f"{STRESS_WINDOW_SECONDS}s window, "
                    f"not {_show_int(self.window_seconds)}")
            if self.quarter_hour_twap_cents is None:
                raise ValueError(
                    "a stress selection without the last-15-minute "
                    "TWAP is the fallback section 3 refuses")
            if self.attested_price_cents != self.quarter_hour_twap_cents:
                raise ValueError(
                    "a stress selection attests the last-15-minute "
                    "TWAP, not another price")
        else:
            if self.window_seconds != NORMAL_WINDOW_SECONDS:
                raise ValueError(
                    "a normal selection carries the "
                    f"{NORMAL_WINDOW_SECONDS}s window, "
                    f"not {_show_int(self.window_seconds)}")
            if self.attested_price_cents != self.hour_twap_cents:
                raise ValueError(
                    "a normal selection attests the 1-hour TWAP, "
                    "not another price")

    def __repr__(self):
        quarter = ("None" if self.quarter_hour_twap_cents is None
                   else _show_int(self.quarter_hour_twap_cents))
        return (
            "StressTwapSelection(attested_price_cents="
            f"{_show_int(self.attested_price_cents)}, "
            f"window_seconds={self.window_seconds}, "
            f"stress={self.stress}, "
            f"breaker_active={self.breaker_active}, "
            f"hour_twap_cents={_show_int(self.hour_twap_cents)}, "
            f"quarter_hour_twap_cents={quarter}, "
            f"detail={self.detail[:80]!r}"
            f"{'...' if len(self.detail) > 80 else ''})")


def _move_exceeds_20pct(reference_cents, value_cents):
    return abs(value_cents - reference_cents) * 5 > reference_cents


def stress_window_fires(hour_start_cents, hour_end_cents):
    """Within-hour spot move strictly over 20% (DECISIONS.md s.3)."""
    _require_positive_cents("hour_start_cents", hour_start_cents)
    _require_positive_cents("hour_end_cents", hour_end_cents)
    return _move_exceeds_20pct(hour_start_cents, hour_end_cents)


def circuit_breaker_fires(previous_hour_twap_cents, hour_twap_cents):
    """Hour-over-hour plain 1-hour TWAP move strictly over 20%."""
    _require_positive_cents(
        "previous_hour_twap_cents", previous_hour_twap_cents)
    _require_positive_cents("hour_twap_cents", hour_twap_cents)
    return _move_exceeds_20pct(previous_hour_twap_cents, hour_twap_cents)


def select_attested_price(hour_start_cents, hour_end_cents,
                          hour_twap_cents, quarter_hour_twap_cents=None,
                          previous_hour_twap_cents=None):
    """Select one hour's attested BTC/USD price from precomputed inputs.

    ``hour_start_cents``/``hour_end_cents`` are the spot prices at
    the hour boundaries (the within-hour move the stress trigger
    reads); ``hour_twap_cents`` is the plain 1-hour TWAP;
    ``quarter_hour_twap_cents`` is the TWAP of the last 15 minutes,
    required only when stress fires; ``previous_hour_twap_cents``
    is the previous hour's plain 1-hour TWAP (the breaker's
    reference) and is always required -- without it the breaker
    state is unknown, and unknown is not "inactive".

    Inputs are not cross-checked against each other: a TWAP outside
    the start/end range is legitimate when the intra-hour path
    overshoots an endpoint. Deriving the TWAPs from samples is
    select_from_samples; signing the selection is Phase 2 work.
    """
    _require_positive_cents("hour_start_cents", hour_start_cents)
    _require_positive_cents("hour_end_cents", hour_end_cents)
    _require_positive_cents("hour_twap_cents", hour_twap_cents)
    _require_positive_cents(
        "previous_hour_twap_cents", previous_hour_twap_cents)
    if quarter_hour_twap_cents is not None:
        _require_positive_cents(
            "quarter_hour_twap_cents", quarter_hour_twap_cents)

    stress = _move_exceeds_20pct(hour_start_cents, hour_end_cents)
    # Breaker reads plain 1-hour TWAPs only, even when stress
    # shortens the attested window.
    breaker_active = _move_exceeds_20pct(
        previous_hour_twap_cents, hour_twap_cents)

    if stress:
        if quarter_hour_twap_cents is None:
            raise StressWindowDataMissing(
                "within-hour move exceeds 20% but the last-15-minute "
                "TWAP is missing; refusing to fall back to the "
                "1-hour TWAP (DECISIONS.md section 3)")
        attested = quarter_hour_twap_cents
        window = STRESS_WINDOW_SECONDS
        detail = ("within-hour move exceeds 20%: attest the "
                  "15-minute TWAP (DECISIONS.md section 3)")
    else:
        attested = hour_twap_cents
        window = NORMAL_WINDOW_SECONDS
        detail = "within-hour move within 20%: attest the 1-hour TWAP"
    if breaker_active:
        detail += ("; hour-over-hour TWAP move exceeds 20%: circuit "
                   "breaker active (whitepaper section 5: minting "
                   "pauses for 1 hour, settlement requires 6-of-7)")

    return StressTwapSelection(
        attested_price_cents=attested,
        window_seconds=window,
        stress=stress,
        breaker_active=breaker_active,
        hour_twap_cents=hour_twap_cents,
        quarter_hour_twap_cents=quarter_hour_twap_cents,
        detail=detail)


def _validated_series(samples):
    """Materialize and validate one sample series, whole.

    Samples are (epoch_seconds, price_cents) per-minute medians
    in a list, tuple or any honest iterable (a generator is
    consumed exactly once). A dict, set or string is not a
    series -- dicts unpack by key and attested a price before
    this check -- and a pair is a tuple or list of two, with a
    strict-int timestamp and positive strict-int cents,
    timestamps strictly increasing. Anything else, including
    an iterable that raises, refuses with ValueError.
    """
    if samples is None or isinstance(
            samples, (str, bytes, dict, set, frozenset)):
        raise ValueError(
            f"sample series {_show(samples)} is not a series of "
            "(timestamp, cents) pairs")
    try:
        items = list(samples)
    except Exception:
        raise ValueError(
            "sample series is not an iterable of "
            "(timestamp, cents) pairs") from None
    if not items:
        raise ValueError("sample series is empty")
    series = []
    previous_ts = None
    for sample in items:
        if not isinstance(sample, (tuple, list)) or len(sample) != 2:
            raise ValueError(
                f"sample {_show(sample)} is not a "
                "(timestamp, cents) pair")
        ts, cents = sample
        _require_int("sample timestamp", ts)
        _require_positive_cents("sample price", cents)
        if previous_ts is not None and ts <= previous_ts:
            raise ValueError(
                "sample timestamps must be strictly increasing "
                f"({_show_int(previous_ts)} then {_show_int(ts)})")
        previous_ts = ts
        series.append((ts, cents))
    return series


def _validate_samples(samples, hour_start, hour_end):
    """Return {ts: cents} for the hour, refusing malformed series.

    Both boundary samples must exist (they are the stress
    trigger's inputs; interpolating a boundary would invent
    the trigger). Samples outside the hour are ignored only
    after validation, so a malformed series cannot hide
    off-window.
    """
    by_ts = dict(_validated_series(samples))
    for boundary, name in ((hour_start, "hour_start"),
                           (hour_end, "hour_end")):
        if boundary not in by_ts:
            raise ValueError(
                f"no sample at {name} ({_show_int(boundary)}); the "
                "within-hour move cannot be read without both "
                "boundary prices")
    return {ts: c for ts, c in by_ts.items()
            if hour_start <= ts <= hour_end}


def _twap_cents(samples, start, end):
    """Exact trapezoid TWAP in cents over [start, end].

    The Phase 1 geometry (oracle.twap): linear interpolation
    at the window bounds, trapezoid over the samples inside.
    Computed in Fraction over integer cents and rounded with
    round() -- half-even -- on the exact rational, so an exact
    half cent is decided by the stated rule, not by float
    summation noise, and no magnitude overflows. Callers
    guarantee the series covers the window.
    """
    def price_at(ts):
        if ts <= samples[0][0]:
            return Fraction(samples[0][1])
        if ts >= samples[-1][0]:
            return Fraction(samples[-1][1])
        for (t0, p0), (t1, p1) in zip(samples, samples[1:], strict=False):
            if t0 <= ts <= t1:
                return p0 + Fraction((p1 - p0) * (ts - t0), t1 - t0)
        return Fraction(samples[-1][1])

    points = [(start, price_at(start))]
    points += [(ts, Fraction(c)) for ts, c in samples
               if start < ts < end]
    points.append((end, price_at(end)))
    area = sum(Fraction(t1 - t0) * (p0 + p1) / 2
               for (t0, p0), (t1, p1) in zip(points, points[1:], strict=False))
    return round(area / (end - start))


def _window_gap(by_ts, start, end):
    """Largest uncovered stretch inside [start, end], in seconds."""
    stamps = [start] + sorted(ts for ts in by_ts if start < ts < end) + [end]
    return max(b - a for a, b in zip(stamps, stamps[1:], strict=False))


def select_from_samples(samples, hour_end, previous_hour_twap_cents):
    """Select from per-minute samples covering [hour_end-3600, hour_end].

    Both windows use the Phase 1 trapezoid geometry
    (oracle.twap) in exact rational arithmetic over integer
    cents (_twap_cents): trigger comparisons run on integer
    boundary cents, and round() half-even on the exact TWAP
    decides a half cent, where float dollars let summation
    noise decide it.

    Coverage is judged per window before any TWAP is computed: a
    gap over MAX_SAMPLE_GAP_SECONDS in the last 15 minutes of a
    stress hour raises StressWindowDataMissing; the same gap
    anywhere in the hour refuses the 1-hour TWAP. Interpolation
    across missing minutes is never attested as data.
    """
    _require_int("hour_end", hour_end)
    _require_positive_cents(
        "previous_hour_twap_cents", previous_hour_twap_cents)
    hour_start = hour_end - NORMAL_WINDOW_SECONDS
    stress_start = hour_end - STRESS_WINDOW_SECONDS
    by_ts = _validate_samples(samples, hour_start, hour_end)

    stress = _move_exceeds_20pct(by_ts[hour_start], by_ts[hour_end])
    if stress and _window_gap(by_ts, stress_start, hour_end) \
            > MAX_SAMPLE_GAP_SECONDS:
        raise StressWindowDataMissing(
            "within-hour move exceeds 20% but last-15-minute samples "
            f"have a gap over {MAX_SAMPLE_GAP_SECONDS}s; refusing to "
            "fall back to the 1-hour TWAP (DECISIONS.md section 3)")
    if _window_gap(by_ts, hour_start, hour_end) > MAX_SAMPLE_GAP_SECONDS:
        raise ValueError(
            f"hour samples have a gap over {MAX_SAMPLE_GAP_SECONDS}s; "
            "the 1-hour TWAP would interpolate across missing minutes")

    inside = [(ts, by_ts[ts]) for ts in sorted(by_ts)]
    hour_twap_cents = _twap_cents(inside, hour_start, hour_end)
    quarter_twap_cents = _twap_cents(inside, stress_start, hour_end)
    return select_attested_price(
        by_ts[hour_start], by_ts[hour_end], hour_twap_cents,
        quarter_twap_cents, previous_hour_twap_cents)


@dataclass(frozen=True, repr=False)
class AmmRateSelection:
    """One 5-minute TWAP selection for an amm_rate round.

    Carries exactly what attestation_v2.build_round_v2 reads
    (``attested_price_cents`` + ``window_seconds``) plus the
    window bounds the caller passes as twap_end. No stress or
    breaker reading rides along: those stay the keeper's own
    hourly readings (select_attested_price), judged at booking.
    """

    attested_price_cents: int
    window_seconds: int
    twap_start: int
    twap_end: int

    def __post_init__(self):
        # Spec-shaped, as StressTwapSelection: the 300s window
        # on the per-minute grid, nothing else travels as an
        # amm_rate selection.
        _require_positive_cents("attested_price_cents",
                                self.attested_price_cents)
        _require_int("window_seconds", self.window_seconds)
        _require_int("twap_start", self.twap_start)
        _require_int("twap_end", self.twap_end)
        if self.window_seconds != AMM_RATE_WINDOW_SECONDS:
            raise ValueError(
                "an amm_rate selection carries the "
                f"{AMM_RATE_WINDOW_SECONDS}s window, "
                f"not {_show_int(self.window_seconds)}")
        if self.twap_end - self.twap_start != AMM_RATE_WINDOW_SECONDS:
            raise ValueError(
                "an amm_rate window spans exactly "
                f"{AMM_RATE_WINDOW_SECONDS}s, start to end")
        if self.twap_end % MAX_SAMPLE_GAP_SECONDS:
            raise ValueError(
                "an amm_rate window sits on the per-minute grid")

    def __repr__(self):
        return (
            "AmmRateSelection(attested_price_cents="
            f"{_show_int(self.attested_price_cents)}, "
            f"window_seconds={self.window_seconds}, "
            f"twap_start={_show_int(self.twap_start)}, "
            f"twap_end={_show_int(self.twap_end)})")


def select_amm_rate(samples):
    """Select the latest full 5-minute TWAP from per-minute samples.

    ``samples`` are (epoch_seconds, price_cents) per-minute
    medians, the same shape select_from_samples takes. The
    window is the latest fully covered 300s span on the
    per-minute grid (the window oracle.latest_full_window
    defines): every minute of it must be present, so the
    attested price is never interpolation across missing
    minutes, off-grid samples do not enter it, and a series
    with no complete 5-minute window refuses instead of
    shortening. Candidate ends are the grid timestamps
    actually present, so the search costs the series length,
    not its span -- stepping 60s at a time across the span
    took 10.0s of CPU for two samples ten years apart.
    Malformed samples refuse whole (_validated_series), and
    the TWAP is exact (_twap_cents).
    """
    by_ts = dict(_validated_series(samples))
    step = MAX_SAMPLE_GAP_SECONDS
    for end in sorted((ts for ts in by_ts if ts % step == 0),
                      reverse=True):
        start = end - AMM_RATE_WINDOW_SECONDS
        window = [(ts, by_ts[ts])
                  for ts in range(start, end + 1, step)
                  if ts in by_ts]
        if len(window) == AMM_RATE_WINDOW_SECONDS // step + 1:
            return AmmRateSelection(
                attested_price_cents=_twap_cents(window, start, end),
                window_seconds=AMM_RATE_WINDOW_SECONDS,
                twap_start=start, twap_end=end)
    raise ValueError(
        "no fully covered 5-minute window in the sample series; "
        "refusing to attest an amm_rate over missing minutes")
