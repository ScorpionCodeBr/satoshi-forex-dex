# SFD Phase 2 attestation format v2 (threshold oracle round).
#
# Why v2 exists. The Phase 1 round (oracle.py, version 1) cannot
# carry the two Phase 2 rules already decided: DECISIONS.md section 3
# attests the last-15-minute TWAP in a >20% stress hour, but
# verify_round rejects any window but 3600s, so the stress-TWAP
# selection engine (stress_twap.py) had nowhere to sign its result;
# and WHITEPAPER.md section 5 requires 6-of-7 signatures for
# settlement while the circuit breaker is active, but a FROST
# aggregate signature under one group key proves nothing about how
# many signers produced it -- a claimed "signer_count" field would
# be unverifiable text. So each threshold tier gets its own FROST
# group key from a separate DKG (normal 5-of-7, stress 6-of-7), the
# vault terms pin both tier public keys under oracle_set_id, and the
# tier of a round is proven by WHICH pinned key verifies its
# signature, never by the threshold_tier label alone: the label must
# match the verifying key, and a signer_count field is rejected as
# an unknown field. Each tier needs its own pre-signed CET grid and
# its own outcome nonce announcement; a nonce is never reused
# across tiers (the DLC half is Phase 2 wiring, not this module).
#
# Honest enforceability limit, same shape as the sibling SATD
# design: the stress tier is a booking/policy rule for honest
# operation, not an L1 lock. The normal 5-of-7 CET grid exists for
# every funded vault, so five colluding oracles could still confirm
# a normal-grid CET on L1 during a breaker; nothing here makes that
# grid unspendable. The breaker's hard effects are the mint pause,
# booking rejection of normal-tier rounds, and audit evidence. No
# fallback (4-of-7) tier is defined for SFD: the whitepaper does
# not specify one, and importing SATD's fallback would silently
# change every vault's CET grids -- that stays an explicit design
# decision, recorded as open, not taken here.
#
# The window rule is judged against caller-supplied context, not
# trusted from the round, and it is per purpose. For
# "settlement", "roll_check" and "mint" the caller (keeper)
# computes stress_fired and breaker_active from its own
# samples/TWAP history (stress_twap.select_attested_price) and
# this validator requires window 900 exactly when stress fired
# and 3600 exactly when it did not. A signed 900s window in a
# calm hour (spot wearing a TWAP label) and a signed 3600s
# window in a stress hour (the lag loss DECISIONS.md section 3
# removes) both refuse. For "amm_rate" (the rate a bound AMM
# pool centres on, bound_amm.py) the window is always 300s --
# the 5-minute TWAP whitepaper section 5 specifies for AMM
# re-centring ("Settlement and roll prices use the 1-hour TWAP;
# the AMM re-centring uses a 5-minute TWAP") -- calm or
# stress-fired alike; a 3600s or 900s amm_rate round refuses,
# so the pool centre can no longer be booked off the lagged
# settlement window. The shortening applies to the BTC/USD leg
# only; the EUR/USD leg, the derived BTC/EUR cross, and the
# 0.5% cross-divergence halt are unchanged from Phase 1
# (DECISIONS.md section 3, SFD specifics). This is a strict
# shape change for amm_rate only: an amm_rate booking journaled
# under the old 3600/900 rule will now fail replay re-judging
# (the strict-shape precedent); no persisted bound-AMM journal
# exists in the repo, so nothing stored is orphaned by it.
# What this does NOT specify: how often a re-centring round is
# produced or booked (cadence), or who pays the keeper -- no
# cadence SLA is invented here.
#
# Purpose is also caller context: "settlement", "roll_check"
# and "amm_rate" require the stress tier while the breaker is
# active -- an AMM re-centring on a normal-tier round during a
# breaker would move the pool centre on exactly the weaker
# attestation the breaker exists to distrust; "mint" is refused
# outright while the breaker is active (whitepaper section 5
# pauses minting for 1 hour) at any tier, and in a stress hour a
# mint still attests the shortened window, so a new vault's P0 is
# never priced off the lagged 1-hour TWAP the decision rejects.
#
# The optional Phase 2 SATBRL leg (brl_leg.py, WHITEPAPER.md
# section 3.5) rides this format the same way it rides the v1
# round: build_round_v2 takes optional PTAX + live BTC/BRL spot
# inputs (both PTAX sides; the leg binds to their exact
# midpoint, DECISIONS.md section 20) and carries the leg as
# the round's "brl_leg" field; validate_round_v2 judges a present leg field by field (the
# oracle._brl_leg_failures semantic half: priced off this
# round's BTC/USD cents, settlement recomputing, PTAX fresh,
# live median within the exact 50 bps cross threshold), and a
# round without BRL inputs is byte-identical to the shape
# above. Which price a transition binds to -- PTAX-derived
# settlement/roll vs live mint/redeem -- is the consumer's
# rule (engine.py), not this validator's.
#
# This module is pure and NOT wired into Phase 1 signing:
# oracle.build_round / verify_round / attest.py are untouched, and
# a v2 round fails v1 verification (version and field set), so the
# two formats cannot be confused. Signature checking here is plain
# BIP 340 against the pinned tier key; in Phase 2 that key is the
# tier's FROST group key and the signature is the aggregate -- the
# verification equation is the same.
#
# Signet/test design only. No mainnet, no token, no real funds.

import hashlib
import re
import time
from dataclasses import dataclass

from bip340 import schnorr_verify
from oracle import (
    _brl_leg_failures,
    _brl_leg_module,
    BTC_DISCARD_TOL,
    CROSS_TOL_BPS,
    EUR_DISCARD_TOL,
    FRESHNESS_SECONDS,
    LEG_SOURCES,
    MIN_BTC_EUR_SOURCES,
    MIN_BTC_SOURCES,
    MIN_EUR_SOURCES,
    canonical_message,
    cross_divergence_bps,
    derived_btc_eur_cents,
    ecb_reference_failure,
    median_discard,
)

ATTESTATION_VERSION_V2 = 2
NORMAL_WINDOW_SECONDS = 3600
STRESS_WINDOW_SECONDS = 900
# AMM re-centring window (whitepaper section 5): 5 minutes,
# for purpose "amm_rate" only, calm or stress-fired alike.
AMM_RATE_WINDOW_SECONDS = 300
# Signer threshold per tier (whitepaper sections 5/9 table: 5-of-7
# FROST, 6-of-7 in stress). Each tier is its own group key.
TIER_THRESHOLDS = {"normal": 5, "stress": 6}
ORACLE_COUNT = 7
PURPOSES = ("settlement", "roll_check", "mint", "amm_rate")

# Exact writer shape of a signed v2 round: the v1 fields plus the
# tier label and the oracle-set commitment that pins both tier
# keys in the vault terms. Anything else -- a claimed signer_count,
# a second price, a beneficiary -- is not this artifact.
ROUND_V2_FIELDS = {
    "version", "kind", "signed_at", "btc_usd_twap_cents",
    "twap_window_seconds", "twap_start", "twap_end",
    "eur_usd_micro", "btc_eur_derived_cents",
    "ecb_reference_date", "cross_divergence_bps", "sources",
    "discarded", "threshold_tier", "oracle_set_id", "signature",
}
# Same writer shape plus the optional SATBRL leg; a round
# without BRL inputs carries exactly ROUND_V2_FIELDS.
ROUND_V2_FIELDS_BRL = ROUND_V2_FIELDS | {"brl_leg"}
# B10 signed spot (DECISIONS.md 21/22/25): the median spot prices
# the builder already computed and then discarded, keeping only
# source names. Both legs or neither, integer cents, covered by
# the same tier signature as every other field. The spotless shape
# stays valid for legacy/settlement consumers; the economics motor
# (prototype/economics_wiring.py) refuses a spotless round, so the
# M8 divergence input is never caller-asserted. Spot is a median
# of caller-fed venue quotes at build time: signing authenticates
# what the oracle set attested, not that venues told the truth.
SPOT_FIELDS = {"btc_usd_spot_cents", "btc_eur_spot_cents"}
ROUND_V2_FIELDS_SPOT = ROUND_V2_FIELDS | SPOT_FIELDS
ROUND_V2_FIELD_SETS = (
    ROUND_V2_FIELDS, ROUND_V2_FIELDS_BRL, ROUND_V2_FIELDS_SPOT,
    ROUND_V2_FIELDS_BRL | SPOT_FIELDS)

_ORACLE_SET_ID_RE = re.compile(r"^[0-9a-f]{64}$")


def _show_int(value):
    """Bounded rendering of a strict int (stress_twap's shape):
    a huge epoch must halt, not trip the int-to-string digit
    limit while its halt message is being built."""
    if value.bit_length() > 256:
        return f"<int with {value.bit_length()} bits>"
    return str(value)


@dataclass(frozen=True)
class Verdict:
    """Policy verdict for one v2 round.

    ``tier`` is the tier whose pinned key must have verified (the
    CET grid the caller books against); it is None when the round
    is too malformed to name one. ``ok`` is exactly "no failures".
    """

    failures: tuple = ()
    tier: str | None = None
    window_seconds: int | None = None

    @property
    def ok(self):
        return not self.failures


def build_round_v2(*, selection, twap_end, btc_usd_spot_prices,
                   btc_eur_spot_prices, eur_usd_prices, ecb_date,
                   threshold_tier, oracle_set_id, now=None,
                   ptax_buy_usd_brl_micro=None,
                   ptax_sell_usd_brl_micro=None, ptax_date=None,
                   btc_brl_spot_prices=None,
                   include_signed_spot=False):
    """Build one unsigned v2 round from a stress-TWAP selection.

    ``selection`` is a stress_twap.StressTwapSelection (3600s /
    900s, settlement-family purposes) or an amm_rate selection
    carrying the 300s window (stress_twap.select_amm_rate): its
    attested price and window are taken as signed facts, so the
    builder cannot pair a window label with another window's
    price. When the selection carries its own bounds (the
    amm_rate selection does, validated in stress_twap), the
    caller-supplied ``twap_end`` must be that selection's end,
    so its price cannot be signed as if it covered a different
    window either; ``twap_end`` is a strict epoch int, never
    coerced, and a window that has not closed by ``now`` halts
    (validate_round_v2 refuses a future twap_end and a
    signed_at before it, and this builder signs at ``now``).
    Honest limit: StressTwapSelection carries no bounds, so for
    the 3600s/900s selections only the type and the closed
    window are judged here -- which hour the hourly price came
    from stays the caller's responsibility, and freshness stays
    the validator's booking-time rule, not mirrored here.
    Which window a purpose requires is the validator's
    rule, judged at booking; the builder only refuses a window
    no purpose uses. Returns (round, halt_reasons) like
    oracle.build_round:
    a non-empty halt list means do not sign. The tier is the
    caller's policy choice (breaker state decides it); the builder
    only refuses a tier that does not exist.
    """
    now = int(time.time()) if now is None else int(now)
    halts = []
    if threshold_tier not in TIER_THRESHOLDS:
        halts.append(f"threshold_tier {threshold_tier!r} is not one of "
                     f"{sorted(TIER_THRESHOLDS)}")
    if not isinstance(oracle_set_id, str) \
            or not _ORACLE_SET_ID_RE.match(oracle_set_id):
        halts.append("oracle_set_id is not canonical lowercase 64-hex")
    window = getattr(selection, "window_seconds", None)
    if window not in (NORMAL_WINDOW_SECONDS, STRESS_WINDOW_SECONDS,
                      AMM_RATE_WINDOW_SECONDS):
        halts.append(f"selection window {window!r} is not "
                     f"{NORMAL_WINDOW_SECONDS}, {STRESS_WINDOW_SECONDS} "
                     f"or {AMM_RATE_WINDOW_SECONDS}")
    # The signed bounds are confronted with the selection's own,
    # never taken on the caller's word alone: int(twap_end) used
    # to coerce bool/float/str and to sign an amm_rate price
    # under any window the caller named.
    if type(twap_end) is not int:
        halts.append("twap_end must be a strict int (epoch seconds), "
                     f"got {type(twap_end).__name__}")
    else:
        if twap_end > now:
            halts.append(f"twap_end {_show_int(twap_end)} is in the "
                         "future (the window has not closed)")
        sel_start = getattr(selection, "twap_start", None)
        sel_end = getattr(selection, "twap_end", None)
        if sel_start is not None or sel_end is not None:
            if type(sel_start) is not int or type(sel_end) is not int:
                halts.append("selection twap bounds are not strict "
                             "ints")
            elif isinstance(window, int) \
                    and sel_end - sel_start != window:
                halts.append(
                    f"selection twap bounds span "
                    f"{_show_int(sel_end - sel_start)}s, not its "
                    f"{window}s window")
            elif twap_end != sel_end:
                halts.append(
                    f"twap_end {_show_int(twap_end)} is not the "
                    f"selection's own twap_end {_show_int(sel_end)}; "
                    "its price was computed over that window, not "
                    "this one")
    if len(btc_usd_spot_prices) < MIN_BTC_SOURCES:
        halts.append(f"btc_usd spot: {len(btc_usd_spot_prices)} sources, "
                     f"need {MIN_BTC_SOURCES}")
    if "ecb" not in eur_usd_prices:
        halts.append("eur_usd: ECB reference leg missing")
    else:
        ecb_failure = ecb_reference_failure(ecb_date, now)
        if ecb_failure:
            halts.append(f"eur_usd: {ecb_failure}")
    if len(eur_usd_prices) < MIN_EUR_SOURCES:
        halts.append(f"eur_usd: {len(eur_usd_prices)} sources, "
                     f"need {MIN_EUR_SOURCES}")
    if len(btc_eur_spot_prices) < MIN_BTC_EUR_SOURCES:
        halts.append(f"btc_eur spot: {len(btc_eur_spot_prices)} sources, "
                     f"need {MIN_BTC_EUR_SOURCES}")
    if halts:
        return None, halts

    btc_spot, btc_kept, btc_disc, btc_fb = median_discard(
        btc_usd_spot_prices, BTC_DISCARD_TOL)
    eur_usd, eur_kept, eur_disc, eur_fb = median_discard(
        eur_usd_prices, EUR_DISCARD_TOL)
    btc_eur_spot, be_kept, be_disc, be_fb = median_discard(
        btc_eur_spot_prices, BTC_DISCARD_TOL)
    if btc_fb or eur_fb or be_fb:
        halts.append("median discard emptied a source set (fallback)")

    divergence = cross_divergence_bps(eur_usd, btc_spot, btc_eur_spot)
    if divergence > CROSS_TOL_BPS:
        halts.append(f"cross divergence {divergence:.2f} bps exceeds "
                     f"{CROSS_TOL_BPS} bps halt threshold")

    btc_usd_cents = selection.attested_price_cents
    eur_usd_micro = int(round(eur_usd * 1_000_000))
    rnd = {
        "version": ATTESTATION_VERSION_V2,
        "kind": "sfd_oracle_round",
        "signed_at": now,
        "btc_usd_twap_cents": btc_usd_cents,
        "twap_window_seconds": window,
        "twap_start": twap_end - window,
        "twap_end": twap_end,
        "eur_usd_micro": eur_usd_micro,
        "btc_eur_derived_cents": derived_btc_eur_cents(
            btc_usd_cents, eur_usd_micro),
        "ecb_reference_date": ecb_date,
        "cross_divergence_bps": round(divergence, 2),
        "sources": {
            "btc_usd_spot": btc_kept,
            "btc_eur_spot": be_kept,
            "eur_usd": eur_kept,
        },
        "discarded": {
            "btc_usd_spot": btc_disc,
            "btc_eur_spot": be_disc,
            "eur_usd": eur_disc,
        },
        "threshold_tier": threshold_tier,
        "oracle_set_id": oracle_set_id,
    }
    if include_signed_spot:
        # Median-discard results are floats in whole currency
        # units; cents are rounded half-even by round(), stated
        # here so no consumer re-derives a different cent.
        rnd["btc_usd_spot_cents"] = int(round(btc_spot * 100))
        rnd["btc_eur_spot_cents"] = int(round(btc_eur_spot * 100))
        if rnd["btc_usd_spot_cents"] <= 0 \
                or rnd["btc_eur_spot_cents"] <= 0:
            halts.append("signed spot median is not positive")
    if ptax_buy_usd_brl_micro is not None \
            or ptax_sell_usd_brl_micro is not None \
            or ptax_date is not None \
            or btc_brl_spot_prices is not None:
        leg, brl_halts = _brl_leg_module().build_brl_leg(
            btc_usd_cents=btc_usd_cents,
            ptax_buy_usd_brl_micro=ptax_buy_usd_brl_micro,
            ptax_sell_usd_brl_micro=ptax_sell_usd_brl_micro,
            ptax_date=ptax_date,
            btc_brl_spot_prices=btc_brl_spot_prices,
            now=now)
        halts.extend(f"brl: {halt}" for halt in brl_halts)
        if leg is None:
            return None, halts
        rnd["brl_leg"] = leg
    return rnd, halts


def validate_round_v2(rnd, tier_pubkeys, *, purpose, stress_fired,
                      breaker_active, now=None):
    """Judge one signed v2 round against pinned tier keys + context.

    ``tier_pubkeys`` maps each tier name to its pinned 32-byte
    group public key (from the vault terms via oracle_set_id; this
    module does not check that the id matches a particular vault).
    ``stress_fired`` / ``breaker_active`` are the keeper's own
    readings (stress_twap), never read from the round. Returns a
    Verdict; acceptance means "policy-conformant, book against
    verdict.tier's CET grid", not "settled".
    """
    failures = []
    now = int(time.time()) if now is None else int(now)
    if purpose not in PURPOSES:
        return Verdict((f"purpose {purpose!r} is not one of "
                        f"{list(PURPOSES)}",))
    if not isinstance(stress_fired, bool) \
            or not isinstance(breaker_active, bool):
        return Verdict(("stress_fired/breaker_active must be booleans "
                        "from the keeper's own reading",))
    if not isinstance(rnd, dict):
        return Verdict((f"round is not an object ({type(rnd).__name__})",))
    if set(rnd) not in ROUND_V2_FIELD_SETS:
        failures.append(
            f"round fields {sorted(rnd)} are not the v2 writer's "
            f"{sorted(ROUND_V2_FIELDS)} (or that set plus 'brl_leg' "
            "and/or the signed spot pair)")
    if "brl_leg" in rnd:
        failures.extend(_brl_leg_failures(rnd))
    if rnd.get("version") != ATTESTATION_VERSION_V2 \
            or isinstance(rnd.get("version"), bool):
        failures.append(f"version {rnd.get('version')!r} is not 2")
    if rnd.get("kind") != "sfd_oracle_round":
        failures.append(f"kind {rnd.get('kind')!r} is not sfd_oracle_round")
    tier = rnd.get("threshold_tier")
    if tier not in TIER_THRESHOLDS:
        failures.append(f"threshold_tier {tier!r} is not one of "
                        f"{sorted(TIER_THRESHOLDS)}")
        tier = None
    oracle_set_id = rnd.get("oracle_set_id")
    if not isinstance(oracle_set_id, str) \
            or not _ORACLE_SET_ID_RE.match(oracle_set_id):
        failures.append("oracle_set_id is not canonical lowercase 64-hex")

    # Signature: proven tier = the pinned key that verifies. The
    # label must match it; verifying under the other tier's key
    # while claiming this one is a mismatch, not a silent upgrade.
    sig_hex = rnd.get("signature")
    try:
        sig = bytes.fromhex(sig_hex) if isinstance(sig_hex, str) else b""
    except ValueError:
        sig = b""
    if len(sig) != 64 or sig.hex() != sig_hex:
        failures.append("signature is not canonical lowercase 64-byte hex")
        sig = b""
    try:
        msg_hash = hashlib.sha256(canonical_message(rnd)).digest()
    except (TypeError, ValueError):
        failures.append("round does not canonicalize as strict JSON")
        msg_hash = None
    verified_tiers = []
    if msg_hash is not None and sig:
        for name in TIER_THRESHOLDS:
            pubkey = tier_pubkeys.get(name) \
                if isinstance(tier_pubkeys, dict) else None
            if isinstance(pubkey, (bytes, bytearray)) \
                    and len(pubkey) == 32 \
                    and schnorr_verify(bytes(pubkey), msg_hash, sig):
                verified_tiers.append(name)
    if tier is not None and verified_tiers != [tier]:
        failures.append(
            f"signature verifies under tier(s) {verified_tiers}, not "
            f"exactly the claimed {tier!r} pinned key")

    # Window rule, judged against the keeper's stress reading.
    start, end = rnd.get("twap_start"), rnd.get("twap_end")
    window = rnd.get("twap_window_seconds")
    if not all(isinstance(v, int) and not isinstance(v, bool)
               for v in (start, end, window)):
        failures.append("twap window fields are not integers")
        window = None
    else:
        if end - start != window:
            failures.append(f"twap window spans {end - start}s, not {window}s")
        if purpose == "amm_rate":
            if window != AMM_RATE_WINDOW_SECONDS:
                failures.append(
                    f"twap window is {window}s but amm_rate requires "
                    f"the 5-minute ({AMM_RATE_WINDOW_SECONDS}s) TWAP "
                    "(whitepaper section 5), calm or stress-fired")
        else:
            expected = STRESS_WINDOW_SECONDS if stress_fired \
                else NORMAL_WINDOW_SECONDS
            if window != expected:
                failures.append(
                    f"twap window is {window}s but the keeper's stress "
                    f"reading requires {expected}s "
                    "(DECISIONS.md section 3)")
        if end > now:
            failures.append("twap_end is in the future")
        if now - end > FRESHNESS_SECONDS:
            failures.append(f"twap_end is {now - end}s old, over the "
                            f"{FRESHNESS_SECONDS}s freshness bound")

    # Breaker policy (whitepaper section 5): minting pauses at any
    # tier; every other purpose (settlement, roll-check, AMM rate)
    # requires the stress (6-of-7) tier.
    # The stress tier outside a breaker is accepted -- a stronger
    # threshold is never weaker -- and books against its own grid.
    if breaker_active and purpose == "mint":
        failures.append("circuit breaker active: minting is paused "
                        "(whitepaper section 5), at any tier")
    if breaker_active and purpose != "mint" and tier != "stress":
        failures.append(f"circuit breaker active: {purpose} "
                        "requires the stress (6-of-7) tier")

    signed_at = rnd.get("signed_at")
    if not isinstance(signed_at, int) or isinstance(signed_at, bool):
        failures.append("signed_at is not an integer")
    else:
        if isinstance(end, int) and not isinstance(end, bool) \
                and signed_at < end:
            failures.append("signed_at is before twap_end "
                            "(signed before the window closed)")
        if signed_at > now:
            failures.append("signed_at is in the future")
        ecb_failure = ecb_reference_failure(
            rnd.get("ecb_reference_date"), signed_at)
        if ecb_failure:
            failures.append(ecb_failure)

    sources, discarded = rnd.get("sources"), rnd.get("discarded")
    for label, book in (("sources", sources), ("discarded", discarded)):
        if not isinstance(book, dict) or set(book) != set(LEG_SOURCES):
            failures.append(
                f"{label} legs are not exactly {sorted(LEG_SOURCES)}")

    def venue_list(book, leg):
        names = book.get(leg) if isinstance(book, dict) else None
        if not isinstance(names, list) or \
                not all(isinstance(n, str) for n in names):
            return None
        return names

    minimums = {"btc_usd_spot": MIN_BTC_SOURCES,
                "eur_usd": MIN_EUR_SOURCES,
                "btc_eur_spot": MIN_BTC_EUR_SOURCES}
    for leg, known in LEG_SOURCES.items():
        kept = venue_list(sources, leg)
        dropped = venue_list(discarded, leg)
        if kept is None or dropped is None:
            failures.append(f"{leg} sources/discarded are not lists of names")
            continue
        for label, names in (("sources", kept), ("discarded", dropped)):
            if len(names) != len(set(names)):
                failures.append(f"{leg} {label} lists a venue twice")
            unknown = set(names) - set(known)
            if unknown:
                failures.append(f"{leg} {label} include unknown venues "
                                f"{sorted(unknown)}")
        overlap = set(kept) & set(dropped)
        if overlap:
            failures.append(f"{leg} venues both kept and discarded: "
                            f"{sorted(overlap)}")
        if len(set(kept) & set(known)) < minimums[leg]:
            failures.append(f"{leg} sources below minimum "
                            f"({len(set(kept) & set(known))} distinct "
                            "known venues)")
    eur_kept = venue_list(sources, "eur_usd") or []
    eur_dropped = venue_list(discarded, "eur_usd") or []
    if "ecb" not in eur_kept and "ecb" not in eur_dropped:
        failures.append("ECB leg absent from eur_usd sources")

    divergence = rnd.get("cross_divergence_bps")
    if isinstance(divergence, bool) or \
            not isinstance(divergence, (int, float)) or \
            not 0 <= divergence <= CROSS_TOL_BPS:
        failures.append(f"cross divergence {divergence!r} bps outside "
                        f"[0, {CROSS_TOL_BPS}] halt threshold")
    btc_cents, eur_micro = rnd.get("btc_usd_twap_cents"), rnd.get("eur_usd_micro")
    if not (isinstance(btc_cents, int)
            and not isinstance(btc_cents, bool) and btc_cents > 0):
        failures.append("btc_usd_twap_cents is not a positive integer")
    elif not (isinstance(eur_micro, int) and 500_000 <= eur_micro <= 2_000_000):
        failures.append("eur_usd_micro outside sanity range [0.5, 2.0]")
    elif rnd.get("btc_eur_derived_cents") != derived_btc_eur_cents(
            btc_cents, eur_micro):
        failures.append("btc_eur_derived_cents does not recompute from the legs")

    for field in sorted(SPOT_FIELDS & set(rnd)):
        value = rnd.get(field)
        if not (isinstance(value, int)
                and not isinstance(value, bool) and value > 0):
            failures.append(f"{field} is not a positive integer")

    return Verdict(tuple(failures), tier=tier,
                   window_seconds=window if isinstance(window, int) else None)
