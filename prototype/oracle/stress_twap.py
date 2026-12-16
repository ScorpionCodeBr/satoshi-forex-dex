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
# Signet/test design only. No mainnet, no token, no real funds.

from dataclasses import dataclass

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


@dataclass(frozen=True)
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


def _require_positive_cents(name, value):
    # bool is a subclass of int; True is not a price.
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"{name} must be a positive integer (USD cents)")
    return value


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


def _validate_samples(samples, hour_start, hour_end):
    """Return {ts: cents} for the hour, refusing malformed series.

    Samples are (epoch_seconds, price_cents) per-minute medians.
    Both boundary samples must exist (they are the stress trigger's
    inputs; interpolating a boundary would invent the trigger), and
    timestamps must be strictly increasing integers with positive
    integer cent prices. Samples outside the hour are ignored only
    after validation, so a malformed series cannot hide off-window.
    """
    if not samples:
        raise ValueError("sample series is empty")
    by_ts = {}
    previous_ts = None
    for sample in samples:
        try:
            ts, cents = sample
        except (TypeError, ValueError):
            raise ValueError(
                f"sample {sample!r} is not a (timestamp, cents) pair"
            ) from None
        if not isinstance(ts, int) or isinstance(ts, bool):
            raise ValueError(f"sample timestamp {ts!r} is not an integer")
        _require_positive_cents("sample price", cents)
        if previous_ts is not None and ts <= previous_ts:
            raise ValueError(
                "sample timestamps must be strictly increasing "
                f"({previous_ts} then {ts})")
        previous_ts = ts
        by_ts[ts] = cents
    for boundary, name in ((hour_start, "hour_start"),
                           (hour_end, "hour_end")):
        if boundary not in by_ts:
            raise ValueError(
                f"no sample at {name} ({boundary}); the within-hour "
                "move cannot be read without both boundary prices")
    return {ts: c for ts, c in by_ts.items() if hour_start <= ts <= hour_end}


def _window_gap(by_ts, start, end):
    """Largest uncovered stretch inside [start, end], in seconds."""
    stamps = [start] + sorted(ts for ts in by_ts if start < ts < end) + [end]
    return max(b - a for a, b in zip(stamps, stamps[1:]))


def select_from_samples(samples, hour_end, previous_hour_twap_cents):
    """Select from per-minute samples covering [hour_end-3600, hour_end].

    Reuses oracle.twap (trapezoid over the samples, the Phase 1
    construction) for both windows; the sibling module is imported
    lazily, matching this package's flat layout (the oracle
    directory on sys.path, as the tests arrange). oracle.py does not
    import this module, so there is no cycle. Trigger comparisons
    still run on integer boundary cents, never on the float TWAPs;
    TWAP dollars convert to cents with round(), as build_round does.

    Coverage is judged per window before any TWAP is computed: a
    gap over MAX_SAMPLE_GAP_SECONDS in the last 15 minutes of a
    stress hour raises StressWindowDataMissing; the same gap
    anywhere in the hour refuses the 1-hour TWAP. Interpolation
    across missing minutes is never attested as data.
    """
    if not isinstance(hour_end, int) or isinstance(hour_end, bool):
        raise ValueError("hour_end must be an integer epoch second")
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

    try:
        from oracle import twap
    except ImportError as exc:
        raise ImportError(
            "select_from_samples needs the sibling oracle module on "
            "sys.path (flat prototype/oracle layout)") from exc
    dollar_samples = [(ts, by_ts[ts] / 100) for ts in sorted(by_ts)]
    hour_twap_cents = int(round(
        twap(dollar_samples, hour_start, hour_end) * 100))
    quarter_twap_cents = int(round(
        twap(dollar_samples, stress_start, hour_end) * 100))
    return select_attested_price(
        by_ts[hour_start], by_ts[hour_end], hour_twap_cents,
        quarter_twap_cents, previous_hour_twap_cents)


@dataclass(frozen=True)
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


def select_amm_rate(samples):
    """Select the latest full 5-minute TWAP from per-minute samples.

    ``samples`` are (epoch_seconds, price_cents) per-minute
    medians, the same shape select_from_samples takes. The
    window is the latest fully covered 300s span on the
    per-minute grid (oracle.latest_full_window): every minute
    of it must be present, so the attested price is never
    interpolation across missing minutes, and a series with no
    complete 5-minute window refuses instead of shortening.
    Malformed samples (non-integer or non-increasing
    timestamps, non-positive or non-integer cent prices)
    refuse whole, as in _validate_samples.
    """
    if not samples:
        raise ValueError("sample series is empty")
    previous_ts = None
    for sample in samples:
        try:
            ts, cents = sample
        except (TypeError, ValueError):
            raise ValueError(
                f"sample {sample!r} is not a (timestamp, cents) pair"
            ) from None
        if not isinstance(ts, int) or isinstance(ts, bool):
            raise ValueError(f"sample timestamp {ts!r} is not an integer")
        _require_positive_cents("sample price", cents)
        if previous_ts is not None and ts <= previous_ts:
            raise ValueError(
                "sample timestamps must be strictly increasing "
                f"({previous_ts} then {ts})")
        previous_ts = ts
    try:
        from oracle import latest_full_window, twap
    except ImportError as exc:
        raise ImportError(
            "select_amm_rate needs the sibling oracle module on "
            "sys.path (flat prototype/oracle layout)") from exc
    dollar_samples = [(ts, cents / 100) for ts, cents in samples]
    found = latest_full_window(dollar_samples, AMM_RATE_WINDOW_SECONDS)
    if found is None:
        raise ValueError(
            "no fully covered 5-minute window in the sample series; "
            "refusing to attest an amm_rate over missing minutes")
    start, end, window = found
    return AmmRateSelection(
        attested_price_cents=int(round(twap(window, start, end) * 100)),
        window_seconds=AMM_RATE_WINDOW_SECONDS,
        twap_start=start, twap_end=end)
