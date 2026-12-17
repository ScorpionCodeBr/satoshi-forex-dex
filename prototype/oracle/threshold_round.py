# SFD v1.0 slice A10, producer half: a v2 price round signed by
# actual threshold shares.
#
# Until now the three pieces existed apart: stress_twap.py selects
# the attested price and window (3600s calm, 900s stress, 300s
# amm_rate), attestation_v2.py builds and validates the unsigned
# v2 round shape, and threshold_dlc.py / frost.py hold the tier
# key shares -- but every v2 test signed with a whole test secret,
# exactly the key nobody is supposed to hold. This module wires
# them: selection -> build_round_v2 under the oracle set's real
# oracle_set_id -> FROST aggregate from named operators' key
# shares (5-of-7 normal, 6-of-7 stress, per-share verified, fresh
# signing nonces, event nonce untouched) -> the signed round is
# released only if attestation_v2.validate_round_v2, the
# independent validator, accepts it for the stated purpose and
# keeper readings under the pinned tier keys.
#
# The interface the booking front consumes is the signed round
# dict itself (attestation_v2.ROUND_V2_FIELDS, signature proven
# by which pinned key verifies) plus tier_pubkeys(events) for the
# pin (pin_terms(events) returns set id + keys from one
# verification). Nothing here books, mints, settles or completes
# a CET: booking.py's ledger and the engine are the consumers
# (engine consumption proved end to end in
# prototype/tests/test_engine_threshold_round.py), and
# the CET step a settlement round implies is still chosen by the
# keeper from the attested price, not signed into the round.
#
# Fail-closed rules, before any signing session opens where the
# rule allows it: the oracle set must verify as a set; the tier
# must exist; stress/breaker readings are required booleans and
# must agree with the selection's own readings when it carries
# them (an amm_rate selection carries none, so the keeper's
# hourly readings are the context, as at booking); a normal-tier
# round during an active breaker is refused outright -- minting
# is paused and every other purpose requires the stress tier, so
# producing one could only serve a bypass; a round whose
# oracle_set_id or threshold_tier is not this set's is never
# signed; builder halts return (None, halts) unsigned, as
# build_round_v2 defines. Below-threshold signer sets are refused
# by threshold_dlc.sign_tier_message before any session opens.
#
# Honest limits: one process holds all seven operators here
# (TierEvent), as in the A9 regtest rehearsal -- this proves the
# selection-to-signed-round path, not operator independence or
# transport (tier_operator.py carries announcement signing over
# transport; round signing over transport is not built). Spot
# inputs are caller-supplied medians inputs, not fetched feeds;
# the readings are keeper context, recorded by the booking
# ledger, not proven here. A signed round is policy evidence,
# not an L1 lock (attestation_v2's limit stands).
#
# Test only. No mainnet keys, no real funds, no real value.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import attestation_v2  # noqa: E402
import oracle as oracle_mod  # noqa: E402

from . import threshold_dlc as td  # noqa: E402


class ThresholdRoundError(Exception):
    pass


def _announcements(events):
    if not isinstance(events, dict) or set(events) != {"normal", "stress"}:
        raise ThresholdRoundError(
            "events must carry exactly the normal and stress tiers")
    anns = {tier: ev.announcement for tier, ev in events.items()}
    failures = td.verify_oracle_set(anns)
    if failures:
        raise ThresholdRoundError(f"unusable oracle set: {failures}")
    return anns


def tier_pubkeys(events):
    """{tier: 32-byte pinned group key} -- the exact shape
    attestation_v2.validate_round_v2 and the booking ledger pin."""
    return {tier: bytes.fromhex(ann["oracle_pubkey"])[1:]
            for tier, ann in _announcements(events).items()}


def pin_terms(events):
    """(oracle_set_id, tier_pubkeys) from one verified oracle set.

    The exact pair engine.Engine.open_vault / booking.pin_vault
    pin, derived in one call so a consumer can never pin a set id
    from one set beside tier keys from another: both come from
    the same _announcements() verification."""
    anns = _announcements(events)
    return (td.oracle_set_id(anns),
            {tier: bytes.fromhex(ann["oracle_pubkey"])[1:]
             for tier, ann in anns.items()})


def sign_round_v2(events, tier, signer_ids, unsigned_round):
    """FROST-sign one unsigned v2 round with a tier's key shares.

    Refuses a round that already carries a signature, claims
    another tier, or pins another oracle set: the tier signs only
    rounds that name it and its own set."""
    anns = _announcements(events)
    if tier not in anns:
        raise ThresholdRoundError(f"unknown tier {tier!r}")
    if not isinstance(unsigned_round, dict):
        raise ThresholdRoundError("round is not an object")
    if "signature" in unsigned_round:
        raise ThresholdRoundError(
            "round already carries a signature; refusing to re-sign")
    if unsigned_round.get("threshold_tier") != tier:
        raise ThresholdRoundError(
            f"round claims tier "
            f"{unsigned_round.get('threshold_tier')!r}, not {tier!r}")
    if unsigned_round.get("oracle_set_id") != td.oracle_set_id(anns):
        raise ThresholdRoundError(
            "round pins a different oracle_set_id than this set")
    if unsigned_round.get("version") != attestation_v2.ATTESTATION_VERSION_V2 \
            or unsigned_round.get("kind") != "sfd_oracle_round":
        raise ThresholdRoundError("round is not a v2 oracle round")
    signature = td.sign_tier_message(
        events[tier], signer_ids,
        oracle_mod.canonical_message(unsigned_round))
    return {**unsigned_round, "signature": signature.hex()}


def produce_signed_round_v2(
        events, *, selection, tier, signer_ids, purpose, stress_fired,
        breaker_active, twap_end, btc_usd_spot_prices,
        btc_eur_spot_prices, eur_usd_prices, ecb_date, now=None,
        **brl_inputs):
    """Selection -> signed, validator-accepted v2 round.

    Returns (signed_round, []) or (None, halts) when the builder
    halts. Raises ThresholdRoundError for policy/shape refusals
    (readings disagreeing with the selection, normal tier during
    a breaker, a signed round the independent validator rejects
    for this purpose) and threshold_dlc.ThresholdDlcError for
    signer-set refusals. `brl_inputs` forwards build_round_v2's
    optional PTAX/BRL keywords unchanged."""
    anns = _announcements(events)
    if tier not in anns:
        raise ThresholdRoundError(f"unknown tier {tier!r}")
    if purpose not in attestation_v2.PURPOSES:
        raise ThresholdRoundError(
            f"purpose {purpose!r} is not one of "
            f"{list(attestation_v2.PURPOSES)}")
    if not isinstance(stress_fired, bool) \
            or not isinstance(breaker_active, bool):
        raise ThresholdRoundError(
            "stress_fired/breaker_active must be booleans from the "
            "keeper's own reading")
    for field, reading in (("stress", stress_fired),
                           ("breaker_active", breaker_active)):
        own = getattr(selection, field, None)
        if own is not None and own is not reading:
            raise ThresholdRoundError(
                f"keeper reading {field}={reading} disagrees with "
                f"the selection's own {own}; refusing to sign a "
                "round under a context its price was not selected in")
    if breaker_active and tier != "stress":
        raise ThresholdRoundError(
            "circuit breaker active: minting is paused and every "
            "other purpose requires the stress (6-of-7) tier; "
            "refusing to produce a normal-tier round")
    unsigned, halts = attestation_v2.build_round_v2(
        selection=selection, twap_end=twap_end,
        btc_usd_spot_prices=btc_usd_spot_prices,
        btc_eur_spot_prices=btc_eur_spot_prices,
        eur_usd_prices=eur_usd_prices, ecb_date=ecb_date,
        threshold_tier=tier, oracle_set_id=td.oracle_set_id(anns),
        now=now, **brl_inputs)
    if halts or unsigned is None:
        return None, halts
    signed = sign_round_v2(events, tier, signer_ids, unsigned)
    verdict = attestation_v2.validate_round_v2(
        signed, tier_pubkeys(events), purpose=purpose,
        stress_fired=stress_fired, breaker_active=breaker_active,
        now=now)
    if not verdict.ok:
        raise ThresholdRoundError(
            f"signed round rejected by the independent validator "
            f"for {purpose}: {list(verdict.failures)}")
    return signed, []
