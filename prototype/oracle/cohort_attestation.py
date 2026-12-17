# Vault-agnostic cohort attestation (slice A15, audit C6/M4).
#
# The leak this closes at the message layer: dlc.py binds the
# vault id into every outcome message, so the oracle announces
# one event per vault, knows exactly which vault it is attesting,
# and can censor that vault selectively. Here the oracle instead
# announces ONE event per (currency, maturity) cohort on a
# standing schedule, and attests one public fact: which global
# geometric price bucket the settlement price fell into. The
# announcement carries no vault id (the verifier refuses the
# field outright), the outcome message names only the event and
# the bucket, and every vault in the cohort -- any entry price,
# any notional, any parties -- pre-signs its own CETs under the
# same per-bucket adaptor points. One revealed secret settles
# the whole cohort; refusing to attest censors everyone in the
# cohort visibly or no one, never one vault quietly.
#
# Why enumerated buckets and not dlcspecs digit decomposition:
# measured in scripts/a15_digit_vs_cohort.py and decided in
# DECISIONS.md section 33. Digit decomposition of the absolute
# price compresses arbitrary payout curves, but SFD's payout is
# already a fixed grid: reproducing the 301-step vault costs
# 2,932 CETs per tier in whole dollars (4,349 in cents) because
# every step interval needs a dyadic prefix cover, plus one
# nonce DKG per digit per tier. Decomposing the bucket index
# instead keeps the CET count but still needs 13 nonce DKGs and
# 13 one-shot burns per tier where enumeration needs one of
# each, for the identical settlement. Enumeration wins for this
# design; digit decomposition would win for an oracle serving
# arbitrary third-party curves, which this is not.
#
# The bucket grid: bucket k covers settlement prices in
# [(201/200)^k, (201/200)^(k+1)) cents of the vault currency --
# a global 50 bp geometric grid anchored at one cent, the same
# for every vault and known before any vault exists. A bucket
# settles at its midpoint representative, (401/400) of its lower
# boundary, so the attested price is within about 0.25% of the
# true price everywhere (the per-vault arithmetic grid is within
# 0.5% at its floor and 0.125% at its cap). A vault pre-signs
# only the buckets whose representative lies in its class band
# of its entry price -- [0.5x, 2.0x] at 2x, about 278 CETs per
# tier against 301, and [P0/3, 2.0x] at 1.5x (slices B10/A15:
# HP 2C, total 3C, about 359-360 CETs, measured in the tests) --
# and -- since the cohort-tail council of 2026-12-17
# (docs/cohort-tail-council.md) -- every other bucket of the
# pinned table too, at the clamped split: below the floor the
# whole total to the user, above the cap the cap split. The
# band-only plan this replaces left an attested bucket outside
# the band completing nothing, so the refund returned each side
# its own collateral: half the 2x vault (two thirds at 1.5x)
# riding on one bucket edge, a bribe worth the whole
# counterparty share, in exactly the crash the vault exists
# for. The council counted window-plus-aggregated-tails, a
# coarse second event, digit decomposition and an extended
# band against full enumeration with measured MuSig2 costs and
# chose enumeration for v1.0: no new nonce, no reference price
# a cohort can refuse in a volatile week, no second event to
# reconcile, at 5,501 CETs a tier and about 19 CPU-seconds a
# party a roll on the reference machine, with the coarse event
# pre-designed as the successor if device or provider cost is
# ever measured biting. The attested bucket is clamped to the
# table (0..5500, one cent to 821,152,920,986 cents), so no
# price can name a bucket no vault signed. The band test is
# still on the REPRESENTATIVE: a bucket a hair outside the
# floor now settles at the clamp, one grid step from its
# neighbour, instead of falling off the refund cliff.
#
# Honest limits, stated not hidden:
# - Cohorts standardize maturity: a vault must mature at an
#   announced cohort time for its currency. Arbitrary per-vault
#   maturities are what the per-vault event bought, and the
#   price of privacy is giving them up (schedule decided in
#   section 33: daily, 00:00 UTC, 8-day lead, 14-day agenda).
# - This is the single-oracle core plus the 32-byte outcome
#   message. The threshold tiers and schedule are wired in
#   threshold_cohort.py, the Rust grid in cohort.rs, driver
#   cohort choice pinning cohort_set_id (cohort_driver.py) and
#   per-operator transport (cohort_transport.py); the Rust
#   transaction layer and a regtest cohort spend are their own
#   A15 sub-items, judged where they live.
# - On-chain funding transactions stay visible and timing
#   correlation stays possible. What dies is the oracle's
#   knowledge of, and selective power over, individual vaults.
# - Bucket boundaries are exact rationals (fractions.Fraction);
#   Rust pins the representative table (cohort.rs), selection
#   for a price stays oracle-side.
#
# Signet/test only. No mainnet keys, no real funds.

import fcntl
import functools
import hashlib
import json
import math
import os
import stat
import tempfile
import time
from fractions import Fraction

try:  # package import or flat script import, as dlc.py
    from . import bip340, dlc
    from .bip340 import schnorr_sign, schnorr_verify
except ImportError:
    import bip340
    import dlc
    from bip340 import schnorr_sign, schnorr_verify

ANNOUNCEMENT_VERSION = 1
BUCKET_RATIO = Fraction(201, 200)      # 50 bp geometric step
BUCKET_MIDPOINT = Fraction(401, 400)   # representative: +25 bp
BUCKET_BPS = 50
SATS_PER_BTC = 100_000_000
CURRENCIES = ("USD", "EUR", "BRL")
MESSAGE_DOMAIN = b"sfd-cohort-bucket-v1\x00"
# DECISIONS.md sections 21/33 classes, the same table lifecycle.py
# and terms.rs pin: user side C = floor(M * 1e8 / P0) in both;
# 2x locks HP C (total 2C, floor P0/2), 1.5x locks HP 2C (total
# 3C, floor P0/3). The cap is 2.0x in both. A floor is kept as
# its exact divisor, never a rounded bps label: 3 * rep >= P0 is
# the 1.5x test, so no cent of rounding moves the band.
LEVERAGE_CLASSES = ("2x", "1.5x")
HP_LOCK_MULTIPLE = {"2x": 1, "1.5x": 2}
FLOOR_DIVISOR = {"2x": 2, "1.5x": 3}
CAP_MULTIPLE = 2
# The pinned table of cohort.rs, buckets 0..=5500: every cohort
# vault signs all of it, and the attested bucket is clamped to
# it, so the table edge aggregates only prices past one cent /
# 821,152,920,986 cents, at the clamped split.
MAX_BUCKET = 5500

ANNOUNCEMENT_FIELDS = {
    "version", "kind", "event_id", "currency", "maturity",
    "announced_at", "oracle_pubkey", "nonce_pubkey", "grid",
    "signature",
}
GRID_DESCRIPTOR = {"bucket_bps": BUCKET_BPS, "base_cents": 1,
                   "midpoint_bps": 25}


class CohortError(ValueError):
    pass


def _require_int(name, value, minimum=None):
    if not isinstance(value, int) or isinstance(value, bool):
        raise CohortError(f"{name} {value!r} is not an integer")
    if minimum is not None and value < minimum:
        raise CohortError(f"{name} {value} is below {minimum}")
    return value


# --- Bucket grid (exact rationals, no float in any decision) ----

def bucket_boundary(bucket):
    """Lower boundary of bucket k, in cents, as an exact Fraction."""
    _require_int("bucket", bucket, 0)
    return BUCKET_RATIO ** bucket


def bucket_for_price(price_cents):
    """The bucket a settlement price falls into.

    A float logarithm only seeds the search; exact rational
    comparisons decide, so a price one cent either side of a
    boundary never depends on float rounding."""
    _require_int("price_cents", price_cents, 1)
    k = max(0, int(math.log(price_cents) / math.log(1.005)))
    while bucket_boundary(k + 1) <= price_cents:
        k += 1
    while k > 0 and bucket_boundary(k) > price_cents:
        k -= 1
    return k


def attested_bucket_for_price(price_cents):
    """The bucket an oracle attests for a price: the grid bucket
    clamped to the pinned table. A price past the table top
    attests MAX_BUCKET -- the aggregated upper tail of the
    event -- never a bucket no vault could have signed."""
    return min(MAX_BUCKET, bucket_for_price(price_cents))


@functools.lru_cache(maxsize=None)
def bucket_representative_cents(bucket):
    """Midpoint price a bucket settles at, round-half-up cents."""
    exact = bucket_boundary(bucket) * BUCKET_MIDPOINT
    return max(1, (2 * exact.numerator + exact.denominator)
               // (2 * exact.denominator))


def bucket_message(event_id, currency, maturity, bucket):
    """The 32-byte outcome message: event and bucket, no vault.

    Domain-separated from the per-vault CET message (a bare
    SHA-256 of vault id and payouts) and from announcement
    signatures, so no reveal can be replayed across protocols."""
    if currency not in CURRENCIES:
        raise CohortError(f"unknown currency {currency!r}")
    _require_int("maturity", maturity, 1)
    _require_int("bucket", bucket, 0)
    if bucket > MAX_BUCKET:
        raise CohortError(
            f"bucket {bucket} is past the pinned table "
            f"(0..{MAX_BUCKET}); the attested bucket is clamped "
            "to the table, so no message names it")
    hasher = hashlib.sha256()
    hasher.update(MESSAGE_DOMAIN)
    hasher.update(event_id.encode())
    hasher.update(b"\x00")
    hasher.update(currency.encode())
    hasher.update(maturity.to_bytes(8, "big"))
    hasher.update(bucket.to_bytes(4, "big"))
    return hasher.digest()


# --- Vault side: which buckets to pre-sign, and at what split ----

def settle_sats(total_sats, mint_cents, price_cents):
    """Round-half-up user share clamped to the vault total --
    the same split as cet.rs settle_sats / lifecycle.py."""
    _require_int("total_sats", total_sats, 0)
    _require_int("mint_cents", mint_cents, 1)
    _require_int("price_cents", price_cents, 1)
    num = mint_cents * SATS_PER_BTC
    user = min((2 * num + price_cents) // (2 * price_cents),
               total_sats)
    return user, total_sats - user


def require_leverage_class(leverage_class):
    if leverage_class not in LEVERAGE_CLASSES:
        raise CohortError(
            f"unknown leverage class {leverage_class!r}; the "
            f"decided classes are {LEVERAGE_CLASSES}")
    return leverage_class


def class_terms(p0_cents, mint_cents, leverage_class="2x"):
    """The class economics a cohort plan must be built on.

    C = floor(M * 1e8 / P0) (terms.rs / lifecycle.py), HP the
    class multiple of C, total their sum. Derived, never caller
    asserted: a 1.5x band over a 2C total would pre-sign the
    cushion rows with money that was never locked."""
    _require_int("p0_cents", p0_cents, 1)
    _require_int("mint_cents", mint_cents, 1)
    require_leverage_class(leverage_class)
    user = mint_cents * SATS_PER_BTC // p0_cents
    if user == 0:
        raise CohortError("collateral rounds to 0 sats; mint too "
                          "small for a cohort vault")
    hp = HP_LOCK_MULTIPLE[leverage_class] * user
    return {"leverage_class": leverage_class,
            "user_collateral_sats": user,
            "hp_collateral_sats": hp,
            "total_sats": user + hp,
            "floor_divisor": FLOOR_DIVISOR[leverage_class],
            "cap_multiple": CAP_MULTIPLE}


def in_band(representative_cents, p0_cents, leverage_class="2x"):
    """Exact-integer band test: P0/divisor <= rep <= 2*P0."""
    require_leverage_class(leverage_class)
    return (FLOOR_DIVISOR[leverage_class] * representative_cents
            >= p0_cents
            and representative_cents <= CAP_MULTIPLE * p0_cents)


def clamped_settle_sats(total_sats, mint_cents, representative_cents,
                        p0_cents):
    """The split one cohort CET pays: settle_sats at the
    representative, which already clamps below the floor to the
    whole total, and the cap split above 2*P0 -- the same clamp
    the per-vault tail outcomes pay, so the two paths never
    settle one crash two ways. Continuous at both edges to
    within one grid step; the refund is no longer a settlement
    outcome, only the silent-oracle exit."""
    if representative_cents > CAP_MULTIPLE * p0_cents:
        return settle_sats(total_sats, mint_cents, CAP_MULTIPLE * p0_cents)
    return settle_sats(total_sats, mint_cents, representative_cents)


def vault_cet_plan(p0_cents, mint_cents, total_sats,
                   leverage_class="2x"):
    """Every CET a vault pre-signs against a cohort event.

    All MAX_BUCKET+1 buckets of the pinned table, in order: the
    class band at its representatives exactly as before, the
    tails at the clamped split (docs/cohort-tail-council.md).
    The count no longer moves with entry price or class; the
    splits do. The plan is a pure function of the vault's own
    terms -- the oracle never sees it, which is the point. A
    vault whose cap reaches past the table refuses, as cohort.rs
    does, rather than signing a cap the grid cannot name.
    `total_sats` stays a parameter because the original 2x
    callers pass it; cohort_plan_for_terms is the path that
    derives it from the class, and verify_vault_cet_plan refuses
    a plan whose total is not the class total."""
    _require_int("p0_cents", p0_cents, 1)
    _require_int("mint_cents", mint_cents, 1)
    _require_int("total_sats", total_sats, 0)
    require_leverage_class(leverage_class)
    if bucket_representative_cents(MAX_BUCKET) <= CAP_MULTIPLE * p0_cents:
        raise CohortError(
            "vault cap reaches past the pinned cohort table; "
            "refusing rather than signing a cap the grid cannot name")
    plan = []
    for k in range(MAX_BUCKET + 1):
        rep = bucket_representative_cents(k)
        user, hp = clamped_settle_sats(total_sats, mint_cents, rep,
                                       p0_cents)
        assert user + hp == total_sats
        plan.append({"bucket": k, "price_cents": rep,
                     "user_sats": user, "hp_sats": hp})
    return plan


def cohort_plan_for_terms(p0_cents, mint_cents,
                          leverage_class="2x"):
    """(class terms, plan) with the total derived, not asserted."""
    terms = class_terms(p0_cents, mint_cents, leverage_class)
    plan = vault_cet_plan(p0_cents, mint_cents, terms["total_sats"],
                          leverage_class)
    failures = verify_vault_cet_plan(plan, p0_cents, mint_cents,
                                     leverage_class)
    if failures:
        raise CohortError(f"cohort plan does not verify: {failures}")
    return terms, plan


def verify_vault_cet_plan(plan, p0_cents, mint_cents,
                          leverage_class="2x"):
    """Failure strings; empty = the exact class plan.

    Independent of the producer's scan: it re-derives the class
    total, judges every row's shape, representative and clamped
    split from first principles, and proves completeness against
    the table itself -- the buckets are exactly 0..MAX_BUCKET,
    so a band-only plan (the refund cliff), a missing tail, or a
    tail row paying anything but the clamp all refuse. A 1.5x
    plan built on a 2C total fails conservation against 3C."""
    failures = []
    try:
        terms = class_terms(p0_cents, mint_cents, leverage_class)
    except CohortError as exc:
        return [str(exc)]
    if not isinstance(plan, list) or not plan:
        return ["plan is not a non-empty list of CET rows"]
    total = terms["total_sats"]
    buckets = []
    for row in plan:
        if not isinstance(row, dict) or set(row) != {
                "bucket", "price_cents", "user_sats", "hp_sats"} \
                or not all(isinstance(row[f], int)
                           and not isinstance(row[f], bool)
                           for f in row):
            failures.append(f"row {row!r} is not the writer's shape")
            continue
        k = row["bucket"]
        buckets.append(k)
        if k < 0 or k > MAX_BUCKET or row["price_cents"] \
                != bucket_representative_cents(max(0, min(k, MAX_BUCKET))):
            failures.append(f"bucket {k}: price is not its "
                            "representative in the pinned table")
            continue
        if row["user_sats"] + row["hp_sats"] != total:
            failures.append(f"bucket {k}: shares do not conserve "
                            f"the {leverage_class} total {total}")
        if (row["user_sats"], row["hp_sats"]) != clamped_settle_sats(
                total, mint_cents, row["price_cents"], p0_cents):
            failures.append(f"bucket {k}: split is not the clamped "
                            "settlement split at its representative")
        if row["user_sats"] < 0 or row["hp_sats"] < 0:
            failures.append(f"bucket {k}: negative share")
    if buckets != list(range(MAX_BUCKET + 1)):
        failures.append(
            f"buckets are not the whole pinned table 0..{MAX_BUCKET}; "
            "a missing bucket is a price that completes nothing "
            "and falls to the refund")
    return failures


# --- Announcement: one per cohort, no vault anywhere -------------

def make_announcement(oracle_secret, nonce_secret, *, event_id,
                      currency, maturity, now=None):
    if currency not in CURRENCIES:
        raise CohortError(f"unknown currency {currency!r}")
    if not isinstance(event_id, str) or not event_id:
        raise CohortError("event_id must be a non-empty string")
    announced_at = int(time.time()) if now is None else now
    _require_int("announced_at", announced_at, 1)
    _require_int("maturity", maturity, 1)
    if maturity <= announced_at:
        raise CohortError("maturity must be after announced_at; a "
                          "cohort announced after it matures can "
                          "fund nothing")
    _, oracle_pk = dlc._even_secret(oracle_secret)
    _, nonce_pk = dlc._even_secret(nonce_secret)
    if oracle_pk == nonce_pk:
        raise CohortError("nonce key equals oracle key")
    ann = {
        "version": ANNOUNCEMENT_VERSION,
        "kind": "sfd_cohort_announcement",
        "event_id": event_id,
        "currency": currency,
        "maturity": maturity,
        "announced_at": announced_at,
        "oracle_pubkey": oracle_pk.hex(),
        "nonce_pubkey": nonce_pk.hex(),
        "grid": dict(GRID_DESCRIPTOR),
    }
    ann["signature"] = schnorr_sign(
        oracle_secret,
        hashlib.sha256(dlc._canonical(ann)).digest()).hex()
    return ann


def verify_announcement(ann, oracle_xonly=None):
    """Failure strings; empty = usable. Exact writer fields only:
    a vault_id (or anything else) riding along refuses, because
    a cohort announcement that names a vault is the leak back."""
    failures = []
    if not isinstance(ann, dict):
        return [f"announcement is not an object ({type(ann).__name__})"]
    if set(ann) != ANNOUNCEMENT_FIELDS:
        failures.append(f"announcement fields {sorted(ann)} are not "
                        f"the writer's {sorted(ANNOUNCEMENT_FIELDS)}")
    if ann.get("version") != ANNOUNCEMENT_VERSION \
            or isinstance(ann.get("version"), bool):
        failures.append(f"version {ann.get('version')!r} is not 1")
    if ann.get("kind") != "sfd_cohort_announcement":
        failures.append(f"kind {ann.get('kind')!r} is not "
                        "sfd_cohort_announcement")
    if not isinstance(ann.get("event_id"), str) \
            or not ann.get("event_id"):
        failures.append("event_id is not a non-empty string")
    if ann.get("currency") not in CURRENCIES:
        failures.append(f"currency {ann.get('currency')!r} unknown")
    oracle_point = dlc._parse_even_pubkey(ann.get("oracle_pubkey", ""))
    nonce_point = dlc._parse_even_pubkey(ann.get("nonce_pubkey", ""))
    if oracle_point is None:
        failures.append("oracle_pubkey is not an even-y compressed point")
    if nonce_point is None:
        failures.append("nonce_pubkey is not an even-y compressed point")
    if oracle_point is not None and oracle_point == nonce_point:
        failures.append("nonce key equals oracle key")
    if oracle_xonly is not None and oracle_point is not None \
            and oracle_point[0].to_bytes(32, "big") != oracle_xonly:
        failures.append("oracle_pubkey is not the pinned oracle key")
    for name in ("maturity", "announced_at"):
        value = ann.get(name)
        if not isinstance(value, int) or isinstance(value, bool) \
                or value <= 0:
            failures.append(f"{name} is not a positive integer")
    if all(isinstance(ann.get(n), int)
           and not isinstance(ann.get(n), bool)
           for n in ("maturity", "announced_at")) \
            and ann["announced_at"] >= ann["maturity"]:
        failures.append("announced_at is not before maturity")
    if ann.get("grid") != GRID_DESCRIPTOR:
        failures.append(f"grid descriptor {ann.get('grid')!r} is not "
                        "the 50 bp cohort grid")
    if oracle_point is not None:
        sig = dlc._canonical_hex(ann.get("signature"), 64)
        try:
            digest = hashlib.sha256(dlc._canonical(ann)).digest()
        except (TypeError, ValueError):
            digest = None
        if sig is None or digest is None or not schnorr_verify(
                oracle_point[0].to_bytes(32, "big"), digest, sig):
            failures.append("announcement signature does not verify")
    return failures


# --- Adaptor points and the one reveal ----------------------------

def _message(ann, bucket):
    return bucket_message(ann["event_id"], ann["currency"],
                          ann["maturity"], bucket)


def bucket_adaptor_point(ann, bucket):
    """T_k = R + e_k*P, compressed hex -- what every vault in the
    cohort encrypts its bucket-k CET under."""
    failures = verify_announcement(ann)
    if failures:
        raise CohortError(f"unusable announcement: {failures}")
    e = dlc.outcome_challenge(ann, _message(ann, bucket))
    point = bip340._point_add(
        dlc._parse_even_pubkey(ann["nonce_pubkey"]),
        bip340._point_mul(
            e, dlc._parse_even_pubkey(ann["oracle_pubkey"])))
    if point is None:
        raise CohortError("outcome point is infinity")
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    return (prefix + point[0].to_bytes(32, "big")).hex()


def verify_attestation(ann, bucket, secret_hex):
    """True iff secret*G is bucket k's adaptor point -- the secret
    completes bucket k's CETs and no other bucket's."""
    raw = dlc._canonical_hex(secret_hex, 32)
    if raw is None:
        return False
    s = int.from_bytes(raw, "big")
    if not 1 <= s <= bip340._N - 1:
        return False
    point = bip340._point_mul(s)
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    return (prefix + point[0].to_bytes(32, "big")).hex() \
        == bucket_adaptor_point(ann, bucket)


def _load_registry(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return {"used_nonce_pubkeys": {}}
    except OSError as exc:
        raise CohortError(
            f"used-nonce registry cannot be opened safely ({exc}); "
            "refusing rather than risk a second reveal") from exc
    with os.fdopen(fd, encoding="utf-8") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise CohortError("used-nonce registry is not a regular "
                              "file; refusing to attest")
        registry = dlc._strict_json_loads(fh.read(),
                                          "used-nonce registry")
    if not isinstance(registry, dict) \
            or set(registry) != {"used_nonce_pubkeys"} \
            or not isinstance(registry["used_nonce_pubkeys"], dict):
        raise CohortError("used-nonce registry is malformed; "
                          "refusing rather than risk a second reveal")
    for nonce_hex, record in registry["used_nonce_pubkeys"].items():
        if dlc._parse_even_pubkey(nonce_hex) is None \
                or not isinstance(record, dict) \
                or set(record) != {"event_id", "bucket", "secret",
                                   "attested_at"} \
                or not isinstance(record["bucket"], int) \
                or isinstance(record["bucket"], bool) \
                or record["bucket"] < 0 \
                or dlc._canonical_hex(record["secret"], 32) is None:
            raise CohortError("used-nonce registry is malformed; "
                              "refusing rather than risk a second "
                              "reveal")
    return registry


def attest(ann, oracle_secret, nonce_secret, *, price_cents,
           registry_path):
    """Reveal the one secret for the bucket the price fell into.

    One reveal per nonce, ever, with the dlc.py discipline: the
    burn is durable (exclusive lock, fsync, rename) before the
    secret leaves the process, re-attesting the same bucket
    returns the recorded secret, and a different bucket under
    one nonce refuses -- two reveals recover the oracle key,
    cohort or not."""
    failures = verify_announcement(ann)
    if failures:
        raise CohortError(f"unusable announcement: {failures}")
    bucket = attested_bucket_for_price(price_cents)
    x, oracle_pk = dlc._even_secret(oracle_secret)
    k, nonce_pk = dlc._even_secret(nonce_secret)
    if oracle_pk.hex() != ann["oracle_pubkey"]:
        raise CohortError("oracle secret does not match announcement")
    if nonce_pk.hex() != ann["nonce_pubkey"]:
        raise CohortError("nonce secret does not match announcement")
    e = dlc.outcome_challenge(ann, _message(ann, bucket))
    s = (k + e * x) % bip340._N
    if s == 0:
        raise CohortError("attestation secret is zero; refusing "
                          "before the burn")
    secret_hex = s.to_bytes(32, "big").hex()
    if not verify_attestation(ann, bucket, secret_hex):
        raise CohortError("attestation self-check failed; refusing "
                          "before the burn")

    def result(secret):
        return {"version": ANNOUNCEMENT_VERSION,
                "kind": "sfd_cohort_attestation",
                "event_id": ann["event_id"],
                "currency": ann["currency"],
                "maturity": ann["maturity"],
                "bucket": bucket,
                "price_cents": bucket_representative_cents(bucket),
                "adaptor_point": bucket_adaptor_point(ann, bucket),
                "secret": secret}

    registry_path = os.fspath(registry_path)
    parent = os.path.dirname(os.path.abspath(registry_path))
    os.makedirs(parent, mode=0o700, exist_ok=True)
    dir_fd = os.open(parent, os.O_RDONLY)
    try:
        fcntl.flock(dir_fd, fcntl.LOCK_EX)
        registry = _load_registry(registry_path)
        used = registry["used_nonce_pubkeys"]
        existing = used.get(ann["nonce_pubkey"])
        if existing is not None:
            if existing["event_id"] != ann["event_id"] \
                    or existing["bucket"] != bucket:
                raise dlc.NonceReuseError(
                    "cohort nonce already attested a different "
                    "outcome; a second reveal recovers the oracle key")
            if existing["secret"] != secret_hex:
                raise CohortError("recorded secret differs from the "
                                  "computed one; registry substituted")
            return result(existing["secret"])
        used[ann["nonce_pubkey"]] = {
            "event_id": ann["event_id"], "bucket": bucket,
            "secret": secret_hex, "attested_at": int(time.time())}
        fd, tmp_path = tempfile.mkstemp(dir=parent,
                                        prefix=".used-nonce-",
                                        suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(registry, fh, indent=2, sort_keys=True,
                          allow_nan=False)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, registry_path)
            tmp_path = None
            os.fsync(dir_fd)
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except FileNotFoundError:
                    pass
        return result(secret_hex)
    finally:
        os.close(dir_fd)
