# Unilateral early settlement for the threshold and cohort paths
# (GATES_C7_C8.md C8 remainder 2; council record with the numbers
# in docs/early-settlement-council.md).
#
# The defect. Tier CETs carry absolute locktimes -- stress at
# maturity, normal at maturity + 3,600 s -- so the +-30% early
# roll was cooperative only: a counterparty who refuses, plus a
# further fall, settled at the tail clamp at maturity, and
# nothing could be locked in early. Only the single-oracle path
# (locktime 0) settled an attested CET alone.
#
# What Bitcoin today can and cannot do, stated before the design
# so nothing here is read as more than it is. Consensus has no
# covenant, no transaction expiry and no price: a pre-signed CET
# can be made non-final before a time (nLockTime) but never
# invalid after one, and it can be encrypted under an oracle
# outcome point but never conditioned on the market. Every shape
# the council counted therefore depends on the threshold oracle
# attesting; the difference between shapes is how many nonces,
# CETs and discretion that attestation needs. This module does
# not remove oracle trust. It removes the COUNTERPARTY from the
# exit: once the public attestation exists, either party alone --
# or any keeper holding the pre-signed CET -- completes and
# broadcasts it, and the funding UTXO is spent exactly once.
#
# Per-vault threshold path: ONE extra stress-tier event, not one
# per checkpoint. A fresh 6-of-7 event nonce under the stress
# key, whose outcome set is only the trigger zone (steps at or
# past +-30%, plus both tails: 184 outcomes at 2x, 196 at 1.5x)
# and whose CETs are final from `starts_at` (one TWAP hour after
# creation), not from maturity. The event is a first-passage
# event: the operators evaluate the existing hourly round price
# (the stress-TWAP selection, stress_twap.py) and attest the
# step of the first hourly close at or past the trigger, or
# attest nothing ever. One nonce, one reveal, the one-shot burn
# discipline of threshold_dlc.py unchanged -- the outcome set
# being "which trigger step, whenever it first happens" is an
# ordinary enumerated DLC event, not new cryptography. Binding
# a checkpoint into every message instead would multiply the
# CETs by the checkpoint count (27 x 184 = 4,968 at six-hourly
# checkpoints) to buy timestamp auditability the public hourly
# rounds already give: an attested step no hourly TWAP ever
# reached is provably false against the signed rounds. The
# honest cost is timing discretion inside the trigger zone -- a
# threshold that delays attests a later, worse step, which is
# settlement at a real later price, and a threshold that
# fabricates can settle in the trigger zone at any time after
# `starts_at`. That last power is exactly why the in-band steps
# are NOT in this event and the maturity nonces stay separate:
# unlocking the stress maturity grid instead would have handed
# six colluding operators every step, in-band included, at any
# time, and burned the maturity attestation on the early one.
#
# Cohort path: the same trick is impossible, and the reason is
# structural, not a missing feature. A cohort nonce is shared
# and vault-agnostic, so it cannot attest "the first passage of
# a trigger it does not know, for a vault it cannot see", and
# one reveal must serve everyone. Cohort checkpoints therefore
# attest UNCONDITIONALLY, on a standing six-hourly schedule:
# the bucket of the checkpoint TWAP, digit by digit. Digits are
# the load-bearing choice. Reusing the intermediate daily cohort
# events would need every trigger bucket enumerated -- 5,377 of
# the 5,501 pinned buckets are outside +-30% of the prototype
# entry, because the clamped tails are thousands of buckets
# wide -- per checkpoint. Base-4 digit decomposition of the
# bucket index (7 digits, 7 nonce DKGs a checkpoint, stress tier
# only) signs the in-band trigger buckets finely and the tails
# as dyadic prefixes: 171 CETs a checkpoint on the 2x prototype,
# 264 at 1.5x, and an in-band bucket completes nothing because
# no CET was signed for it. A checkpoint CET's locktime is its
# checkpoint, so no checkpoint can settle a vault before its
# time even if its digits leak early.
#
# Expiry, honestly. No early CET here expires; Bitcoin has no
# such thing. A revealed early CET stays broadcastable until
# something else spends the funding output, so a party who
# sleeps can find a stale early CET racing the maturity CET.
# What bounds this is that the attestation is public and the CET
# is completable by EITHER side: after a public reveal, waiting
# is weakly dominated for the losing side in sats (recovery lets
# the winner broadcast the stale CET, a further fall lets the
# winner take the maturity tail instead), so a vigilant party
# or keeper settles at once. The hard-expiry alternative -- a
# pre-signed chain of advance transactions moving the UTXO each
# epoch -- was counted and rejected in the council record: it
# needs the same vigilance (somebody must confirm the advance),
# pays an on-chain fee an epoch, and multiplies the pre-signed
# set, to expire a CET either party could already have broadcast.
# Vigilance is not new here: the stress priority window is
# 3,600 s and the refund grace a day, and both already assume a
# watcher. What remains real: a threshold that reveals PRIVATELY
# to one party hands that party a free option until maturity.
# Six of seven colluding can already fabricate the maturity
# price, so this is the same trust assumption, named, not a new
# one -- but it is a reason the reveal must go to the public
# board, and a limit no script available today removes.
#
# Fees. An early CET is an ordinary CET: fixed agreed fee, no RBF
# (sequence 0xFFFFFFFE enables the locktime), CPFP through the
# broadcaster's own payout output (fee_market.py). The user
# output always exists, so the user can always bump; on the
# single-output floor tail the provider has no output to bump
# through, and does not need one -- that CET pays the provider
# nothing. The refund keeps its maturity-plus-grace locktime, so
# an early CET has the whole remaining life plus the grace day
# to confirm before any refund race exists.
#
# This module is the oracle/message layer, in-process like
# threshold_dlc.py's TierEvent: one process holds the operators'
# shares, so it proves the cryptography and the outcome sets,
# not operator independence or transport. The transaction layer
# is prototype/sfd-vault/src/early_settle.rs (pre-sign, receiving
# gate, completion), and the threshold path is spent in regtest
# by prototype/regtest/rehearse_early_settlement.py. Per-operator
# transport, the two-party signing sessions and encoding, and
# driver/keeper wiring are named remainders in the council
# record, not claims here.
#
# Test only. No mainnet keys, no real funds, no live oracle.

import bisect
import hashlib
import json
import time

from . import cohort_attestation as cohort
from . import frost, grid_v2
from . import threshold_dlc as td
from .bip340 import _N, _tagged_hash, schnorr_verify

EarlySettlementError = td.ThresholdDlcError

THRESHOLD = 6            # stress tier only, both paths
PARTICIPANTS = 7
TRIGGER_BPS = 3_000      # +-30%, lifecycle.ROLL_TRIGGER_BPS
EVALUATION = "hourly_stress_twap_first_passage"
CHECKPOINT_SECONDS = 21_600          # six-hourly, 00/06/12/18 UTC
DIGIT_BASE = 4
DIGIT_COUNT = 7                      # 4**7 = 16,384 > 5,501 buckets
EARLY_MESSAGE_DOMAIN = b"sfd-early-settlement-v1\x00"
DIGIT_MESSAGE_DOMAIN = b"sfd-cohort-early-digit-v1\x00"
SIGNING_DOMAIN = b"sfd-early-settlement-announcement/v0\n"

# Trigger steps of the per-vault grid, exact per class and grid
# version (docs/early-v2-edge-council.md). The +-30% trigger is
# a property of the OBSERVED hourly price, never of a step's
# representative, so the outcome set is the selector's image of
# the trigger prices: every step some trigger price names, no
# step none does. v1: 2x bps 5,000 + 50i gives i <= 40 / i >= 160
# and 1.5x (60 + i) / 180 of P0 gives i <= 66 / i >= 174, the
# representatives exactly on both lines, so the price and
# representative readings agree. v2 (pinned ppm, exact
# midpoints): 2x 73/207, 1.5x 124/228. Exactly one edge of the
# four carries a representative inside the line -- 2x step 73 at
# 700,602 ppm, 6.02 bp of P0 in band, because 0.7x P0 itself
# selects it; the council record counts the hole, the clamp and
# the shifted trigger that excluding it would cost. Declared
# tolerance: that one outcome is priced 6.02 bp of P0 inside
# the line and is attestable honestly only on a close at or
# past it, so a reveal with no such close is provably false
# against the signed rounds, exactly as any trigger reveal is.
# The tails are in, both versions: a gap through the floor
# between hourly closes is the case early settlement exists
# for. lifecycle.TRIGGER_STEP_EDGES carries the same table for
# the row-only roll builders; a parity test pins them.
_TRIGGER_EDGES = {
    ("2x", 1): (40, 160), ("1.5x", 1): (66, 174),
    ("2x", 2): (73, 207), ("1.5x", 2): (124, 228),
}
_LEVERAGE_CLASSES = ("2x", "1.5x")

EARLY_ANNOUNCEMENT_FIELDS = {
    "version", "kind", "tier", "threshold", "participants",
    "event_id", "vault_id", "currency", "leverage_class",
    "starts_at", "maturity", "announced_at", "oracle_pubkey",
    "nonce_pubkey", "trigger_bps", "evaluation",
}
# A grid v2 early announcement adds exactly one field, "grid":
# the same signed descriptor the maturity tiers carry (version
# plus the pinned table hash, threshold_dlc.GRIDS_V2), exact-dict
# matched. Absence is the legacy v1 event, byte for byte as it
# was signed before v2 existed; a "grid" naming v1, the other
# class, a swapped table or a hybrid is refused, never
# reinterpreted. The vault id already binds the version (0x02
# tag byte), so the outcome message needs no new domain.
CHECKPOINT_ANNOUNCEMENT_FIELDS = {
    "version", "kind", "tier", "threshold", "participants",
    "event_id", "currency", "checkpoint", "announced_at",
    "oracle_pubkey", "nonce_pubkeys", "digit_base", "digit_count",
    "bucket_max",
}


def _int(name, value, minimum=None):
    if not isinstance(value, int) or isinstance(value, bool):
        raise EarlySettlementError(f"{name} {value!r} is not an integer")
    if minimum is not None and value < minimum:
        raise EarlySettlementError(f"{name} {value} is below {minimum}")
    return value


def _require_grid(grid_version):
    try:
        return grid_v2.require_grid_version(grid_version)
    except ValueError as exc:
        raise EarlySettlementError(str(exc)) from exc


def trigger_steps(leverage_class="2x", grid_version=1):
    """The early event's outcome set: the grid steps some +-30%
    trigger price selects, then tails 301/302. Never a step no
    trigger price can name (v2 2x step 73 is in, priced 6.02 bp
    of P0 inside the line; see _TRIGGER_EDGES)."""
    if leverage_class not in _LEVERAGE_CLASSES:
        raise EarlySettlementError(
            f"unknown leverage class {leverage_class!r}")
    down, up = _TRIGGER_EDGES[(leverage_class,
                               _require_grid(grid_version))]
    return (list(range(down + 1)) + list(range(up, td.GRID_STEPS))
            + [td.TAIL_BELOW_FLOOR_STEP, td.TAIL_ABOVE_CAP_STEP])


def _step_price_cents(p0_cents, step, leverage_class, grid_version=1):
    """Mirror of cet.rs cet_payout grid prices (tails excluded).
    v2 interior rows are round_half_up(P0 * ppm / 1e6) from the
    pinned table; the endpoints are the v1 boundary cents
    exactly, so the tails continue the same edges."""
    if grid_version == 2 and step not in (0, td.GRID_STEPS - 1):
        ppm = grid_v2.GRID_V2_PPM[leverage_class][step]
        return (p0_cents * ppm + 500_000) // 1_000_000
    if leverage_class == "2x":
        bps = td.RANGE_MIN_BPS + step * td.GRID_STEP_BPS
        return (p0_cents * bps + 5_000) // 10_000
    n, d = p0_cents * (60 + step), 180
    return (2 * n + d) // (2 * d)


def early_step_for_price(p0_cents, price_cents, leverage_class="2x",
                         grid_version=1):
    """The early outcome an hourly TWAP close attests, or None
    inside the trigger band (nothing is attested, the nonce stays
    unburned). Mirrors cet.rs cet_for_price exactly -- strict
    tails past the boundary prices, nearest step inside -- then
    refuses to name a step outside the announced outcome set, so
    a rounding edge can never invent an in-band early CET."""
    _int("p0_cents", p0_cents, 1)
    _int("price_cents", price_cents, 1)
    if leverage_class not in _LEVERAGE_CLASSES:
        raise EarlySettlementError(
            f"unknown leverage class {leverage_class!r}")
    _require_grid(grid_version)
    if not (price_cents * 10_000 <= p0_cents * (10_000 - TRIGGER_BPS)
            or price_cents * 10_000
            >= p0_cents * (10_000 + TRIGGER_BPS)):
        return None
    floor = _step_price_cents(p0_cents, 0, leverage_class, grid_version)
    cap = _step_price_cents(p0_cents, td.GRID_STEPS - 1,
                            leverage_class, grid_version)
    if price_cents < floor:
        return td.TAIL_BELOW_FLOOR_STEP
    if price_cents > cap:
        return td.TAIL_ABOVE_CAP_STEP
    if grid_version == 2:
        # Exact midpoints of the pinned table's cents, the
        # lifecycle/cet.rs selector: the step is the count of
        # consecutive-price sums strictly below 2 * price, so a
        # price exactly on a midpoint takes the lower step. The
        # same CET the maturity tiers would name for this price
        # -- one split a price, never an early-only row.
        prices = [_step_price_cents(p0_cents, i, leverage_class, 2)
                  for i in range(td.GRID_STEPS)]
        step = bisect.bisect_left(
            [a + b for a, b in zip(prices, prices[1:], strict=False)],
            2 * price_cents)
    elif leverage_class == "2x":
        bps = (price_cents * 10_000 + p0_cents // 2) // p0_cents
        step = ((bps - td.RANGE_MIN_BPS) + td.GRID_STEP_BPS // 2) \
            // td.GRID_STEP_BPS
    else:
        n, d = price_cents * 180, p0_cents
        step = min(max((2 * n + d) // (2 * d) - 60, 0), td.GRID_STEPS - 1)
    if step not in trigger_steps(leverage_class, grid_version):
        # Unreachable on either grid at any P0 past 100 cents
        # (the v2 edges are the selector's own image, swept in
        # the council test); a P0 so small the cent rounding
        # collapses steps fails closed here, never invents a CET.
        raise EarlySettlementError(
            f"price {price_cents} is past the trigger but rounds to "
            f"in-band step {step}; refusing to name an outcome the "
            "event never announced")
    return step


def first_passage(announcement, p0_cents, observations):
    """The honest operators' rule, as code: `observations` are
    (hourly_close_time, twap_cents) in order; return the first
    close inside [starts_at, maturity) at or past the trigger as
    {"observed_at", "price_cents", "step"}, or None. Out-of-order
    or duplicated closes refuse -- a first passage judged on a
    shuffled history is not a first passage. Closes at or after
    maturity are the maturity tiers' event, never this one."""
    failures = verify_early_announcement(announcement)
    if failures:
        raise EarlySettlementError(f"unusable announcement: {failures}")
    previous = None
    for observed_at, price in observations:
        _int("observed_at", observed_at, 1)
        _int("price_cents", price, 1)
        if previous is not None and observed_at <= previous:
            raise EarlySettlementError(
                "hourly closes are not strictly increasing")
        previous = observed_at
        if not announcement["starts_at"] <= observed_at \
                < announcement["maturity"]:
            continue
        step = early_step_for_price(
            p0_cents, price, announcement["leverage_class"],
            announcement_grid_version(announcement))
        if step is not None:
            return {"observed_at": observed_at, "price_cents": price,
                    "step": step}
    return None


def early_message(announcement, step, user_sats, hp_sats):
    """32-byte outcome message: domain, vault, step, the class
    price label, both payout rows, and the window -- so a reveal
    can never be replayed as a maturity outcome (different
    domain), another vault, another split, or a re-timed event."""
    grid_version = announcement_grid_version(announcement)
    if step not in trigger_steps(announcement["leverage_class"],
                                 grid_version):
        raise EarlySettlementError(
            f"step {step} is not in the early outcome set "
            f"({announcement['leverage_class']} trigger zone plus "
            "tails); no message exists for it")
    _int("user_sats", user_sats, 0)
    _int("hp_sats", hp_sats, 0)
    hasher = hashlib.sha256()
    hasher.update(EARLY_MESSAGE_DOMAIN)
    hasher.update(bytes.fromhex(announcement["vault_id"]))
    hasher.update(step.to_bytes(4, "big"))
    hasher.update(td.price_bps_for_step(
        step, announcement["leverage_class"],
        grid_version).to_bytes(4, "big"))
    hasher.update(user_sats.to_bytes(8, "big"))
    hasher.update(hp_sats.to_bytes(8, "big"))
    hasher.update(announcement["starts_at"].to_bytes(8, "big"))
    hasher.update(announcement["maturity"].to_bytes(8, "big"))
    return hasher.digest()


def digit_message(announcement, digit, value):
    """One cohort checkpoint digit outcome: event, currency,
    checkpoint, digit index and value. No vault, by construction."""
    _int("digit", digit, 0)
    _int("value", value, 0)
    if digit >= DIGIT_COUNT or value >= DIGIT_BASE:
        raise EarlySettlementError(
            f"digit {digit} value {value} outside base-{DIGIT_BASE} "
            f"x {DIGIT_COUNT}")
    hasher = hashlib.sha256()
    hasher.update(DIGIT_MESSAGE_DOMAIN)
    hasher.update(announcement["event_id"].encode())
    hasher.update(b"\x00")
    hasher.update(announcement["currency"].encode())
    hasher.update(announcement["checkpoint"].to_bytes(8, "big"))
    hasher.update(digit.to_bytes(2, "big"))
    hasher.update(value.to_bytes(2, "big"))
    return hasher.digest()


def bucket_digits(bucket):
    """Base-4 digits of a bucket index, most significant first."""
    _int("bucket", bucket, 0)
    if bucket > cohort.MAX_BUCKET:
        raise EarlySettlementError(
            f"bucket {bucket} past the pinned table; the attested "
            "bucket is clamped before it is decomposed")
    return [(bucket // DIGIT_BASE ** (DIGIT_COUNT - 1 - i)) % DIGIT_BASE
            for i in range(DIGIT_COUNT)]


def _challenge(nonce_hex, oracle_hex, message):
    digest = _tagged_hash(
        "BIP0340/challenge",
        bytes.fromhex(nonce_hex)[1:] + bytes.fromhex(oracle_hex)[1:]
        + message)
    return int.from_bytes(digest, "big") % _N


def _compressed(point):
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    return (prefix + point[0].to_bytes(32, "big")).hex()


def _adaptor_point(nonce_hex, oracle_hex, message):
    nonce = td._parse_even_pubkey(nonce_hex)
    oracle = td._parse_even_pubkey(oracle_hex)
    if nonce is None or oracle is None:
        raise EarlySettlementError("announcement point is not even-y")
    point = frost._point_add(
        nonce, frost._point_mul(
            _challenge(nonce_hex, oracle_hex, message), oracle))
    if point is None:
        raise EarlySettlementError("outcome point is infinity")
    return point


class _Operator:
    """One stress operator's key share plus this event's nonce
    shares ({name: share}); each nonce burns on first use, ever."""

    def __init__(self, key_share, nonce_shares):
        self.identifier = key_share.identifier
        self._key = key_share
        self._nonces = dict(nonce_shares)
        self._burned = set()

    def share(self, name, nonce_hex, oracle_hex, message, signer_ids):
        signer_ids = sorted(set(signer_ids))
        if self.identifier not in signer_ids:
            raise EarlySettlementError("signer set does not include self")
        if len(signer_ids) < THRESHOLD:
            raise EarlySettlementError(
                f"{len(signer_ids)} signers below the stress "
                f"threshold {THRESHOLD}; refusing before the burn")
        if any(not 1 <= i <= PARTICIPANTS for i in signer_ids):
            raise EarlySettlementError("signer id outside participant set")
        if td._even_compressed(self._key.group_pubkey) != oracle_hex \
                or td._even_compressed(
                    self._nonces[name].group_pubkey) != nonce_hex:
            raise EarlySettlementError(
                "shares do not match the announcement's pinned points")
        if name in self._burned:
            raise EarlySettlementError(
                "event nonce share already burned; a second share "
                "under one nonce leaks the key share")
        self._burned.add(name)
        e = _challenge(nonce_hex, oracle_hex, message)
        lam = frost._lagrange_at_zero(signer_ids, self.identifier)
        z = lam * (self._nonces[name]._secret_share
                   + e * self._key._secret_share) % _N
        self._nonces[name]._secret_share = 0
        if z == 0:
            raise EarlySettlementError("attestation share is zero")
        return z


def _aggregate(shares, nonce_hex, oracle_hex, message,
               verification=None):
    """Sum >= threshold shares into the reveal secret, per-share
    verified when verification points are given (identifiable
    abort), and released only if it completes the outcome point
    and verifies as a BIP340 signature under the stress key."""
    signer_ids = sorted(shares)
    if len(signer_ids) < THRESHOLD:
        raise EarlySettlementError(
            f"{len(signer_ids)} shares below the stress threshold "
            f"{THRESHOLD}")
    e = _challenge(nonce_hex, oracle_hex, message)
    if verification is not None:
        for i in signer_ids:
            key_point, nonce_point = verification[i]
            lam = frost._lagrange_at_zero(signer_ids, i)
            expect = frost._point_mul(
                lam, frost._point_add(
                    nonce_point, frost._point_mul(e, key_point)))
            if not isinstance(shares[i], int) \
                    or not 1 <= shares[i] <= _N - 1 \
                    or frost._point_mul(shares[i]) != expect:
                raise EarlySettlementError(
                    f"attestation share from signer {i} does not "
                    "verify; identifiable abort, nothing aggregated")
    s = sum(shares.values()) % _N
    if s == 0:
        raise EarlySettlementError("aggregate secret is zero")
    secret_hex = s.to_bytes(32, "big").hex()
    if not _verify_secret(secret_hex, nonce_hex, oracle_hex, message):
        raise EarlySettlementError(
            "aggregate does not complete this outcome's adaptor "
            "point; refusing to release it")
    return secret_hex


def _verify_secret(secret_hex, nonce_hex, oracle_hex, message):
    try:
        s = int.from_bytes(bytes.fromhex(secret_hex), "big")
    except (ValueError, TypeError):
        return False
    if not 1 <= s <= _N - 1 or secret_hex != s.to_bytes(32, "big").hex():
        return False
    if _compressed(frost._point_mul(s)) != _compressed(
            _adaptor_point(nonce_hex, oracle_hex, message)):
        return False
    return schnorr_verify(bytes.fromhex(oracle_hex)[1:], message,
                          bytes.fromhex(nonce_hex)[1:]
                          + bytes.fromhex(secret_hex))


def _sign_announcement(event, signer_ids, pinned_hexes, verify):
    """FROST-sign an announcement with fresh signing nonces (never
    an event nonce), per-share verified, R distinct from every
    pinned point -- the threshold_dlc.py discipline, for the two
    announcement shapes here."""
    failures = verify(event.announcement)
    if failures:
        raise EarlySettlementError(f"unusable announcement: {failures}")
    if any(op._burned for op in event.operators.values()):
        raise EarlySettlementError(
            "an operator already attested; announcement signing is "
            "closed for this event")
    signer_ids = sorted(set(signer_ids))
    if len(signer_ids) < THRESHOLD or any(
            i not in event.operators for i in signer_ids):
        raise EarlySettlementError(
            "signer set is below threshold or outside the operators")
    message = SIGNING_DOMAIN + json.dumps(
        event.announcement, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode()
    sessions = {i: frost.SigningSession(event.operators[i]._key)
                for i in signer_ids}
    commitments = {i: s.commitment for i, s in sessions.items()}
    shares = {i: s.sign_share(message, commitments)
              for i, s in sessions.items()}
    group = event.operators[signer_ids[0]]._key.group_pubkey
    for i in signer_ids:
        if not frost.verify_signature_share(
                i, shares[i], message, commitments,
                event.operators[i]._key.verification_share, group):
            raise EarlySettlementError(
                f"announcement share from signer {i} does not verify")
    signature = frost.aggregate(message, commitments, shares, group)
    if signature[:32] in {bytes.fromhex(h)[1:] for h in pinned_hexes}:
        raise EarlySettlementError(
            "announcement signature R collides with a pinned point; "
            "refusing to release it")
    return {"announcement": event.announcement,
            "announcement_signature": signature.hex()}


def _verify_signed(signed, verify, pinned):
    if not isinstance(signed, dict) or set(signed) != {
            "announcement", "announcement_signature"}:
        return ["signed announcement is not the writer's wrapper"]
    announcement = signed["announcement"]
    failures = verify(announcement)
    signature_hex = signed["announcement_signature"]
    try:
        signature = bytes.fromhex(signature_hex) \
            if isinstance(signature_hex, str) else b""
    except ValueError:
        signature = b""
    if len(signature) != 64 or signature.hex() != signature_hex:
        return failures + ["announcement_signature is not canonical "
                           "64-byte hex"]
    if failures:
        return failures
    if signature[:32] in {bytes.fromhex(h)[1:]
                          for h in pinned(announcement)}:
        failures.append("announcement signature R equals a pinned point")
    message = SIGNING_DOMAIN + json.dumps(
        announcement, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode()
    if not schnorr_verify(bytes.fromhex(announcement["oracle_pubkey"])[1:],
                          hashlib.sha256(message).digest(), signature):
        failures.append("announcement signature does not verify under "
                        "the stress key")
    return failures


def _common_failures(ann, fields, kind):
    if not isinstance(ann, dict):
        return ["announcement is not an object"]
    failures = []
    if set(ann) != fields:
        failures.append(f"fields {sorted(ann)} are not the writer's")
    if ann.get("version") != 1 or isinstance(ann.get("version"), bool):
        failures.append("version is not 1")
    if ann.get("kind") != kind:
        failures.append(f"kind is not {kind}")
    if ann.get("tier") != "stress" or ann.get("threshold") != THRESHOLD \
            or ann.get("participants") != PARTICIPANTS:
        failures.append("early settlement is stress-tier 6-of-7 only; "
                        "a normal-tier early event would let five "
                        "operators settle a vault mid-life")
    if ann.get("currency") not in cohort.CURRENCIES:
        failures.append("currency is not USD/EUR/BRL")
    if td._parse_even_pubkey(ann.get("oracle_pubkey", "")) is None:
        failures.append("oracle_pubkey is not an even-y point")
    return failures


def announcement_grid_version(ann):
    """2 iff the announcement carries a "grid" field, else the
    legacy 1. Presence only: verify_early_announcement is what
    judges the field's exact descriptor, and every caller here
    verifies before pricing a step."""
    return 2 if isinstance(ann, dict) and "grid" in ann else 1


def verify_early_announcement(ann):
    fields = EARLY_ANNOUNCEMENT_FIELDS
    if isinstance(ann, dict) and "grid" in ann:
        fields = fields | {"grid"}
    failures = _common_failures(
        ann, fields, "sfd_early_settlement_announcement")
    if not isinstance(ann, dict):
        return failures
    if not isinstance(ann.get("event_id"), str) or not ann.get("event_id"):
        failures.append("event_id is not a non-empty string")
    vault_id = ann.get("vault_id")
    try:
        raw = bytes.fromhex(vault_id) if isinstance(vault_id, str) else b""
    except ValueError:
        raw = b""
    if len(raw) != 32 or raw.hex() != vault_id:
        failures.append("vault_id is not canonical 32-byte hex")
    if ann.get("leverage_class") not in _LEVERAGE_CLASSES:
        failures.append("leverage_class is not 2x/1.5x")
    elif "grid" in ann:
        descriptor = td.GRIDS_V2[ann["leverage_class"]]
        if ann["grid"] != descriptor or any(
                type(ann["grid"].get(key)) is not type(value)
                for key, value in descriptor.items()):
            failures.append(
                "grid is not this class's exact v2 descriptor "
                "(version plus pinned table hash); a v1, swapped "
                "or hybrid grid is a different event, and the "
                "legacy v1 event carries no grid field at all")
    if ann.get("trigger_bps") != TRIGGER_BPS \
            or ann.get("evaluation") != EVALUATION:
        failures.append("trigger/evaluation are not the decided rule")
    times = [ann.get(f) for f in ("announced_at", "starts_at", "maturity")]
    if any(not isinstance(t, int) or isinstance(t, bool) or t <= 0
           for t in times):
        failures.append("announced_at/starts_at/maturity are not "
                        "positive integers")
    elif not times[0] < times[1] < times[2] \
            or times[1] < 500_000_000:
        failures.append("starts_at must be a timestamp locktime before "
                        "maturity, announced before it starts")
    if td._parse_even_pubkey(ann.get("nonce_pubkey", "")) is None:
        failures.append("nonce_pubkey is not an even-y point")
    elif ann.get("nonce_pubkey") == ann.get("oracle_pubkey"):
        failures.append("event nonce equals stress key")
    return failures


class EarlyThresholdEvent:
    """One vault's first-passage stress event: the long-term stress
    key shares (passed in, or a fresh DKG for a standalone test)
    plus one fresh event-nonce DKG. Distinct from both maturity
    nonces -- the caller pinning the set must refuse a nonce equal
    to a maturity nonce, as verify_oracle_set does for its pair;
    `refuse_nonce_hexes` makes that check here, at construction."""

    def __init__(self, *, event_id, vault_id_hex, currency, starts_at,
                 maturity, leverage_class="2x", now=None,
                 key_shares=None, refuse_nonce_hexes=(),
                 grid_version=1):
        key_shares = key_shares or frost.dkg(THRESHOLD, PARTICIPANTS)
        nonce_shares = frost.dkg(THRESHOLD, PARTICIPANTS)
        self.operators = {
            i: _Operator(key_shares[i], {"early": nonce_shares[i]})
            for i in key_shares}
        self._verification = {
            i: (key_shares[i].verification_share,
                nonce_shares[i].verification_share) for i in key_shares}
        self.announcement = {
            "version": 1, "kind": "sfd_early_settlement_announcement",
            "tier": "stress", "threshold": THRESHOLD,
            "participants": PARTICIPANTS, "event_id": event_id,
            "vault_id": vault_id_hex, "currency": currency,
            "leverage_class": leverage_class, "starts_at": starts_at,
            "maturity": maturity,
            "announced_at": int(time.time()) if now is None else now,
            "oracle_pubkey": td._even_compressed(
                key_shares[1].group_pubkey),
            "nonce_pubkey": td._even_compressed(
                nonce_shares[1].group_pubkey),
            "trigger_bps": TRIGGER_BPS, "evaluation": EVALUATION,
        }
        if _require_grid(grid_version) == 2:
            if leverage_class not in _LEVERAGE_CLASSES:
                raise EarlySettlementError(
                    f"unknown leverage class {leverage_class!r}")
            self.announcement["grid"] = dict(
                td.GRIDS_V2[leverage_class])
        failures = verify_early_announcement(self.announcement)
        if self.announcement["nonce_pubkey"] in set(refuse_nonce_hexes):
            failures.append("early nonce equals a maturity nonce; one "
                            "reveal would burn or leak the other event")
        if failures:
            raise EarlySettlementError(f"early event unusable: {failures}")

    def sign_announcement(self, signer_ids):
        signed = _sign_announcement(
            self, signer_ids,
            [self.announcement["oracle_pubkey"],
             self.announcement["nonce_pubkey"]],
            verify_early_announcement)
        failures = verify_signed_early_announcement(signed)
        if failures:
            raise EarlySettlementError(f"signed announcement: {failures}")
        return signed

    def attestation_share(self, identifier, *, step, user_sats, hp_sats,
                          signer_ids):
        ann = self.announcement
        return self.operators[identifier].share(
            "early", ann["nonce_pubkey"], ann["oracle_pubkey"],
            early_message(ann, step, user_sats, hp_sats), signer_ids)

    def aggregate(self, shares, *, step, user_sats, hp_sats):
        ann = self.announcement
        return _aggregate(
            shares, ann["nonce_pubkey"], ann["oracle_pubkey"],
            early_message(ann, step, user_sats, hp_sats),
            self._verification)


def verify_signed_early_announcement(signed):
    return _verify_signed(
        signed, verify_early_announcement,
        lambda a: [a["oracle_pubkey"], a["nonce_pubkey"]])


def early_adaptor_point(announcement, *, step, user_sats, hp_sats):
    failures = verify_early_announcement(announcement)
    if failures:
        raise EarlySettlementError(f"unusable announcement: {failures}")
    return _compressed(_adaptor_point(
        announcement["nonce_pubkey"], announcement["oracle_pubkey"],
        early_message(announcement, step, user_sats, hp_sats)))


def verify_early_attestation(announcement, secret_hex, *, step,
                             user_sats, hp_sats):
    return _verify_secret(
        secret_hex, announcement["nonce_pubkey"],
        announcement["oracle_pubkey"],
        early_message(announcement, step, user_sats, hp_sats))


# --- Cohort checkpoints -------------------------------------------

def checkpoint_event_id(currency, checkpoint):
    return f"sfd-cohort-early-{currency}-{checkpoint}"


def checkpoints_for_vault(funded_at, maturity):
    """The standing six-hourly checkpoints a vault signs: strictly
    after one TWAP hour from funding, strictly before maturity
    (the maturity event owns maturity). Pure calendar, known
    before any vault exists."""
    _int("funded_at", funded_at, 1)
    _int("maturity", maturity, 1)
    first = (funded_at + 3_600) // CHECKPOINT_SECONDS + 1
    times = []
    t = first * CHECKPOINT_SECONDS
    while t < maturity:
        if t > funded_at + 3_600:
            times.append(t)
        t += CHECKPOINT_SECONDS
    return times


def verify_checkpoint_announcement(ann):
    failures = _common_failures(
        ann, CHECKPOINT_ANNOUNCEMENT_FIELDS,
        "sfd_cohort_early_checkpoint")
    if not isinstance(ann, dict):
        return failures
    checkpoint = ann.get("checkpoint")
    if not isinstance(checkpoint, int) or isinstance(checkpoint, bool) \
            or checkpoint < 500_000_000 \
            or checkpoint % CHECKPOINT_SECONDS:
        failures.append("checkpoint is not a six-hourly UTC timestamp")
    elif ann.get("event_id") != checkpoint_event_id(
            ann.get("currency"), checkpoint):
        failures.append("event_id is not derived from currency and "
                        "checkpoint")
    announced = ann.get("announced_at")
    if not isinstance(announced, int) or isinstance(announced, bool) \
            or announced <= 0 or (isinstance(checkpoint, int)
                                  and announced >= checkpoint):
        failures.append("announced_at is not before the checkpoint")
    if ann.get("digit_base") != DIGIT_BASE \
            or ann.get("digit_count") != DIGIT_COUNT \
            or ann.get("bucket_max") != cohort.MAX_BUCKET:
        failures.append("digit shape is not the decided base-4 x 7 "
                        "over the pinned table")
    nonces = ann.get("nonce_pubkeys")
    if not isinstance(nonces, list) or len(nonces) != DIGIT_COUNT \
            or any(td._parse_even_pubkey(n or "") is None for n in nonces) \
            or len(set(nonces)) != DIGIT_COUNT \
            or ann.get("oracle_pubkey") in (nonces or []):
        failures.append("nonce_pubkeys are not seven distinct even-y "
                        "points apart from the stress key")
    return failures


class CohortCheckpointEvent:
    """One six-hourly stress checkpoint: seven digit nonce DKGs
    under the stress key, attesting the checkpoint bucket
    unconditionally. No vault id can ride in the announcement --
    the exact field set refuses it."""

    def __init__(self, *, currency, checkpoint, now=None,
                 key_shares=None):
        key_shares = key_shares or frost.dkg(THRESHOLD, PARTICIPANTS)
        digit_shares = [frost.dkg(THRESHOLD, PARTICIPANTS)
                        for _ in range(DIGIT_COUNT)]
        self.operators = {
            i: _Operator(key_shares[i],
                         {d: digit_shares[d][i]
                          for d in range(DIGIT_COUNT)})
            for i in key_shares}
        self._verification = [
            {i: (key_shares[i].verification_share,
                 digit_shares[d][i].verification_share)
             for i in key_shares} for d in range(DIGIT_COUNT)]
        self.announcement = {
            "version": 1, "kind": "sfd_cohort_early_checkpoint",
            "tier": "stress", "threshold": THRESHOLD,
            "participants": PARTICIPANTS,
            "event_id": checkpoint_event_id(currency, checkpoint),
            "currency": currency, "checkpoint": checkpoint,
            "announced_at": int(time.time()) if now is None else now,
            "oracle_pubkey": td._even_compressed(
                key_shares[1].group_pubkey),
            "nonce_pubkeys": [td._even_compressed(s[1].group_pubkey)
                              for s in digit_shares],
            "digit_base": DIGIT_BASE, "digit_count": DIGIT_COUNT,
            "bucket_max": cohort.MAX_BUCKET,
        }
        failures = verify_checkpoint_announcement(self.announcement)
        if failures:
            raise EarlySettlementError(f"checkpoint unusable: {failures}")

    def sign_announcement(self, signer_ids):
        signed = _sign_announcement(
            self, signer_ids,
            [self.announcement["oracle_pubkey"]]
            + self.announcement["nonce_pubkeys"],
            verify_checkpoint_announcement)
        failures = verify_signed_checkpoint_announcement(signed)
        if failures:
            raise EarlySettlementError(f"signed announcement: {failures}")
        return signed

    def attest_bucket(self, bucket, signer_ids):
        """The unconditional public reveal: one aggregated secret a
        digit, per-share verified. A second attestation refuses at
        the first burned digit share."""
        ann = self.announcement
        secrets = []
        for digit, value in enumerate(bucket_digits(bucket)):
            message = digit_message(ann, digit, value)
            shares = {i: self.operators[i].share(
                digit, ann["nonce_pubkeys"][digit],
                ann["oracle_pubkey"], message, signer_ids)
                for i in signer_ids}
            secrets.append(_aggregate(
                shares, ann["nonce_pubkeys"][digit],
                ann["oracle_pubkey"], message,
                self._verification[digit]))
        return {"event_id": ann["event_id"], "bucket": bucket,
                "digit_secrets": secrets}


def verify_signed_checkpoint_announcement(signed):
    return _verify_signed(
        signed, verify_checkpoint_announcement,
        lambda a: [a["oracle_pubkey"]] + a["nonce_pubkeys"])


def verify_checkpoint_reveal(announcement, reveal):
    """Failure strings; empty = the reveal attests exactly its
    bucket under this checkpoint's pinned digit nonces."""
    failures = verify_checkpoint_announcement(announcement)
    if failures:
        return failures
    if not isinstance(reveal, dict) or set(reveal) != {
            "event_id", "bucket", "digit_secrets"} \
            or reveal.get("event_id") != announcement["event_id"]:
        return ["reveal is not this checkpoint's writer shape"]
    try:
        digits = bucket_digits(reveal["bucket"])
    except EarlySettlementError as exc:
        return [str(exc)]
    secrets = reveal["digit_secrets"]
    if not isinstance(secrets, list) or len(secrets) != DIGIT_COUNT:
        return ["digit_secrets are not seven secrets"]
    for digit, (value, secret) in enumerate(zip(digits, secrets, strict=True)):
        if not _verify_secret(
                secret, announcement["nonce_pubkeys"][digit],
                announcement["oracle_pubkey"],
                digit_message(announcement, digit, value)):
            failures.append(f"digit {digit} secret does not attest "
                            f"value {value}")
    return failures


def _prefix_cover(lo, hi):
    """Dyadic (base-4) prefix cover of [lo, hi]: rows of
    (fixed_digits, interval_lo, interval_hi), disjoint and exact."""
    rows = []

    def rec(prefix, depth):
        size = DIGIT_BASE ** (DIGIT_COUNT - depth)
        start, end = prefix * size, prefix * size + size - 1
        if end < lo or start > hi:
            return
        if lo <= start and end <= hi or depth == DIGIT_COUNT:
            digits = [(i, (prefix // DIGIT_BASE ** (depth - 1 - i))
                       % DIGIT_BASE) for i in range(depth)]
            rows.append((digits, start, end))
            return
        for d in range(DIGIT_BASE):
            rec(prefix * DIGIT_BASE + d, depth + 1)

    if lo <= hi:
        rec(0, 0)
    return rows


def _band_buckets(p0_cents, leverage_class):
    """(first, last) bucket whose representative is in the class
    band, found by walking from the price seed, never by
    enumerating the table."""
    divisor = cohort.FLOOR_DIVISOR[leverage_class]
    lo = cohort.bucket_for_price(max(1, p0_cents // divisor))
    while lo > 0 and cohort.in_band(
            cohort.bucket_representative_cents(lo - 1), p0_cents,
            leverage_class):
        lo -= 1
    while not cohort.in_band(cohort.bucket_representative_cents(lo),
                             p0_cents, leverage_class):
        lo += 1
    hi = cohort.bucket_for_price(cohort.CAP_MULTIPLE * p0_cents)
    while hi < cohort.MAX_BUCKET and cohort.in_band(
            cohort.bucket_representative_cents(hi + 1), p0_cents,
            leverage_class):
        hi += 1
    while not cohort.in_band(cohort.bucket_representative_cents(hi),
                             p0_cents, leverage_class):
        hi -= 1
    return lo, hi


def cohort_early_plan(announcement, p0_cents, mint_cents,
                      leverage_class="2x"):
    """Every early CET a cohort vault pre-signs against one
    checkpoint: in-band trigger buckets finely (the maturity
    split at the representative, so one price never settles two
    ways), the below-floor and above-cap tails as digit prefixes
    at the clamped split, and NOTHING in the trigger band -- an
    in-band reveal completes no CET, which is the whole design.
    The trigger test reads the bucket representative, the price
    the CET pays at; the half-bucket fuzz at the edge is the same
    25 bp the maturity grid already carries, declared."""
    failures = verify_checkpoint_announcement(announcement)
    if failures:
        raise EarlySettlementError(f"unusable announcement: {failures}")
    terms = cohort.class_terms(p0_cents, mint_cents, leverage_class)
    total = terms["total_sats"]
    if cohort.bucket_representative_cents(cohort.MAX_BUCKET) \
            <= cohort.CAP_MULTIPLE * p0_cents:
        raise EarlySettlementError(
            "vault cap reaches past the pinned cohort table")
    lo, hi = _band_buckets(p0_cents, leverage_class)
    points = {}

    def adaptor(digits):
        total_point = None
        for digit, value in digits:
            if (digit, value) not in points:
                points[(digit, value)] = _adaptor_point(
                    announcement["nonce_pubkeys"][digit],
                    announcement["oracle_pubkey"],
                    digit_message(announcement, digit, value))
            total_point = frost._point_add(
                total_point, points[(digit, value)])
        if total_point is None:
            raise EarlySettlementError("outcome point is infinity")
        return _compressed(total_point)

    rows = []
    cap_split = cohort.settle_sats(
        total, mint_cents, cohort.CAP_MULTIPLE * p0_cents)
    for digits, a, b in _prefix_cover(0, lo - 1):
        rows.append({"kind": "below_floor", "bucket_lo": a,
                     "bucket_hi": b, "digits": digits,
                     "price_cents": cohort.bucket_representative_cents(lo),
                     "user_sats": total, "hp_sats": 0})
    for k in range(lo, hi + 1):
        rep = cohort.bucket_representative_cents(k)
        if not (rep * 10_000 <= p0_cents * (10_000 - TRIGGER_BPS)
                or rep * 10_000 >= p0_cents * (10_000 + TRIGGER_BPS)):
            continue
        user, hp = cohort.clamped_settle_sats(total, mint_cents, rep,
                                              p0_cents)
        rows.append({"kind": "bucket", "bucket_lo": k, "bucket_hi": k,
                     "digits": list(enumerate(bucket_digits(k))),
                     "price_cents": rep, "user_sats": user,
                     "hp_sats": hp})
    for digits, a, b in _prefix_cover(
            hi + 1, DIGIT_BASE ** DIGIT_COUNT - 1):
        rows.append({"kind": "above_cap", "bucket_lo": a,
                     "bucket_hi": b, "digits": digits,
                     "price_cents": cohort.bucket_representative_cents(hi),
                     "user_sats": cap_split[0], "hp_sats": cap_split[1]})
    for row in rows:
        assert row["user_sats"] + row["hp_sats"] == total
        row["locktime"] = announcement["checkpoint"]
        row["adaptor_point"] = adaptor(row["digits"])
    return rows


def completion_secret(row, reveal):
    """The adaptor secret a public checkpoint reveal gives one
    plan row -- the sum of its digit secrets -- or None when the
    attested bucket is not this row's. Either party alone can run
    this; no counterparty signature exists in the path."""
    digits = bucket_digits(reveal["bucket"])
    if any(digits[d] != v for d, v in row["digits"]):
        return None
    s = sum(int.from_bytes(bytes.fromhex(reveal["digit_secrets"][d]),
                           "big") for d, _ in row["digits"]) % _N
    if s == 0 or _compressed(frost._point_mul(s)) != row["adaptor_point"]:
        raise EarlySettlementError(
            "digit secrets do not complete this row's adaptor point; "
            "the reveal was not verified first")
    return s.to_bytes(32, "big").hex()
