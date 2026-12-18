# Threshold DLC attestation for the Phase 2 oracle tiers (per-tier
# CET grids), pure Python, in-process prototype.
#
# Why this module exists -- a correction to an earlier claim. The
# FROST module (frost.py) produces an ordinary BIP340 aggregate
# signature under a tier group key, which is exactly what the v2
# price round needs. It does NOT complete a pre-signed CET: a DLC
# CET grid is pre-signed under adaptor points
# T_m = R + e_m*P derived from ONE nonce point R announced before
# funding, and the attestation secret s_m = k + e_m*x completes
# exactly one CET. In FROST signing the aggregate nonce
# R = sum(D_i + rho_i*E_i) depends on the message through the
# binding factors rho_i and on which signer subset shows up, so
# it cannot be announced in advance and its s completes no
# pre-signed CET. "CET adaptor points need no threshold-aware
# code" was wrong for the attestation half; this module is that
# half.
#
# Construction: threshold-share BOTH secrets. Each tier runs two
# DKGs at the tier threshold -- one for the oracle key x (the
# long-term tier key pinned in the vault terms) and one, fresh
# per vault settlement event, for the event nonce k. Nobody ever
# holds x or k. The announcement publishes P = x*G and R = k*G
# (both even-y, as the Rust pre-signing requires), so every CET
# adaptor point T_m = R + e_m*P is derivable before funding,
# exactly as in Phase 1 (dlc.py), per tier: normal 5-of-7 and
# stress 6-of-7 get distinct keys, distinct event nonces and
# therefore distinct 303-point grids (301 steps + 2 tails)
# for the same vault.
#
# Attestation: for signer set S (|S| >= threshold) each signer
# reveals one share z_i = lambda_i*(k_i + e_m*x_i), where k_i and
# x_i are that signer's DKG shares and lambda_i the Lagrange
# coefficient of S at zero. Summing interpolates both polynomials
# at zero: sum(z_i) = k + e_m*x = s_m. The aggregate is also an
# ordinary BIP340 signature (R_x || s_m) over the outcome message
# under the tier key. Per-share verification
# z_i*G == lambda_i*(K_i + e_m*X_i) against the DKG verification
# shares gives identifiable abort before aggregation.
#
# One reveal per event nonce, ever -- now per signer. Two
# attestation shares from one signer under one event nonce give
# z_i - z_i' = lambda*(e_m - e_m')*x_i style relations that leak
# the signer's key share, and two full attestations leak the
# group key exactly as in Phase 1. Each participant therefore
# burns its nonce share on first use and refuses a second share
# for any outcome. This one-shot discipline is load-bearing, not
# hygiene: a fixed, pre-announced nonce is safe only because the
# event attests exactly once. Concurrent sessions under one event
# nonce (the ROS/Wagner setting that FROST binding factors exist
# to defeat) must never be opened; there is one event, one
# outcome, one share per signer.
#
# Signed announcement: each tier FROST-signs its own announcement
# (domain-separated canonical JSON, fresh signing nonces -- never
# the event nonce, whose share must stay unburned until the one
# attestation) under its tier key, the same self-certifying shape
# as the DLC specification's announcement_signature over the
# serialized oracle event. The aggregate proves at least
# `threshold` operators endorsed exactly these pinned points and
# terms; it proves no signer list, so none is carried (a claimed
# list would be unverifiable, like the v2 round's rejected
# signer_count). A signature whose R equals a pinned key/nonce
# point is refused on both sides: R == event nonce would make
# s_ann - s_attestation leak the tier key, R == tier key would
# leak it directly.
#
# Honest limits: this module's own TierEvent still holds every
# participant in one process; tier_operator.py wires the same
# construction onto per-operator state over the transport
# envelopes (key ceremony reused across events, per-event nonce
# DKG, announcement signing and attestation as broadcast
# envelopes any operator can aggregate). Both DKGs inherit
# frost.py's Joint-Feldman complaint
# round -- proof of knowledge, share repair or dealer
# disqualification, QUAL >= threshold or abort -- with its limits:
# unprovable missing-share claims without transport, rushing-dealer
# selective-abort key bias, bounded revealed shares), and the
# stress tier remains a booking rule, not an L1 lock
# (attestation_v2.py): the normal grid is spendable by any five
# colluding oracles even during a breaker. Parties still pin both
# tier keys and both event nonces in the vault terms under
# oracle_set_id before funding; the signature makes the
# announcement self-certifying, it does not replace pinning (a
# threshold could sign two announcements for one event, and only
# the pinned one funds).
# Not wired into Phase 1 signing. The Rust crate now carries both
# tier grids (sfd-vault/src/oracle_set.rs: pinned announcement
# pair, oracle_set_id byte-identical to this module's, per-tier
# adaptor grids, two-grid pre-signing with domain-separated
# MuSig2 nonce seeds); a cross-language vector pins the set id
# and both step-100 points on both sides.
#
# Test only. No mainnet keys, no real funds, no real value.

import hashlib
import json
import time

from . import frost, grid_v2
from .bip340 import _N, _P, _lift_x, _tagged_hash, schnorr_verify

# Phase 1 grid (dlc.py / WP2), unchanged per tier.
GRID_STEPS = 301
GRID_STEP_BPS = 50
RANGE_MIN_BPS = 5_000
RANGE_MAX_BPS = 20_000

# Enumerated tail outcomes (shared spec, lifecycle.py): step
# 301 = price strictly below the step-0 price (whole vault to
# the user), step 302 = strictly above the step-300 price
# (exactly the cap split). Without them an out-of-band price
# had no CET on L1, only the refund -- a ~50-point cliff at
# the 2x floor, mirrored above the cap. price_bps sentinels,
# never prices: 0 (unbounded below), 4294967295 (u32 max,
# unbounded above); the outcome message binds them exactly,
# so a wrong sentinel is a different, unannounced outcome.
TAIL_BELOW_FLOOR_STEP = 301
TAIL_ABOVE_CAP_STEP = 302
TAIL_OUTCOMES = 2
OUTCOME_COUNT = GRID_STEPS + TAIL_OUTCOMES
TAIL_BELOW_PRICE_BPS = 0
TAIL_ABOVE_PRICE_BPS = 4_294_967_295

# Leverage classes (DECISIONS.md section 21). Both descriptors
# now carry "tail_outcomes": 2 (steps stays the 301-step grid):
# a pre-tail announcement is a DIFFERENT event -- its parties
# never pre-signed steps 301/302 -- and the exact-dict match in
# announcement_leverage_class fails it closed, by design. It
# must be re-announced, never reinterpreted as carrying tails
# nobody signed. 1.5x keeps 301 steps over
# [P0/3, 2.0x] -- price_i = round_half_up(P0*(60+i)/180) in
# lifecycle.py -- whose 1/180-of-P0 step is not a whole number
# of bps, so its descriptor names the class instead of inventing
# a step_bps, and the outcome price_bps label is
# round_half_up((60+i)*500/9). The grid dict is inside the
# signed announcement, so the class cannot be swapped after
# signing, and _outcome_message judges the step against
# the announced class only.
LEVERAGE_CLASSES = ("2x", "1.5x")
GRIDS = {
    "2x": {"steps": GRID_STEPS, "step_bps": GRID_STEP_BPS,
           "range_min_bps": RANGE_MIN_BPS,
           "range_max_bps": RANGE_MAX_BPS,
           "tail_outcomes": TAIL_OUTCOMES},
    "1.5x": {"steps": GRID_STEPS, "leverage_class": "1.5x",
             "range_min_bps": 3_333,
             "range_max_bps": RANGE_MAX_BPS,
             "tail_outcomes": TAIL_OUTCOMES},
}


# Geometric grid v2 (DECISIONS.md section 39, wired): GRIDS above
# stays the legacy v1 pair, byte for byte, so a pre-v2 announcement
# verifies exactly as it was signed. A v2 descriptor names
# grid_version 2 and pins the ppm table hash (grid_v2.py) and
# carries no step_bps -- a constant-ratio grid has none -- so v1,
# v2, a swapped-table v2 and a hand-edited hybrid are distinct
# events under the exact-dict match, never reinterpretations. The
# tails and their sentinels are version-independent.
GRIDS_V2 = {cls: grid_v2.grid_v2_descriptor(cls)
            for cls in LEVERAGE_CLASSES}


def grid_descriptor(leverage_class, grid_version=1):
    """The exact signed grid dict for one class and version."""
    if leverage_class not in LEVERAGE_CLASSES:
        raise ValueError(
            f"unknown leverage class {leverage_class!r}")
    grid_v2.require_grid_version(grid_version)
    return dict((GRIDS if grid_version == 1 else GRIDS_V2)
                [leverage_class])


def price_bps_for_step(step, leverage_class="2x", grid_version=1):
    """Outcome price_bps for one step of one class and grid
    version (mirror of lifecycle.cet_price_bps; the oracle
    package stays free of the prototype root)."""
    if leverage_class not in LEVERAGE_CLASSES:
        raise ValueError(
            f"unknown leverage class {leverage_class!r}")
    grid_v2.require_grid_version(grid_version)
    if step == TAIL_BELOW_FLOOR_STEP:
        return TAIL_BELOW_PRICE_BPS
    if step == TAIL_ABOVE_CAP_STEP:
        return TAIL_ABOVE_PRICE_BPS
    if grid_version == 2:
        return grid_v2.price_bps_label(step, leverage_class)
    if leverage_class == "2x":
        return RANGE_MIN_BPS + GRID_STEP_BPS * step
    return (2 * (60 + step) * 500 + 9) // 18


def announcement_grid(ann):
    """(leverage_class, grid_version) an announcement's grid
    descriptor names, or None when it is no class/version's
    exact dict (types included: grid_version True is not 1, and
    a float 2.0 is not version 2)."""
    grid = ann.get("grid") if isinstance(ann, dict) else None
    for version, grids in ((1, GRIDS), (2, GRIDS_V2)):
        for cls, descriptor in grids.items():
            if grid == descriptor and all(
                    type(grid[key]) is type(value)
                    for key, value in descriptor.items()):
                return cls, version
    return None


def announcement_leverage_class(ann):
    """The class an announcement's grid descriptor names (either
    grid version), or None. Callers pricing a step must use
    announcement_grid: the class alone does not name a grid."""
    named = announcement_grid(ann)
    return named[0] if named is not None else None


def announcement_grid_version(ann):
    named = announcement_grid(ann)
    return named[1] if named is not None else None

TIER_THRESHOLDS = {"normal": 5, "stress": 6}
PARTICIPANTS = 7

ANNOUNCEMENT_VERSION = 2
ANNOUNCEMENT_FIELDS = {
    "version", "kind", "tier", "threshold", "participants",
    "event_id", "vault_id", "currency", "maturity",
    "announced_at", "oracle_pubkey", "nonce_pubkey", "grid",
}
SIGNED_ANNOUNCEMENT_FIELDS = {"announcement", "announcement_signature"}
# Domain separation from the attestation outcome message and the
# v2 price round: an announcement signature can never be replayed
# as either, even though all three verify under the tier key.
ANNOUNCEMENT_SIGNING_DOMAIN = b"sfd-threshold-oracle-announcement/v0\n"


class ThresholdDlcError(Exception):
    pass


def cet_message(vault_id, step, price_bps, user_sats, hp_sats):
    """Byte-identical to dlc.cet_message / Rust cet_message."""
    if len(vault_id) != 32:
        raise ValueError("vault_id must be 32 bytes")
    hasher = hashlib.sha256()
    hasher.update(vault_id)
    hasher.update(int(step).to_bytes(4, "big"))
    hasher.update(int(price_bps).to_bytes(4, "big"))
    hasher.update(int(user_sats).to_bytes(8, "big"))
    hasher.update(int(hp_sats).to_bytes(8, "big"))
    return hasher.digest()


def _even_compressed(xonly):
    return (b"\x02" + xonly).hex()


def _parse_even_pubkey(hex_str):
    if not isinstance(hex_str, str):
        return None
    try:
        raw = bytes.fromhex(hex_str)
    except ValueError:
        return None
    if len(raw) != 33 or raw[0] != 0x02 or raw.hex() != hex_str:
        return None
    return _lift_x(int.from_bytes(raw[1:], "big"))


class TierParticipant:
    """One oracle operator's shares for one tier event.

    Holds a key share (long-term tier key) and a nonce share
    (this event only). The nonce share burns on first use."""

    def __init__(self, tier, key_share, nonce_share):
        if key_share.identifier != nonce_share.identifier:
            raise ThresholdDlcError("key/nonce share id mismatch")
        self.tier = tier
        self.identifier = key_share.identifier
        self._key_share = key_share
        self._nonce_share = nonce_share
        self._burned = False

    @property
    def burned(self):
        return self._burned

    def attestation_share(self, announcement, *, step, user_sats,
                          hp_sats, signer_ids):
        """Reveal z_i for one outcome -- once, ever, per event."""
        failures = verify_announcement(announcement)
        if failures:
            raise ThresholdDlcError(f"unusable announcement: {failures}")
        if announcement["tier"] != self.tier:
            raise ThresholdDlcError(
                f"participant is {self.tier!r}, announcement is "
                f"{announcement['tier']!r}; a share under the wrong "
                "tier completes nothing and burns the nonce")
        if _even_compressed(self._key_share.group_pubkey) \
                != announcement["oracle_pubkey"] \
                or _even_compressed(self._nonce_share.group_pubkey) \
                != announcement["nonce_pubkey"]:
            raise ThresholdDlcError(
                "shares do not match the announcement's pinned "
                "tier key / event nonce")
        signer_ids = sorted(set(signer_ids))
        if self.identifier not in signer_ids:
            raise ThresholdDlcError("signer set does not include self")
        if len(signer_ids) < announcement["threshold"]:
            raise ThresholdDlcError(
                f"{len(signer_ids)} signers below the "
                f"{announcement['tier']} threshold "
                f"{announcement['threshold']}; refusing before "
                "the burn so a later full set can still attest")
        if any(not 1 <= i <= announcement["participants"]
               for i in signer_ids):
            raise ThresholdDlcError("signer id outside participant set")
        message = _outcome_message(announcement, step, user_sats,
                                   hp_sats)
        if self._burned:
            raise ThresholdDlcError(
                "event nonce share already burned; a second share "
                "under one event nonce leaks the key share")
        self._burned = True
        e = _outcome_challenge(announcement, message)
        lam = frost._lagrange_at_zero(signer_ids, self.identifier)
        z = lam * (self._nonce_share._secret_share
                   + e * self._key_share._secret_share) % _N
        self._nonce_share._secret_share = 0
        if z == 0:
            raise ThresholdDlcError("attestation share is zero")
        return z


class TierEvent:
    """One tier's key DKG + fresh event-nonce DKG + announcement."""

    def __init__(self, tier, *, event_id, vault_id_hex, currency,
                 maturity, threshold=None, participants=PARTICIPANTS,
                 now=None, key_shares=None, leverage_class="2x",
                 grid_version=1):
        if tier not in TIER_THRESHOLDS:
            raise ThresholdDlcError(f"unknown tier {tier!r}")
        threshold = TIER_THRESHOLDS[tier] if threshold is None \
            else threshold
        if currency not in ("USD", "EUR", "BRL"):
            raise ThresholdDlcError(f"unknown currency {currency!r}")
        if leverage_class not in LEVERAGE_CLASSES:
            raise ThresholdDlcError(
                f"unknown leverage class {leverage_class!r}")
        if not isinstance(event_id, str) or not event_id:
            raise ThresholdDlcError("event_id must be non-empty")
        announced_at = int(time.time()) if now is None else now
        if not isinstance(maturity, int) or isinstance(maturity, bool) \
                or maturity <= announced_at:
            raise ThresholdDlcError(
                "maturity must be an integer after announced_at")
        try:
            vault_id = bytes.fromhex(vault_id_hex)
        except (ValueError, TypeError):
            vault_id = b""
        if len(vault_id) != 32:
            raise ThresholdDlcError("vault_id_hex must be 32 bytes hex")
        # The tier key DKG is long-term (reused across events when
        # key_shares is passed in); the event nonce DKG is always
        # fresh -- reusing a nonce across events leaks the tier
        # key on the second attestation, as in Phase 1.
        if key_shares is None:
            key_shares = frost.dkg(threshold, participants)
        nonce_shares = frost.dkg(threshold, participants)
        if key_shares[1].group_pubkey == nonce_shares[1].group_pubkey:
            raise ThresholdDlcError("event nonce equals tier key")
        self.tier = tier
        self.threshold = threshold
        self.participants = {
            i: TierParticipant(tier, key_shares[i], nonce_shares[i])
            for i in key_shares
        }
        self._key_shares = key_shares
        self._nonce_shares = nonce_shares
        self.announcement = {
            "version": ANNOUNCEMENT_VERSION,
            "kind": "sfd_threshold_oracle_announcement",
            "tier": tier,
            "threshold": threshold,
            "participants": participants,
            "event_id": event_id,
            "vault_id": vault_id.hex(),
            "currency": currency,
            "maturity": maturity,
            "announced_at": announced_at,
            "oracle_pubkey": _even_compressed(
                key_shares[1].group_pubkey),
            "nonce_pubkey": _even_compressed(
                nonce_shares[1].group_pubkey),
            "grid": grid_descriptor(leverage_class, grid_version),
        }

    def verification_shares(self):
        """{id: (key verification point, nonce verification point)}
        for per-share checking by the aggregator."""
        return {i: (self._key_shares[i].verification_share,
                    self._nonce_shares[i].verification_share)
                for i in self.participants}


def make_oracle_set(*, event_id, vault_id_hex, currency, maturity,
                    now=None, leverage_class="2x", grid_version=1):
    """Both tiers for one vault settlement event: distinct keys,
    distinct event nonces, same vault/event/maturity. Returns
    {"normal": TierEvent, "stress": TierEvent}."""
    events = {
        tier: TierEvent(tier, event_id=event_id,
                        vault_id_hex=vault_id_hex, currency=currency,
                        maturity=maturity, now=now,
                        leverage_class=leverage_class,
                        grid_version=grid_version)
        for tier in ("normal", "stress")
    }
    failures = verify_oracle_set(
        {tier: ev.announcement for tier, ev in events.items()})
    if failures:
        raise ThresholdDlcError(f"oracle set unusable: {failures}")
    return events


def oracle_set_id(announcements):
    """Commitment pinning both tier announcements in vault terms:
    SHA-256 of the canonical JSON of {tier: announcement}."""
    canonical = json.dumps(announcements, sort_keys=True,
                           separators=(",", ":"),
                           allow_nan=False).encode()
    return hashlib.sha256(canonical).hexdigest()


def verify_announcement(ann):
    """Failure strings; empty = usable. Exact writer shape, tier
    threshold pinned to the whitepaper table, even-y points."""
    failures = []
    if not isinstance(ann, dict):
        return [f"announcement is not an object ({type(ann).__name__})"]
    if set(ann) != ANNOUNCEMENT_FIELDS:
        failures.append(
            f"announcement fields {sorted(ann)} are not the "
            f"writer's {sorted(ANNOUNCEMENT_FIELDS)}")
    if ann.get("version") != ANNOUNCEMENT_VERSION \
            or isinstance(ann.get("version"), bool):
        failures.append(f"version {ann.get('version')!r} is not 2")
    if ann.get("kind") != "sfd_threshold_oracle_announcement":
        failures.append(f"kind {ann.get('kind')!r} is not "
                        "sfd_threshold_oracle_announcement")
    tier = ann.get("tier")
    if tier not in TIER_THRESHOLDS:
        failures.append(f"tier {tier!r} is not normal/stress")
    elif ann.get("threshold") != TIER_THRESHOLDS[tier]:
        failures.append(
            f"threshold {ann.get('threshold')!r} is not the "
            f"{tier} tier's {TIER_THRESHOLDS[tier]}")
    if ann.get("participants") != PARTICIPANTS:
        failures.append(
            f"participants {ann.get('participants')!r} is not "
            f"{PARTICIPANTS}")
    if not isinstance(ann.get("event_id"), str) \
            or not ann.get("event_id"):
        failures.append("event_id is not a non-empty string")
    vault_id_hex = ann.get("vault_id")
    try:
        vault_id = bytes.fromhex(vault_id_hex) \
            if isinstance(vault_id_hex, str) else b""
    except ValueError:
        vault_id = b""
    if len(vault_id) != 32 or vault_id.hex() != vault_id_hex:
        failures.append("vault_id is not canonical lowercase "
                        "32-byte hex")
    if ann.get("currency") not in ("USD", "EUR", "BRL"):
        failures.append(f"currency {ann.get('currency')!r} is not "
                        "USD/EUR/BRL")
    maturity, announced_at = ann.get("maturity"), ann.get("announced_at")
    if not isinstance(maturity, int) or isinstance(maturity, bool) \
            or maturity <= 0:
        failures.append("maturity is not a positive integer")
    if not isinstance(announced_at, int) \
            or isinstance(announced_at, bool) or announced_at <= 0:
        failures.append("announced_at is not a positive integer")
    elif isinstance(maturity, int) and announced_at >= maturity:
        failures.append("announced_at is not before maturity")
    oracle_point = _parse_even_pubkey(ann.get("oracle_pubkey", ""))
    nonce_point = _parse_even_pubkey(ann.get("nonce_pubkey", ""))
    if oracle_point is None:
        failures.append("oracle_pubkey is not an even-y compressed point")
    if nonce_point is None:
        failures.append("nonce_pubkey is not an even-y compressed point")
    if oracle_point is not None and oracle_point == nonce_point:
        failures.append("event nonce equals tier key")
    if announcement_leverage_class(ann) is None:
        failures.append(
            "grid descriptor is neither the WP2 2x grid nor "
            "the 1.5x grid")
    return failures


def verify_oracle_set(announcements):
    """Both tiers present, individually valid, same event/vault/
    currency/maturity, and no key or nonce shared across tiers --
    a shared nonce would let one tier's attestation plus the
    other's leak a tier key, and a shared key would make the
    tiers indistinguishable to v2 verification."""
    failures = []
    if not isinstance(announcements, dict) \
            or set(announcements) != {"normal", "stress"}:
        return ["oracle set must carry exactly normal and stress"]
    for tier, ann in announcements.items():
        for failure in verify_announcement(ann):
            failures.append(f"{tier}: {failure}")
        if isinstance(ann, dict) and ann.get("tier") != tier:
            failures.append(
                f"{tier}: announcement labels itself "
                f"{ann.get('tier')!r}")
    normal, stress = announcements["normal"], announcements["stress"]
    if all(isinstance(a, dict) for a in (normal, stress)):
        for field in ("event_id", "vault_id", "currency", "maturity",
                      "grid"):
            if normal.get(field) != stress.get(field):
                failures.append(
                    f"tiers disagree on {field}: "
                    f"{normal.get(field)!r} vs {stress.get(field)!r}")
        keys = [normal.get("oracle_pubkey"), normal.get("nonce_pubkey"),
                stress.get("oracle_pubkey"), stress.get("nonce_pubkey")]
        if len(set(keys)) != 4:
            failures.append(
                "tier keys/event nonces are not four distinct points")
    return failures


def announcement_signing_bytes(announcement):
    """Domain-separated canonical JSON of one announcement -- the
    exact bytes a tier FROST-signs. Canonicalisation matches
    oracle_set_id (sorted keys, compact separators, ensure_ascii),
    so the signed bytes and the pinned set id commit to the same
    announcement."""
    failures = verify_announcement(announcement)
    if failures:
        raise ThresholdDlcError(f"unusable announcement: {failures}")
    canonical = json.dumps(announcement, sort_keys=True,
                           separators=(",", ":"),
                           allow_nan=False).encode()
    return ANNOUNCEMENT_SIGNING_DOMAIN + canonical


def _frost_sign_tier(event, signer_ids, message, label):
    """FROST-aggregate one message under a tier's key shares.

    Fresh signing nonces only -- the event nonce shares are never
    touched. Refuses malformed or below-threshold signer sets
    before any session is opened, a share that fails per-share
    verification (identifiable abort), and an aggregate whose R
    collides with a pinned point (R == event nonce would leak the
    tier key against the attestation, R == tier key directly)."""
    announcement = event.announcement
    signer_ids = list(signer_ids)
    if len(set(signer_ids)) != len(signer_ids) or any(
            not isinstance(i, int) or isinstance(i, bool)
            or i not in event.participants for i in signer_ids):
        raise ThresholdDlcError(
            "signer ids must be distinct participant ids")
    if len(signer_ids) < announcement["threshold"]:
        raise ThresholdDlcError(
            f"{len(signer_ids)} signers below the "
            f"{announcement['tier']} threshold "
            f"{announcement['threshold']}; refusing before opening "
            "any signing session")
    signer_ids = sorted(signer_ids)
    sessions = {i: frost.SigningSession(event._key_shares[i])
                for i in signer_ids}
    commitments = {i: s.commitment for i, s in sessions.items()}
    shares = {i: s.sign_share(message, commitments)
              for i, s in sessions.items()}
    group_pubkey = event._key_shares[1].group_pubkey
    for i in signer_ids:
        if not frost.verify_signature_share(
                i, shares[i], message, commitments,
                event._key_shares[i].verification_share,
                group_pubkey):
            raise ThresholdDlcError(
                f"{label} signature share from signer {i} does "
                "not verify; identifiable abort, nothing aggregated")
    signature = frost.aggregate(message, commitments, shares,
                                group_pubkey)
    pinned_x = {bytes.fromhex(announcement[field])[1:]
                for field in ("oracle_pubkey", "nonce_pubkey")}
    if signature[:32] in pinned_x:
        raise ThresholdDlcError(
            f"{label} signature R collides with a pinned point; "
            "refusing to release it, retry with fresh sessions")
    return signature


def sign_tier_message(event, signer_ids, message):
    """FROST-sign a non-announcement, non-CET message under a tier.

    This is the v2 price round's signing path (threshold_round.py):
    the same key shares, fresh signing nonces, per-share
    verification and pinned-point R check as the announcement,
    with the cross-protocol doors shut first. A message carrying
    the announcement domain is refused (announcements sign only
    through sign_announcement, with its burned-event rule), and a
    bare 32-byte message is refused because the CET outcome
    message is exactly a 32-byte digest -- a tier must never be
    usable as a signing oracle for another protocol's bytes.
    Callers sign domain-shaped bytes (the v2 round's canonical
    JSON); what those bytes mean stays the caller's validation.
    Signing after the event attestation is not refused here: the
    FROST nonces are fresh and the R-collision check above is what
    keeps the public attestation secret from combining with this
    signature into the tier key."""
    if not isinstance(message, (bytes, bytearray)) or not message:
        raise ThresholdDlcError("message must be non-empty bytes")
    message = bytes(message)
    if message.startswith(ANNOUNCEMENT_SIGNING_DOMAIN):
        raise ThresholdDlcError(
            "announcement-domain bytes sign only through "
            "sign_announcement")
    if len(message) == 32:
        raise ThresholdDlcError(
            "a bare 32-byte message is the CET outcome shape; "
            "refusing to be a cross-protocol signing oracle")
    failures = verify_announcement(event.announcement)
    if failures:
        raise ThresholdDlcError(f"unusable announcement: {failures}")
    if _even_compressed(event._key_shares[1].group_pubkey) \
            != event.announcement["oracle_pubkey"]:
        raise ThresholdDlcError(
            "announcement oracle_pubkey is not this event's tier key")
    return _frost_sign_tier(event, signer_ids, message, "tier")


def sign_announcement(event, signer_ids):
    """FROST-sign one tier event's announcement with its key shares.

    Fresh signing nonces only: the event nonce shares are not
    touched and stay unburned for the one attestation. Refuses
    below-threshold or malformed signer sets before any session is
    opened, a tampered announcement whose oracle_pubkey is not
    this event's tier key, signing after any participant has
    attested (the announcement precedes funding; after attestation
    it certifies nothing), a signature share that fails per-share
    verification (identifiable abort), and an aggregate whose R
    collides with a pinned point (see the module header)."""
    announcement = event.announcement
    message = announcement_signing_bytes(announcement)
    if _even_compressed(event._key_shares[1].group_pubkey) \
            != announcement["oracle_pubkey"]:
        raise ThresholdDlcError(
            "announcement oracle_pubkey is not this event's tier key")
    if any(p.burned for p in event.participants.values()):
        raise ThresholdDlcError(
            "a participant already attested; announcement signing "
            "is closed for this event")
    signature = _frost_sign_tier(event, signer_ids, message,
                                 "announcement")
    signed = {"announcement": announcement,
              "announcement_signature": signature.hex()}
    failures = verify_signed_announcement(signed)
    if failures:
        raise ThresholdDlcError(
            f"signed announcement does not verify: {failures}")
    return signed


def verify_signed_announcement(signed):
    """Failure strings; empty = self-certifying. Exact wrapper
    shape (no claimed signer list -- the aggregate cannot prove
    one), announcement valid, signature canonical 64-byte hex
    verifying under the announcement's own tier key over the
    domain-separated canonical bytes, and R distinct from both
    pinned points."""
    failures = []
    if not isinstance(signed, dict):
        return [f"signed announcement is not an object "
                f"({type(signed).__name__})"]
    if set(signed) != SIGNED_ANNOUNCEMENT_FIELDS:
        failures.append(
            f"signed announcement fields {sorted(signed)} are not "
            f"the writer's {sorted(SIGNED_ANNOUNCEMENT_FIELDS)}")
    announcement = signed.get("announcement")
    ann_failures = verify_announcement(announcement)
    failures.extend(ann_failures)
    signature_hex = signed.get("announcement_signature")
    try:
        signature = bytes.fromhex(signature_hex) \
            if isinstance(signature_hex, str) else b""
    except ValueError:
        signature = b""
    if len(signature) != 64 or signature.hex() != signature_hex:
        failures.append(
            "announcement_signature is not canonical lowercase "
            "64-byte hex")
        return failures
    if ann_failures:
        return failures
    pinned_x = {bytes.fromhex(announcement[field])[1:]: field
                for field in ("oracle_pubkey", "nonce_pubkey")}
    if signature[:32] in pinned_x:
        failures.append(
            f"announcement signature R equals the pinned "
            f"{pinned_x[signature[:32]]}; releasing it would leak "
            "the tier key against the attestation")
    oracle_x = bytes.fromhex(announcement["oracle_pubkey"])[1:]
    message = announcement_signing_bytes(announcement)
    if not schnorr_verify(oracle_x, hashlib.sha256(message).digest(),
                          signature):
        failures.append(
            "announcement signature does not verify under the "
            "announcement's tier key")
    return failures


def sign_oracle_set(events, signer_ids):
    """Sign both tiers' announcements. `events` and `signer_ids`
    are {tier: TierEvent} / {tier: [ids]} with exactly the normal
    and stress tiers; the result is verified as a set before it
    is returned."""
    if not isinstance(events, dict) \
            or set(events) != {"normal", "stress"}:
        raise ThresholdDlcError(
            "oracle set must carry exactly normal and stress events")
    if not isinstance(signer_ids, dict) \
            or set(signer_ids) != {"normal", "stress"}:
        raise ThresholdDlcError(
            "signer ids must carry exactly normal and stress tiers")
    signed = {tier: sign_announcement(events[tier], signer_ids[tier])
              for tier in ("normal", "stress")}
    failures = verify_signed_oracle_set(signed)
    if failures:
        raise ThresholdDlcError(
            f"signed oracle set does not verify: {failures}")
    return signed


def verify_signed_oracle_set(signed_set):
    """Both tiers self-certifying, the inner announcements a valid
    oracle set (same event/vault/currency/maturity, four distinct
    pinned points), and neither signature R colliding with any
    pinned point or the other tier's signature R -- a shared R
    across tiers is signing-nonce reuse and is refused even though
    two equations alone would not yet leak a key."""
    if not isinstance(signed_set, dict) \
            or set(signed_set) != {"normal", "stress"}:
        return ["signed oracle set must carry exactly normal and "
                "stress"]
    failures = []
    for tier, signed in signed_set.items():
        for failure in verify_signed_announcement(signed):
            failures.append(f"{tier}: {failure}")
        if isinstance(signed, dict) \
                and isinstance(signed.get("announcement"), dict) \
                and signed["announcement"].get("tier") != tier:
            failures.append(
                f"{tier}: announcement labels itself "
                f"{signed['announcement'].get('tier')!r}")
    announcements = {
        tier: signed.get("announcement")
        if isinstance(signed, dict) else None
        for tier, signed in signed_set.items()}
    if all(isinstance(a, dict) for a in announcements.values()):
        failures.extend(verify_oracle_set(announcements))
        pinned_x = {bytes.fromhex(a[field])[1:]
                    for a in announcements.values()
                    for field in ("oracle_pubkey", "nonce_pubkey")
                    if _parse_even_pubkey(a.get(field, "")) is not None}
        signature_r = {}
        for tier, signed in signed_set.items():
            signature_hex = signed.get("announcement_signature") \
                if isinstance(signed, dict) else None
            try:
                signature = bytes.fromhex(signature_hex) \
                    if isinstance(signature_hex, str) else b""
            except ValueError:
                signature = b""
            if len(signature) == 64:
                signature_r[tier] = signature[:32]
                if signature[:32] in pinned_x:
                    failures.append(
                        f"{tier}: announcement signature R collides "
                        "with a pinned point of the oracle set")
        if len(signature_r) == 2 \
                and signature_r["normal"] == signature_r["stress"]:
            failures.append(
                "tier announcement signatures share one R; "
                "signing-nonce reuse across tiers")
    return failures


def _outcome_message(announcement, step, user_sats, hp_sats):
    for name, value in (("step", step), ("user_sats", user_sats),
                        ("hp_sats", hp_sats)):
        if not isinstance(value, int) or isinstance(value, bool):
            raise ThresholdDlcError(f"{name} {value!r} is not an integer")
    if not 0 <= step < OUTCOME_COUNT:
        raise ThresholdDlcError(
            f"step {step} outside the {GRID_STEPS}-step grid "
            f"plus tails {TAIL_BELOW_FLOOR_STEP}/"
            f"{TAIL_ABOVE_CAP_STEP}")
    if user_sats < 0 or hp_sats < 0:
        raise ThresholdDlcError("payout satoshis cannot be negative")
    named = announcement_grid(announcement)
    if named is None:
        raise ThresholdDlcError(
            "announcement grid is no class/version's; no outcome "
            "message exists for it")
    price_bps = price_bps_for_step(step, *named)
    return cet_message(bytes.fromhex(announcement["vault_id"]), step,
                       price_bps, user_sats, hp_sats)


def _outcome_challenge(announcement, message):
    nonce_x = bytes.fromhex(announcement["nonce_pubkey"])[1:]
    oracle_x = bytes.fromhex(announcement["oracle_pubkey"])[1:]
    digest = _tagged_hash("BIP0340/challenge",
                          nonce_x + oracle_x + message)
    return int.from_bytes(digest, "big") % _N


def outcome_adaptor_point(announcement, *, step, user_sats, hp_sats):
    """T_m = R + e_m*P compressed hex -- the point that tier's CET
    for this outcome is adaptor-signed under."""
    failures = verify_announcement(announcement)
    if failures:
        raise ThresholdDlcError(f"unusable announcement: {failures}")
    message = _outcome_message(announcement, step, user_sats, hp_sats)
    nonce_point = _parse_even_pubkey(announcement["nonce_pubkey"])
    oracle_point = _parse_even_pubkey(announcement["oracle_pubkey"])
    e = _outcome_challenge(announcement, message)
    point = frost._point_add(nonce_point,
                             frost._point_mul(e, oracle_point))
    if point is None:
        raise ThresholdDlcError("outcome point is infinity")
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    return (prefix + point[0].to_bytes(32, "big")).hex()


def adaptor_grid(announcement, payouts):
    """The tier's full CET adaptor grid: 303 points for the 303
    (user_sats, hp_sats) payout rows -- the 301 grid steps then
    tails 301/302 -- in step order. A 301-row table is the
    pre-tail event and refuses: pre-signing it under a tail
    announcement would fund a vault whose tails nobody signed.
    """
    if len(payouts) != OUTCOME_COUNT:
        raise ThresholdDlcError(
            f"payout table has {len(payouts)} rows, grid needs "
            f"{OUTCOME_COUNT} ({GRID_STEPS} steps plus tails)")
    return [outcome_adaptor_point(announcement, step=step,
                                  user_sats=user, hp_sats=hp)
            for step, (user, hp) in enumerate(payouts)]


def verify_attestation_share(announcement, identifier, z, *, step,
                             user_sats, hp_sats, signer_ids,
                             verification_shares):
    """Identifiable abort: z_i*G == lambda_i*(K_i + e_m*X_i)."""
    if not isinstance(z, int) or not 1 <= z <= _N - 1:
        return False
    message = _outcome_message(announcement, step, user_sats, hp_sats)
    e = _outcome_challenge(announcement, message)
    lam = frost._lagrange_at_zero(sorted(set(signer_ids)), identifier)
    key_point, nonce_point = verification_shares[identifier]
    expect = frost._point_mul(
        lam, frost._point_add(nonce_point,
                              frost._point_mul(e, key_point)))
    return frost._point_mul(z) == expect


def aggregate_attestation(announcement, shares, *, step, user_sats,
                          hp_sats, verification_shares=None):
    """Sum verified shares into the attestation secret s_m.

    Refuses below-threshold sets and any share that fails
    per-share verification (when verification shares are given);
    the aggregate must complete exactly this outcome's adaptor
    point and verify as a BIP340 signature under the tier key,
    or nothing is returned."""
    failures = verify_announcement(announcement)
    if failures:
        raise ThresholdDlcError(f"unusable announcement: {failures}")
    signer_ids = sorted(shares)
    if len(signer_ids) < announcement["threshold"]:
        raise ThresholdDlcError(
            f"{len(signer_ids)} shares below the "
            f"{announcement['tier']} threshold "
            f"{announcement['threshold']}")
    if verification_shares is not None:
        for i in signer_ids:
            if not verify_attestation_share(
                    announcement, i, shares[i], step=step,
                    user_sats=user_sats, hp_sats=hp_sats,
                    signer_ids=signer_ids,
                    verification_shares=verification_shares):
                raise ThresholdDlcError(
                    f"attestation share from signer {i} does not "
                    "verify; identifiable abort, nothing aggregated")
    s = sum(shares.values()) % _N
    if s == 0:
        raise ThresholdDlcError("aggregate attestation secret is zero")
    secret_hex = s.to_bytes(32, "big").hex()
    if not verify_attestation(announcement, secret_hex, step=step,
                              user_sats=user_sats, hp_sats=hp_sats):
        raise ThresholdDlcError(
            "aggregate does not complete this outcome's adaptor "
            "point; refusing to release it")
    return secret_hex


def verify_attestation(announcement, secret_hex, *, step, user_sats,
                       hp_sats):
    """True iff secret*G is this tier outcome's adaptor point --
    equivalently (R_x || secret) is a BIP340 signature over the
    outcome message under the tier key. Both are checked."""
    try:
        s = int.from_bytes(bytes.fromhex(secret_hex), "big")
    except (ValueError, TypeError):
        return False
    if not 1 <= s <= _N - 1 or secret_hex != s.to_bytes(32, "big").hex():
        return False
    point = frost._point_mul(s)
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    compressed = (prefix + point[0].to_bytes(32, "big")).hex()
    if compressed != outcome_adaptor_point(
            announcement, step=step, user_sats=user_sats,
            hp_sats=hp_sats):
        return False
    message = _outcome_message(announcement, step, user_sats, hp_sats)
    nonce_x = bytes.fromhex(announcement["nonce_pubkey"])[1:]
    oracle_x = bytes.fromhex(announcement["oracle_pubkey"])[1:]
    return schnorr_verify(oracle_x, message, nonce_x + bytes.fromhex(secret_hex))
