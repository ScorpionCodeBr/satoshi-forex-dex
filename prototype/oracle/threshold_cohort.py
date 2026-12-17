# Threshold cohort attestation (slice A15 wiring, audit C6/M4;
# DECISIONS.md section 33). The two oracle tiers of
# threshold_dlc.py -- normal 5-of-7, stress 6-of-7, threshold-
# shared tier key AND fresh event nonce, FROST-signed
# announcement, per-share verification, one burn per signer --
# attesting the vault-agnostic cohort bucket of
# cohort_attestation.py instead of a per-vault CET message.
#
# What changes and what does not. The share math really was
# message-agnostic, and this module is the proof rather than the
# estimate: z_i = lambda_i*(k_i + e*x_i) with e the BIP340
# challenge over the 32-byte cohort bucket message, which names
# only event, currency, maturity and bucket. No announcement,
# share, or aggregate here can carry a vault id: the verifier
# requires the exact writer field set, so a riding vault_id
# refuses, and the per-vault attestation path inherited from
# TierParticipant refuses these announcements on shape alone.
# One nonce DKG per tier per cohort serves every vault in the
# cohort; below threshold nothing aggregates, and a second share
# from one signer under one cohort nonce refuses exactly as in
# threshold_dlc.py (two shares leak the key share).
#
# Schedule, decided in section 33, not left open: one cohort per
# currency per UTC day, maturity at 00:00 UTC, announced at
# least 8 days ahead, rolling agenda of 14 cohorts per currency.
# Daily, not weekly, because the vault cycle is weekly (section
# 32): a daily maturity grid lets a vault funded on any day pick
# a maturity 7 days out and keep the decided cycle, where a
# weekly cohort would stretch or shrink every vault not funded
# on cohort day to 1-14 days and reprice the economics by
# calendar accident. Cost of daily: 2 nonce DKGs per currency
# per day (6 a day for three currencies), independent of vault
# count, against 2 per vault in the per-vault design. The event
# id is derived from (currency, maturity) and the verifier
# re-derives it, so two announcements cannot claim one cohort
# under different names; parties still pin the signed pair they
# funded against (cohort_set_id), because a threshold could sign
# a second pair for one cohort and only the pinned one funds.
#
# Honest limits. THIS module is the in-process prototype: one
# process holds all seven operators' shares, as TierEvent does.
# The per-operator path -- dealerless key and cohort-nonce DKGs,
# FROST announcement signing and the attestation-share exchange
# over the authenticated transport envelopes, no object holding
# another operator's share -- is cohort_operator.py, with its
# own stated limits (in-memory, boardless, emulated carrier).
# Per-operator transport of the signed announcements and reveals
# is cohort_transport.py (the section 31 flood), and the driver
# choosing a cohort at mint is cohort_driver.py; the Rust
# transaction layer and a regtest spend are their own A15
# sub-items, judged where they live, not claims here. Privacy, precisely: the oracle
# tiers learn no vault id, entry price, notional, or party from
# announcement or attestation, and cannot censor one vault
# without censoring its whole cohort visibly. Funding
# transactions, amounts, and timing stay public on chain; a
# cohort with one vault in it hides that vault from the oracle's
# protocol view but not from an observer correlating the chain,
# and the attested bucket itself is a public price fact. This
# proves who cannot be singled out by the oracle, not anonymity.
#
# Test only. No mainnet keys, no real funds, no live oracle.

import hashlib
import json
import time

from . import cohort_attestation as cohort
from . import frost
from . import threshold_dlc as td
from .bip340 import _N, schnorr_verify

ThresholdCohortError = td.ThresholdDlcError

ANNOUNCEMENT_VERSION = 1
ANNOUNCEMENT_FIELDS = {
    "version", "kind", "tier", "threshold", "participants",
    "event_id", "currency", "maturity", "announced_at",
    "oracle_pubkey", "nonce_pubkey", "grid",
}
SIGNING_DOMAIN = b"sfd-threshold-cohort-announcement/v0\n"
DAY = 86_400
MIN_LEAD_DAYS = 8
AGENDA_DAYS = 14
VAULT_CYCLE_DAYS = 7   # DECISIONS.md section 32 weekly cycle
REVEAL_FIELDS = {"version", "kind", "tier", "event_id", "currency",
                 "maturity", "cohort_set_id", "bucket", "secret"}


def cohort_event_id(currency, maturity):
    return f"sfd-cohort-{currency}-{maturity}"


def agenda(currency, now):
    """The rolling ANNOUNCEMENT agenda: the next AGENDA_DAYS
    daily maturities (00:00 UTC) at least MIN_LEAD_DAYS ahead,
    i.e. the cohorts the tiers still have to announce. Pure
    calendar, known before any vault exists.

    Corrected 2026-12-17 (driver wiring): this docstring used to
    claim a 7-day vault funded today finds its maturity on this
    agenda. It does not -- every maturity here is 8-9+ days out,
    by construction. The cohort a vault funds against was
    announced at least a day ago; cohort_maturity_for_mint below
    is that (unique) maturity, and conflating the two agendas
    would have stretched every cohort vault past its weekly
    cycle."""
    if currency not in cohort.CURRENCIES:
        raise ThresholdCohortError(f"unknown currency {currency!r}")
    first = (now // DAY + MIN_LEAD_DAYS + 1) * DAY
    return [{"event_id": cohort_event_id(currency, m),
             "currency": currency, "maturity": m}
            for m in range(first, first + AGENDA_DAYS * DAY, DAY)]


def cohort_maturity_for_mint(now):
    """The one cohort maturity a vault minted at `now` funds
    against: the first 00:00 UTC at least VAULT_CYCLE_DAYS out.

    Unique, and always in [now + 7d, now + 8d): standardized
    maturity means the weekly cycle is 7 days plus the time of
    day the vault was funded, never less than the decided cycle
    and never a calendar accident beyond one day. Because the
    announcement lead is 8 days, this cohort was necessarily
    announced before `now` -- a driver offered an announcement
    made after the mint, or for any other maturity, is being
    offered a per-vault event in cohort clothing and refuses."""
    if not isinstance(now, int) or isinstance(now, bool) or now <= 0:
        raise ThresholdCohortError("now is not a positive integer")
    earliest = now + VAULT_CYCLE_DAYS * DAY
    return -(-earliest // DAY) * DAY


def _check_schedule(currency, maturity, announced_at, failures):
    if currency not in cohort.CURRENCIES:
        failures.append(f"currency {currency!r} unknown")
    if not isinstance(maturity, int) or isinstance(maturity, bool) \
            or maturity <= 0 or maturity % DAY:
        failures.append("maturity is not a 00:00 UTC daily cohort")
    if not isinstance(announced_at, int) \
            or isinstance(announced_at, bool) or announced_at <= 0:
        failures.append("announced_at is not a positive integer")
    elif isinstance(maturity, int) and not isinstance(maturity, bool) \
            and maturity - announced_at < MIN_LEAD_DAYS * DAY:
        failures.append(
            f"announced less than {MIN_LEAD_DAYS} days before "
            "maturity; a short-lead cohort cannot serve a weekly "
            "vault and invites per-vault events back")


class CohortParticipant(td.TierParticipant):
    """One operator's shares for one tier cohort. The inherited
    per-vault attestation_share refuses cohort announcements on
    shape; this is the only share these shares can reveal."""

    def cohort_share(self, announcement, *, bucket, signer_ids):
        failures = verify_announcement(announcement)
        if failures:
            raise ThresholdCohortError(
                f"unusable announcement: {failures}")
        if announcement["tier"] != self.tier:
            raise ThresholdCohortError("participant tier mismatch")
        if td._even_compressed(self._key_share.group_pubkey) \
                != announcement["oracle_pubkey"] \
                or td._even_compressed(self._nonce_share.group_pubkey) \
                != announcement["nonce_pubkey"]:
            raise ThresholdCohortError(
                "shares do not match the pinned tier key / cohort nonce")
        signer_ids = sorted(set(signer_ids))
        if self.identifier not in signer_ids:
            raise ThresholdCohortError("signer set does not include self")
        if len(signer_ids) < announcement["threshold"]:
            raise ThresholdCohortError(
                f"{len(signer_ids)} signers below the "
                f"{announcement['tier']} threshold; refusing before "
                "the burn so a later full set can still attest")
        if any(not 1 <= i <= announcement["participants"]
               for i in signer_ids):
            raise ThresholdCohortError("signer id outside participant set")
        message = _message(announcement, bucket)
        if self._burned:
            raise ThresholdCohortError(
                "cohort nonce share already burned; a second share "
                "under one cohort nonce leaks the key share")
        self._burned = True
        e = td._outcome_challenge(announcement, message)
        lam = frost._lagrange_at_zero(signer_ids, self.identifier)
        z = lam * (self._nonce_share._secret_share
                   + e * self._key_share._secret_share) % _N
        self._nonce_share._secret_share = 0
        if z == 0:
            raise ThresholdCohortError("attestation share is zero")
        return z


class CohortTierEvent:
    """One tier's key DKG + fresh cohort-nonce DKG + announcement.
    Same shape as td.TierEvent so td's FROST signing core serves
    it unchanged; no vault anywhere in the constructor."""

    def __init__(self, tier, *, currency, maturity, now=None,
                 key_shares=None):
        if tier not in td.TIER_THRESHOLDS:
            raise ThresholdCohortError(f"unknown tier {tier!r}")
        announced_at = int(time.time()) if now is None else now
        failures = []
        _check_schedule(currency, maturity, announced_at, failures)
        if failures:
            raise ThresholdCohortError(f"off-schedule cohort: {failures}")
        threshold = td.TIER_THRESHOLDS[tier]
        if key_shares is None:
            key_shares = frost.dkg(threshold, td.PARTICIPANTS)
        nonce_shares = frost.dkg(threshold, td.PARTICIPANTS)
        if key_shares[1].group_pubkey == nonce_shares[1].group_pubkey:
            raise ThresholdCohortError("cohort nonce equals tier key")
        self.tier = tier
        self.threshold = threshold
        self.participants = {
            i: CohortParticipant(tier, key_shares[i], nonce_shares[i])
            for i in key_shares}
        self._key_shares = key_shares
        self._nonce_shares = nonce_shares
        self.announcement = {
            "version": ANNOUNCEMENT_VERSION,
            "kind": "sfd_threshold_cohort_announcement",
            "tier": tier, "threshold": threshold,
            "participants": td.PARTICIPANTS,
            "event_id": cohort_event_id(currency, maturity),
            "currency": currency, "maturity": maturity,
            "announced_at": announced_at,
            "oracle_pubkey": td._even_compressed(
                key_shares[1].group_pubkey),
            "nonce_pubkey": td._even_compressed(
                nonce_shares[1].group_pubkey),
            "grid": dict(cohort.GRID_DESCRIPTOR),
        }

    def verification_shares(self):
        return {i: (self._key_shares[i].verification_share,
                    self._nonce_shares[i].verification_share)
                for i in self.participants}


def make_cohort_set(*, currency, maturity, now=None, key_shares=None):
    """Both tiers for one cohort. `key_shares` optionally carries
    the long-term tier keys ({tier: shares}) across cohorts; the
    cohort nonces are always fresh."""
    events = {tier: CohortTierEvent(
        tier, currency=currency, maturity=maturity, now=now,
        key_shares=(key_shares or {}).get(tier))
        for tier in ("normal", "stress")}
    failures = verify_cohort_set(
        {t: e.announcement for t, e in events.items()})
    if failures:
        raise ThresholdCohortError(f"cohort set unusable: {failures}")
    return events


def cohort_set_id(announcements):
    """SHA-256 of the canonical {tier: announcement} JSON -- what
    a vault pins at funding instead of a per-vault oracle set."""
    canonical = json.dumps(announcements, sort_keys=True,
                           separators=(",", ":"),
                           allow_nan=False).encode()
    return hashlib.sha256(canonical).hexdigest()


def verify_announcement(ann):
    """Failure strings; empty = usable. Exact writer fields (a
    vault_id refuses), schedule re-derived, tier table pinned."""
    if not isinstance(ann, dict):
        return [f"announcement is not an object ({type(ann).__name__})"]
    failures = []
    if set(ann) != ANNOUNCEMENT_FIELDS:
        failures.append(f"announcement fields {sorted(ann)} are not "
                        f"the writer's {sorted(ANNOUNCEMENT_FIELDS)}")
    if ann.get("version") != ANNOUNCEMENT_VERSION \
            or isinstance(ann.get("version"), bool):
        failures.append(f"version {ann.get('version')!r} is not 1")
    if ann.get("kind") != "sfd_threshold_cohort_announcement":
        failures.append(f"kind {ann.get('kind')!r} is not "
                        "sfd_threshold_cohort_announcement")
    tier = ann.get("tier")
    if tier not in td.TIER_THRESHOLDS:
        failures.append(f"tier {tier!r} is not normal/stress")
    elif ann.get("threshold") != td.TIER_THRESHOLDS[tier]:
        failures.append(f"threshold {ann.get('threshold')!r} is not "
                        f"the {tier} tier's")
    if ann.get("participants") != td.PARTICIPANTS:
        failures.append("participants is not 7")
    _check_schedule(ann.get("currency"), ann.get("maturity"),
                    ann.get("announced_at"), failures)
    if ann.get("currency") in cohort.CURRENCIES \
            and isinstance(ann.get("maturity"), int) \
            and ann.get("event_id") != cohort_event_id(
                ann["currency"], ann["maturity"]):
        failures.append("event_id is not derived from currency and "
                        "maturity; one cohort, one name")
    oracle = td._parse_even_pubkey(ann.get("oracle_pubkey", ""))
    nonce = td._parse_even_pubkey(ann.get("nonce_pubkey", ""))
    if oracle is None:
        failures.append("oracle_pubkey is not an even-y compressed point")
    if nonce is None:
        failures.append("nonce_pubkey is not an even-y compressed point")
    if oracle is not None and oracle == nonce:
        failures.append("cohort nonce equals tier key")
    if ann.get("grid") != cohort.GRID_DESCRIPTOR:
        failures.append("grid descriptor is not the 50 bp cohort grid")
    return failures


def verify_cohort_set(announcements):
    if not isinstance(announcements, dict) \
            or set(announcements) != {"normal", "stress"}:
        return ["cohort set must carry exactly normal and stress"]
    failures = []
    for tier, ann in announcements.items():
        failures += [f"{tier}: {f}" for f in verify_announcement(ann)]
        if isinstance(ann, dict) and ann.get("tier") != tier:
            failures.append(f"{tier}: announcement labels itself "
                            f"{ann.get('tier')!r}")
    n, s = announcements["normal"], announcements["stress"]
    if all(isinstance(a, dict) for a in (n, s)):
        for field in ("event_id", "currency", "maturity"):
            if n.get(field) != s.get(field):
                failures.append(f"tiers disagree on {field}")
        keys = [a[f] for a in (n, s)
                for f in ("oracle_pubkey", "nonce_pubkey") if f in a]
        if len(keys) == 4 and len(set(keys)) != 4:
            failures.append("tier keys/cohort nonces are not four "
                            "distinct points")
    return failures


def announcement_signing_bytes(announcement):
    """Domain-separated canonical JSON of one cohort
    announcement -- the exact bytes a tier FROST-signs, in
    process (sign_announcement) or per operator over transport
    envelopes (cohort_operator.py). One definition, so the two
    paths cannot sign different bytes for one announcement."""
    failures = verify_announcement(announcement)
    if failures:
        raise ThresholdCohortError(f"unusable announcement: {failures}")
    return SIGNING_DOMAIN + json.dumps(
        announcement, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode()


def sign_announcement(event, signer_ids):
    """FROST-sign one cohort announcement with fresh signing
    nonces (td's core: per-share verification, pinned-point R
    refusal); the cohort nonce stays unburned for the one
    attestation, and signing closes once anyone attested."""
    ann = event.announcement
    failures = verify_announcement(ann)
    if failures:
        raise ThresholdCohortError(f"unusable announcement: {failures}")
    if td._even_compressed(event._key_shares[1].group_pubkey) \
            != ann["oracle_pubkey"]:
        raise ThresholdCohortError(
            "announcement oracle_pubkey is not this event's tier key")
    if any(p.burned for p in event.participants.values()):
        raise ThresholdCohortError(
            "a participant already attested; announcement signing "
            "is closed for this cohort")
    message = announcement_signing_bytes(ann)
    signature = td._frost_sign_tier(event, signer_ids, message,
                                    "cohort announcement")
    signed = {"announcement": ann,
              "announcement_signature": signature.hex()}
    failures = verify_signed_announcement(signed)
    if failures:
        raise ThresholdCohortError(
            f"signed announcement does not verify: {failures}")
    return signed


def verify_signed_announcement(signed):
    if not isinstance(signed, dict) \
            or set(signed) != {"announcement", "announcement_signature"}:
        return ["signed announcement fields are not the writer's"]
    ann = signed["announcement"]
    failures = verify_announcement(ann)
    sig_hex = signed.get("announcement_signature")
    try:
        sig = bytes.fromhex(sig_hex) if isinstance(sig_hex, str) else b""
    except ValueError:
        sig = b""
    if len(sig) != 64 or sig.hex() != sig_hex:
        return failures + ["announcement_signature is not canonical "
                           "lowercase 64-byte hex"]
    if failures:
        return failures
    pinned = {bytes.fromhex(ann[f])[1:]
              for f in ("oracle_pubkey", "nonce_pubkey")}
    if sig[:32] in pinned:
        failures.append("announcement signature R equals a pinned "
                        "point; releasing it would leak the tier key")
    message = announcement_signing_bytes(ann)
    if not schnorr_verify(bytes.fromhex(ann["oracle_pubkey"])[1:],
                          hashlib.sha256(message).digest(), sig):
        failures.append("announcement signature does not verify "
                        "under the tier key")
    return failures


def _message(announcement, bucket):
    return cohort.bucket_message(announcement["event_id"],
                                 announcement["currency"],
                                 announcement["maturity"], bucket)


def bucket_adaptor_point(announcement, bucket):
    """T_k = R + e_k*P for this tier -- every vault in the cohort
    encrypts its bucket-k CET under this same point."""
    failures = verify_announcement(announcement)
    if failures:
        raise ThresholdCohortError(f"unusable announcement: {failures}")
    e = td._outcome_challenge(announcement, _message(announcement,
                                                       bucket))
    point = frost._point_add(
        td._parse_even_pubkey(announcement["nonce_pubkey"]),
        frost._point_mul(
            e, td._parse_even_pubkey(announcement["oracle_pubkey"])))
    if point is None:
        raise ThresholdCohortError("outcome point is infinity")
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    return (prefix + point[0].to_bytes(32, "big")).hex()


def verify_attestation_share(announcement, identifier, z, *, bucket,
                             signer_ids, verification_shares):
    if not isinstance(z, int) or not 1 <= z <= _N - 1:
        return False
    e = td._outcome_challenge(announcement,
                              _message(announcement, bucket))
    lam = frost._lagrange_at_zero(sorted(set(signer_ids)), identifier)
    key_point, nonce_point = verification_shares[identifier]
    expect = frost._point_mul(
        lam, frost._point_add(nonce_point,
                              frost._point_mul(e, key_point)))
    return frost._point_mul(z) == expect


def aggregate_attestation(announcement, shares, *, bucket,
                          verification_shares=None):
    """Sum verified shares into the cohort secret, or nothing."""
    failures = verify_announcement(announcement)
    if failures:
        raise ThresholdCohortError(f"unusable announcement: {failures}")
    signer_ids = sorted(shares)
    if len(signer_ids) < announcement["threshold"]:
        raise ThresholdCohortError(
            f"{len(signer_ids)} shares below the "
            f"{announcement['tier']} threshold")
    if verification_shares is not None:
        for i in signer_ids:
            if not verify_attestation_share(
                    announcement, i, shares[i], bucket=bucket,
                    signer_ids=signer_ids,
                    verification_shares=verification_shares):
                raise ThresholdCohortError(
                    f"attestation share from signer {i} does not "
                    "verify; identifiable abort, nothing aggregated")
    s = sum(shares.values()) % _N
    if s == 0:
        raise ThresholdCohortError("aggregate secret is zero")
    secret_hex = s.to_bytes(32, "big").hex()
    if not verify_attestation(announcement, secret_hex, bucket=bucket):
        raise ThresholdCohortError(
            "aggregate does not complete this bucket's adaptor point")
    return secret_hex


def verify_attestation(announcement, secret_hex, *, bucket):
    """Secret*G is this bucket's point AND (R_x || secret) is a
    BIP340 signature over the bucket message under the tier key."""
    try:
        s = int.from_bytes(bytes.fromhex(secret_hex), "big")
    except (ValueError, TypeError):
        return False
    if not 1 <= s <= _N - 1 or secret_hex != s.to_bytes(32, "big").hex():
        return False
    point = frost._point_mul(s)
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    if (prefix + point[0].to_bytes(32, "big")).hex() \
            != bucket_adaptor_point(announcement, bucket):
        return False
    return schnorr_verify(
        bytes.fromhex(announcement["oracle_pubkey"])[1:],
        _message(announcement, bucket),
        bytes.fromhex(announcement["nonce_pubkey"])[1:]
        + bytes.fromhex(secret_hex))


def verify_signed_cohort_set(signed_pair, tier_pubkeys):
    """Failure strings for {tier: signed announcement} judged
    against PINNED tier keys; empty = usable.

    The pinned keys are not optional decoration. An announcement
    is signed by the tier key it carries, so a verifier that
    checks only internal consistency accepts a cohort invented
    wholesale by anyone with two DKGs -- valid schedule, valid
    FROST signatures, attacker's nonces. `tier_pubkeys` is
    {tier: compressed 33-byte hex} from the caller's own roster
    configuration, never from the material under judgement."""
    if not isinstance(tier_pubkeys, dict) \
            or set(tier_pubkeys) != {"normal", "stress"}:
        return ["pinned tier pubkeys must carry exactly normal "
                "and stress"]
    if not isinstance(signed_pair, dict) \
            or set(signed_pair) != {"normal", "stress"}:
        return ["signed cohort set must carry exactly normal "
                "and stress"]
    failures = []
    announcements = {}
    for tier in ("normal", "stress"):
        failures += [f"{tier}: {f}" for f in
                     verify_signed_announcement(signed_pair[tier])]
        signed = signed_pair[tier]
        ann = signed.get("announcement") \
            if isinstance(signed, dict) else None
        if isinstance(ann, dict):
            announcements[tier] = ann
            if ann.get("tier") != tier:
                failures.append(f"{tier}: announcement labels "
                                f"itself {ann.get('tier')!r}")
            if ann.get("oracle_pubkey") != tier_pubkeys[tier]:
                failures.append(
                    f"{tier}: oracle_pubkey is not the pinned "
                    "tier key; a self-signed cohort is not the "
                    "oracle's cohort")
    if len(announcements) == 2:
        failures += [f for f in verify_cohort_set(announcements)
                     if "tiers disagree" in f
                     or "distinct points" in f]
    return failures


def make_reveal(announcements, tier, bucket, secret_hex):
    """The wire reveal for one tier: event, pinned set, bucket,
    secret -- no vault, exact fields. Verified before it is
    handed out, so a producer bug cannot put a bad secret on
    the wire labelled as a reveal."""
    if tier not in ("normal", "stress"):
        raise ThresholdCohortError(f"unknown tier {tier!r}")
    ann = announcements[tier]
    reveal = {"version": ANNOUNCEMENT_VERSION,
              "kind": "sfd_cohort_reveal", "tier": tier,
              "event_id": ann["event_id"],
              "currency": ann["currency"],
              "maturity": ann["maturity"],
              "cohort_set_id": cohort_set_id(announcements),
              "bucket": bucket, "secret": secret_hex}
    failures = verify_cohort_reveal(reveal, announcements)
    if failures:
        raise ThresholdCohortError(
            f"reveal does not verify: {failures}")
    return reveal


def verify_cohort_reveal(reveal, announcements):
    """Failure strings; empty = this secret settles this bucket
    of this pinned cohort set and nothing else. Exact fields (a
    riding vault_id refuses), event re-derived from the pinned
    announcements, set id recomputed, and the secret judged by
    verify_attestation -- adaptor point AND BIP340 signature --
    never by the label the sender put on it."""
    if not isinstance(reveal, dict) or set(reveal) != REVEAL_FIELDS:
        return ["reveal fields are not the writer's (a reveal "
                "naming a vault, or anything else, refuses)"]
    failures = verify_cohort_set(announcements)
    if failures:
        return [f"pinned announcements unusable: {f}"
                for f in failures]
    if reveal.get("version") != ANNOUNCEMENT_VERSION \
            or isinstance(reveal.get("version"), bool):
        failures.append("version is not 1")
    if reveal.get("kind") != "sfd_cohort_reveal":
        failures.append("kind is not sfd_cohort_reveal")
    tier = reveal.get("tier")
    if tier not in ("normal", "stress"):
        return failures + [f"tier {tier!r} is not normal/stress"]
    ann = announcements[tier]
    for field in ("event_id", "currency", "maturity"):
        if reveal.get(field) != ann[field]:
            failures.append(f"reveal {field} is not the pinned "
                            "cohort's; an old or foreign event "
                            "does not settle this one")
    if reveal.get("cohort_set_id") != cohort_set_id(announcements):
        failures.append("cohort_set_id is not the pinned set's; "
                        "a second signed pair for one cohort "
                        "settles nothing here")
    bucket = reveal.get("bucket")
    if not isinstance(bucket, int) or isinstance(bucket, bool) \
            or bucket < 0:
        failures.append("bucket is not a non-negative integer")
    elif not verify_attestation(ann, reveal.get("secret"),
                                bucket=bucket):
        failures.append("secret does not complete this bucket's "
                        "adaptor point under the pinned tier key")
    return failures
