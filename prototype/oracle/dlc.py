# DLC oracle announcement + per-outcome attestation (PHASE1_PLAN.md
# WP3/WP5), matching the Rust crate's per-outcome adaptor points
# (`prototype/sfd-vault/src/adaptor.rs`).
#
# The round service in oracle.py publishes a BIP 340 signature over a
# price round. That signature cannot complete a pre-signed CET: the
# CETs are adaptor-signed under per-outcome points
# `T_m = R + e_m*P`, where `R` is the oracle's announced nonce point
# for the settlement event, `P` the oracle key, and
# `e_m = H("BIP0340/challenge", R_x || P_x || m)` over the outcome
# message `m` (the Rust `cet_message`). The oracle attests by
# revealing only `s_m = k + e_m*x` for the settled outcome; `s_m*G`
# is exactly `T_m`, so that one CET adapts and no other does. This
# module is that announcement/attestation half of WP3.
#
# Two constraints are enforced here, not just documented:
#
# 1. ONE REVEAL PER NONCE, EVER. Two revealed secrets under one
#    nonce give `s_1 - s_2 = (e_1 - e_2)*x` and recover the oracle
#    key (measured in tests/test_dlc.py). `attest` therefore
#    requires a used-nonce registry file and burns the nonce in it
#    *before* the reveal leaves the process; a second, different
#    attestation under the same nonce is refused. Re-issuing the
#    *same* outcome returns the recorded attestation instead: it is
#    the identical secret, not a second reveal, and without it a
#    crash (or a lost output file) after the burn -- with the nonce
#    secret destroyed, as the runbook requires -- stranded the
#    vault on its refund timelock even though the oracle had
#    attested. The burn therefore records the outcome and the
#    attestation secret (public once revealed; never the oracle or
#    nonce secret), and `recover_attestation` re-releases exactly
#    that record, re-verified against the announcement, with no
#    secret needed. The outcome
#    message binds the vault id, so the SATUSD and SATEUR vaults
#    settle on different messages: they must be announced under
#    *different* nonces, or settling both would leak the key. One
#    announcement per vault settlement event is the rule here.
#    (Prototype limit, recorded: because the message is
#    vault-specific, the oracle learns which vault it is attesting
#    for. A discreet production oracle attests a price outcome that
#    any contract can consume -- digit decomposition in dlcspecs --
#    which is Phase 2 design work, not claimed here.)
#
# 2. EVEN-Y KEYS. The Python oracle key is x-only (BIP 340): the
#    effective secret is negated when the point has odd y. The Rust
#    crate takes compressed public keys and uses their actual
#    parity. If the parties pre-sign under an odd-y compressed
#    oracle/nonce key, the reveal computed here (even-y) completes
#    nothing. Announcements therefore carry the even-y (0x02)
#    compressed keys, secrets are parity-normalized before use,
#    and the Rust `presign_all_cets` refuses odd-y oracle/nonce
#    keys so the mismatch fails at setup, not at settlement.
#
# Signet only. No mainnet keys, no real funds. The nonce secret and
# the oracle secret never enter the repo, the announcement, or the
# registry (the registry records public nonce points, the attested
# outcome, and the attestation secret, which is public by design
# once revealed).

import fcntl
import hashlib
import json
import os
import stat
import tempfile
import time

try:  # package import (prototype.oracle.dlc) or flat script import
    from . import bip340, grid_v2
    from .bip340 import pubkey_from_secret, schnorr_sign, schnorr_verify
except ImportError:
    import bip340
    import grid_v2
    from bip340 import pubkey_from_secret, schnorr_sign, schnorr_verify

ANNOUNCEMENT_VERSION = 1
GRID_STEPS = 301          # 0.5% steps over [0.5x, 2.0x] P0 (WP2)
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
# signing, and attest/_outcome_message judge the step against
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


class NonceReuseError(RuntimeError):
    """A second attestation under one announced nonce was attempted."""


# --- CET outcome message (mirror of Rust adaptor::cet_message) ------

def cet_message(vault_id, step, price_bps, user_sats, hp_sats):
    """SHA-256(vault_id || step_be32 || price_bps_be32 ||
    user_sats_be64 || hp_sats_be64) -- byte-identical to the Rust
    crate, pinned by a shared test vector in tests/test_dlc.py and
    sfd-vault/src/adaptor.rs."""
    if len(vault_id) != 32:
        raise ValueError("vault_id must be 32 bytes")
    hasher = hashlib.sha256()
    hasher.update(vault_id)
    hasher.update(int(step).to_bytes(4, "big"))
    hasher.update(int(price_bps).to_bytes(4, "big"))
    hasher.update(int(user_sats).to_bytes(8, "big"))
    hasher.update(int(hp_sats).to_bytes(8, "big"))
    return hasher.digest()


def vault_id(user_pubkey33, hp_pubkey33, currency, p0_cents,
             mint_cents, created_at, leverage_class="2x",
             grid_version=1):
    """Mirror of Rust VaultTerms::new's vault id hash. 1.5x
    inserts byte 0x15 after the currency tag, grid v2 byte 0x02
    after that; 2x v1 is the legacy hash."""
    tag = {"USD": 0x55, "EUR": 0x45, "BRL": 0x42}.get(currency)
    if tag is None:
        raise ValueError(f"unknown currency {currency!r}")
    if leverage_class not in LEVERAGE_CLASSES:
        raise ValueError(
            f"unknown leverage class {leverage_class!r}")
    hasher = hashlib.sha256()
    hasher.update(user_pubkey33)
    hasher.update(hp_pubkey33)
    hasher.update(bytes([tag]))
    grid_v2.require_grid_version(grid_version)
    if leverage_class == "1.5x":
        hasher.update(bytes([0x15]))
    if grid_version == 2:
        hasher.update(bytes([grid_v2.GRID_V2_ID_TAG]))
    hasher.update(int(p0_cents).to_bytes(8, "big"))
    hasher.update(int(mint_cents).to_bytes(8, "big"))
    hasher.update(int(created_at).to_bytes(8, "big"))
    return hasher.digest()


# --- Key parity -------------------------------------------------------

def _even_secret(secret):
    """(effective_secret_int, even-y compressed pubkey) for a secret.

    BIP 340 x-only convention: if secret*G has odd y, the effective
    secret is n - secret and the point is its negation (same x)."""
    if len(secret) != 32:
        raise ValueError("secret key must be 32 bytes")
    d = int.from_bytes(secret, "big")
    if not 1 <= d <= bip340._N - 1:
        raise ValueError("secret key out of range")
    point = bip340._point_mul(d)
    if point[1] % 2 != 0:
        d = bip340._N - d
        point = (point[0], bip340._P - point[1])
    return d, b"\x02" + point[0].to_bytes(32, "big")


def generate_nonce_secret():
    """Fresh nonce secret for one settlement event. The caller
    stores it with the oracle key (outside the repo, mode 0600)
    and destroys it after the single attestation."""
    while True:
        secret = os.urandom(32)
        if 1 <= int.from_bytes(secret, "big") <= bip340._N - 1:
            return secret


# --- Announcement -----------------------------------------------------

def _canonical(obj):
    unsigned = {k: v for k, v in obj.items() if k != "signature"}
    return json.dumps(unsigned, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()


ANNOUNCEMENT_FIELDS = {
    "version", "kind", "event_id", "vault_id", "currency",
    "maturity", "announced_at", "oracle_pubkey", "nonce_pubkey",
    "grid", "signature",
}


def make_announcement(oracle_secret, nonce_secret, *, event_id,
                      vault_id_hex, currency, maturity, now=None,
                      leverage_class="2x", grid_version=1):
    """Signed announcement for ONE vault settlement event.

    Published before funding: the parties derive every CET's
    adaptor point from it (`outcome_adaptor_point`) and pre-sign
    the whole grid. A fresh nonce per vault -- see module docs."""
    if currency not in ("USD", "EUR", "BRL"):
        raise ValueError(f"unknown currency {currency!r}")
    if leverage_class not in LEVERAGE_CLASSES:
        raise ValueError(
            f"unknown leverage class {leverage_class!r}")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("event_id must be a non-empty string")
    announced_at = int(time.time()) if now is None else now
    if not isinstance(announced_at, int) \
            or isinstance(announced_at, bool) or announced_at <= 0:
        raise ValueError("announced_at must be a positive integer")
    if not isinstance(maturity, int) or isinstance(maturity, bool) \
            or maturity <= announced_at:
        raise ValueError("maturity must be an integer after announced_at; "
                         "an announcement that matures before it is "
                         "announced can never settle a funded vault")
    try:
        vault_id_bytes = bytes.fromhex(vault_id_hex)
    except (ValueError, TypeError):
        vault_id_bytes = b""
    if len(vault_id_bytes) != 32:
        raise ValueError("vault_id_hex must be 32 bytes hex")
    _, oracle_pk = _even_secret(oracle_secret)
    _, nonce_pk = _even_secret(nonce_secret)
    if oracle_pk == nonce_pk:
        raise ValueError("nonce key equals oracle key; use a fresh nonce")
    ann = {
        "version": ANNOUNCEMENT_VERSION,
        "kind": "sfd_oracle_announcement",
        "event_id": event_id,
        # Canonical lowercase hex, re-encoded from the bytes:
        # bytes.fromhex tolerates spaces and uppercase, and the
        # string form is what attest() and the used-nonce
        # registry compare against.
        "vault_id": vault_id_bytes.hex(),
        "currency": currency,
        "maturity": maturity,
        "announced_at": announced_at,
        "oracle_pubkey": oracle_pk.hex(),
        "nonce_pubkey": nonce_pk.hex(),
        "grid": grid_descriptor(leverage_class, grid_version),
    }
    msg_hash = hashlib.sha256(_canonical(ann)).digest()
    ann["signature"] = schnorr_sign(oracle_secret, msg_hash).hex()
    return ann


def _parse_even_pubkey(hex_str):
    """Point for a canonical even-y compressed pubkey hex, or None.

    Canonical means lowercase, no spaces: bytes.fromhex tolerates
    both, but attest() compares the announcement string against
    the secret's lowercase hex and the used-nonce registry keys
    on it, so a non-canonical announcement verified clean and
    then either refused at attest time or burned a registry key
    no later load would accept."""
    try:
        raw = bytes.fromhex(hex_str)
    except (ValueError, TypeError):
        return None
    if not isinstance(hex_str, str) or raw.hex() != hex_str:
        return None
    if len(raw) != 33 or raw[0] != 0x02:
        return None
    point = bip340._lift_x(int.from_bytes(raw[1:], "big"))
    return point  # _lift_x returns the even-y point, or None


def verify_announcement(ann, oracle_xonly=None):
    """Failure strings; empty = the announcement is usable.

    Checks the oracle signature over the announcement, that both
    keys are valid even-y compressed points (the parity the Rust
    pre-signing requires), the grid descriptor, and -- when the
    caller pins it -- that the oracle key is the pinned one. The
    announcement must also carry exactly the writer's fields in
    canonical form: extra fields, a missing or non-string
    event_id, an announced_at at/after maturity, and uppercase
    hex all verified clean before, signature notwithstanding,
    because nothing judged them."""
    failures = []
    if not isinstance(ann, dict):
        return [f"announcement is not an object ({type(ann).__name__})"]
    if set(ann) != ANNOUNCEMENT_FIELDS:
        failures.append(
            f"announcement fields {sorted(ann)} are not the writer's "
            f"{sorted(ANNOUNCEMENT_FIELDS)}")
    if ann.get("version") != ANNOUNCEMENT_VERSION \
            or isinstance(ann.get("version"), bool):
        failures.append(f"version {ann.get('version')!r} is not 1")
    if not isinstance(ann.get("event_id"), str) or not ann.get("event_id"):
        failures.append("event_id is not a non-empty string")
    if ann.get("kind") != "sfd_oracle_announcement":
        failures.append(f"kind {ann.get('kind')!r} is not "
                        "sfd_oracle_announcement")
    oracle_point = _parse_even_pubkey(ann.get("oracle_pubkey", ""))
    if oracle_point is None:
        failures.append("oracle_pubkey is not an even-y compressed point")
    nonce_point = _parse_even_pubkey(ann.get("nonce_pubkey", ""))
    if nonce_point is None:
        failures.append("nonce_pubkey is not an even-y compressed point")
    if oracle_point is not None and oracle_point == nonce_point:
        failures.append("nonce key equals oracle key")
    if oracle_xonly is not None and oracle_point is not None:
        if oracle_point[0].to_bytes(32, "big") != oracle_xonly:
            failures.append("oracle_pubkey is not the pinned oracle key")
    vault_id_hex = ann.get("vault_id")
    try:
        vault_id_bytes = bytes.fromhex(vault_id_hex) \
            if isinstance(vault_id_hex, str) else b""
    except ValueError:
        vault_id_bytes = b""
    if len(vault_id_bytes) != 32 or vault_id_bytes.hex() != vault_id_hex:
        failures.append("vault_id is not canonical lowercase 32-byte hex")
    if ann.get("currency") not in ("USD", "EUR", "BRL"):
        failures.append(f"currency {ann.get('currency')!r} is not USD/EUR/BRL")
    maturity = ann.get("maturity")
    announced_at = ann.get("announced_at")
    if not isinstance(maturity, int) or isinstance(maturity, bool) \
            or maturity <= 0:
        failures.append("maturity is not a positive integer")
    if not isinstance(announced_at, int) \
            or isinstance(announced_at, bool) or announced_at <= 0:
        failures.append("announced_at is not a positive integer")
    elif isinstance(maturity, int) and not isinstance(maturity, bool) \
            and announced_at >= maturity:
        failures.append("announced_at is not before maturity")
    grid = ann.get("grid", {})
    if announcement_leverage_class(ann) is None:
        failures.append(
            f"grid descriptor {grid!r} is neither the WP2 2x "
            "grid nor the 1.5x grid")
    if oracle_point is not None:
        sig_hex = ann.get("signature")
        try:
            sig = bytes.fromhex(sig_hex) if isinstance(sig_hex, str) else b""
        except ValueError:
            sig = b""
        if len(sig) != 64 or sig.hex() != sig_hex:
            failures.append(
                "signature is not canonical lowercase 64-byte hex")
            sig = b""
        try:
            msg_hash = hashlib.sha256(_canonical(ann)).digest()
        except (TypeError, ValueError):
            failures.append(
                "announcement does not canonicalize as strict JSON")
            msg_hash = None
        xonly = oracle_point[0].to_bytes(32, "big")
        if msg_hash is None or not schnorr_verify(xonly, msg_hash, sig):
            failures.append("announcement signature does not verify")
    return failures


# --- Outcome points and attestation -----------------------------------

def outcome_challenge(ann, message):
    """e_m = H("BIP0340/challenge", R_x || P_x || m) mod n."""
    nonce_x = bytes.fromhex(ann["nonce_pubkey"])[1:]
    oracle_x = bytes.fromhex(ann["oracle_pubkey"])[1:]
    digest = bip340._tagged_hash("BIP0340/challenge",
                                 nonce_x + oracle_x + message)
    return int.from_bytes(digest, "big") % bip340._N


def outcome_adaptor_point(ann, message):
    """T_m = R + e_m*P as compressed hex -- the point the Rust
    crate encrypts that CET's adaptor signature under."""
    failures = verify_announcement(ann)
    if failures:
        raise ValueError(f"unusable announcement: {failures}")
    nonce_point = _parse_even_pubkey(ann["nonce_pubkey"])
    oracle_point = _parse_even_pubkey(ann["oracle_pubkey"])
    e = outcome_challenge(ann, message)
    point = bip340._point_add(nonce_point,
                              bip340._point_mul(e, oracle_point))
    if point is None:
        raise ValueError("outcome point is infinity")
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    return (prefix + point[0].to_bytes(32, "big")).hex()


def _strict_json_loads(text, what):
    """Parse JSON refusing duplicate names and non-JSON constants.

    Python's default parser is last-wins on duplicate object
    names (RFC 8259 section 4 leaves that behaviour
    unpredictable). In the used-nonce registry that is not a
    cosmetic ambiguity: a file carrying the burned-nonce book
    first and an empty ``"used_nonce_pubkeys": {}`` second loaded
    as an empty registry (reproduced), so the next attestation
    under a burned nonce would reveal a second secret and
    recover the oracle key. Duplicate names at any depth and
    NaN/Infinity constants refuse instead.
    """
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(
                    f"{what} carries duplicate key {key!r}; refusing "
                    "an ambiguous record")
            obj[key] = value
        return obj

    def no_constants(name):
        raise ValueError(f"{what} carries non-JSON constant {name}; "
                         "refusing")

    try:
        return json.loads(text, object_pairs_hook=no_duplicates,
                          parse_constant=no_constants)
    except ValueError as exc:
        if "duplicate key" in str(exc) or "non-JSON" in str(exc):
            raise
        raise ValueError(f"{what} is not valid JSON: {exc}") from exc
    except RecursionError as exc:  # deep nesting refuses, not crashes
        raise ValueError(f"{what} is not valid JSON: {exc}") from exc


def _load_registry(registry_path):
    # O_NOFOLLOW: a registry that is a symlink is not the operator's
    # record -- following it would read one file and (on replace)
    # burn into another, so the book that was checked is not the
    # book that persists. A missing registry is the empty book; any
    # other unreadable shape refuses before any reveal.
    try:
        fd = os.open(registry_path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return {"used_nonce_pubkeys": {}}
    except OSError as exc:
        raise ValueError(
            "used-nonce registry cannot be opened without following "
            f"a symlink ({exc}); refusing to attest rather than "
            "risk a second reveal") from exc
    with os.fdopen(fd, encoding="utf-8") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise ValueError(
                "used-nonce registry is not a regular file; "
                "refusing to attest rather than risk a second reveal")
        registry = _strict_json_loads(fh.read(), "used-nonce registry")
    # Exact writer shape, judged strictly: anything else is a
    # hand edit or corruption of the one record standing between
    # a burned nonce and a second reveal, so it refuses rather
    # than being read leniently. A non-object file used to crash
    # with AttributeError; an uppercase or otherwise
    # non-canonical nonce key would never match the lowercase
    # announcement key `attest` looks up, silently un-burning
    # that nonce; a non-object entry crashed the reuse message.
    malformed = ValueError(
        "used-nonce registry is malformed; refusing to attest "
        "rather than risk a second reveal")
    if not isinstance(registry, dict) \
            or set(registry) != {"used_nonce_pubkeys"} \
            or not isinstance(registry["used_nonce_pubkeys"], dict):
        raise malformed
    for nonce_hex, record in registry["used_nonce_pubkeys"].items():
        if _parse_even_pubkey(nonce_hex) is None \
                or nonce_hex != bytes.fromhex(nonce_hex).hex() \
                or not _valid_registry_record(record):
            raise malformed
    return registry


# The two record shapes the writer has emitted. The legacy shape
# (before 2026-12-14) recorded only that the nonce burned; the
# current shape also records the outcome and the attestation
# secret so the attestation can be re-released after a crash.
# Anything else -- extra fields, a substituted outcome whose
# message does not recompute, a non-canonical secret -- is a hand
# edit of the one record standing between a burned nonce and a
# second reveal, so it refuses on load.
_LEGACY_RECORD_FIELDS = {"event_id", "vault_id", "message",
                         "attested_at"}
_RECORD_FIELDS = _LEGACY_RECORD_FIELDS | {
    "step", "price_bps", "user_sats", "hp_sats",
    "attestation_secret"}


def _canonical_hex(value, length):
    if not isinstance(value, str):
        return None
    try:
        raw = bytes.fromhex(value)
    except ValueError:
        return None
    if len(raw) != length or raw.hex() != value:
        return None
    return raw


def _valid_registry_record(record):
    if not isinstance(record, dict):
        return False
    if set(record) not in (_LEGACY_RECORD_FIELDS, _RECORD_FIELDS):
        return False
    if not isinstance(record["event_id"], str) \
            or not record["event_id"]:
        return False
    vault_id = _canonical_hex(record["vault_id"], 32)
    message = _canonical_hex(record["message"], 32)
    if vault_id is None or message is None:
        return False
    attested_at = record["attested_at"]
    if not isinstance(attested_at, int) \
            or isinstance(attested_at, bool) or attested_at <= 0:
        return False
    if set(record) == _LEGACY_RECORD_FIELDS:
        return True
    for name in ("step", "price_bps", "user_sats", "hp_sats"):
        if not isinstance(record[name], int) \
                or isinstance(record[name], bool):
            return False
    if not 0 <= record["step"] < OUTCOME_COUNT:
        return False
    if record["price_bps"] not in tuple(
            price_bps_for_step(record["step"], cls, version)
            for cls in LEVERAGE_CLASSES for version in (1, 2)):
        return False
    if record["user_sats"] < 0 or record["hp_sats"] < 0:
        return False
    secret = _canonical_hex(record["attestation_secret"], 32)
    if secret is None or not 1 <= int.from_bytes(secret, "big") \
            <= bip340._N - 1:
        return False
    return cet_message(vault_id, record["step"], record["price_bps"],
                       record["user_sats"],
                       record["hp_sats"]) == message


def _attestation_dict(ann, step, price_bps, user_sats, hp_sats,
                      message, secret_hex):
    return {
        "version": ANNOUNCEMENT_VERSION,
        "kind": "sfd_oracle_attestation",
        "event_id": ann["event_id"],
        "vault_id": ann["vault_id"],
        "step": int(step),
        "price_bps": int(price_bps),
        "user_sats": int(user_sats),
        "hp_sats": int(hp_sats),
        "message": message.hex(),
        "adaptor_point": outcome_adaptor_point(ann, message),
        "secret": secret_hex,
    }


def _recorded_attestation(ann, record):
    """The attestation a registry record re-releases, re-verified.

    The recorded secret must complete exactly the recorded
    outcome under this announcement; a substituted secret (or a
    record for another event/vault) refuses instead of handing
    back a reveal the oracle never made."""
    if record["event_id"] != ann["event_id"] \
            or record["vault_id"] != ann["vault_id"]:
        raise ValueError(
            "used-nonce record names a different event/vault than "
            "the announcement; refusing to re-release")
    if set(record) == _LEGACY_RECORD_FIELDS:
        raise ValueError(
            "used-nonce record predates recorded attestations "
            "(legacy burn: outcome and secret were not stored); "
            "nothing to re-release, the vault falls back to its "
            "refund timelock")
    if record["price_bps"] != price_bps_for_step(
            record["step"], *announcement_grid(ann)):
        raise ValueError(
            "used-nonce record's outcome is not on the "
            "announced leverage class's grid; refusing to "
            "re-release")
    message = bytes.fromhex(record["message"])
    if not verify_attestation(ann, message,
                              record["attestation_secret"]):
        raise ValueError(
            "recorded attestation secret does not complete the "
            "recorded outcome under this announcement; refusing "
            "to re-release a substituted reveal")
    return _attestation_dict(
        ann, record["step"], record["price_bps"],
        record["user_sats"], record["hp_sats"], message,
        record["attestation_secret"])


def _burn_nonce(registry_path, ann, step, price_bps, user_sats,
                hp_sats, message, secret_hex):
    """Burn the nonce durably and exclusively, recording the
    outcome and attestation secret, BEFORE the reveal leaves the
    process. Returns the recorded attestation dict.

    If the nonce already burned for this exact outcome, the
    recorded attestation is returned unchanged -- re-issuing the
    identical secret is not a second reveal, and it is the only
    recovery when the first output was lost after the burn (the
    nonce secret is destroyed after attesting, so the secret
    cannot be recomputed then). A burn for any other outcome
    raises NonceReuseError. A legacy burn for this exact outcome
    also returns the attestation: the caller still holds both
    secrets, so the computed secret is byte-identical to the one
    first revealed. A legacy burn whose recorded secret cannot
    be checked against a *different* computed secret refuses.

    The write used to go through a predictable
    ``<registry>.tmp`` with no lock and no fsync: a planted
    symlink there was followed (the target overwritten, the
    registry itself left as a symlink to it), two concurrent
    attestations could both read the empty book and both reveal
    under one nonce, and a power loss after the rename could
    resurrect the pre-burn registry -- each ending in a second
    reveal that recovers the oracle key. Now the whole
    load-check-write runs under an exclusive flock on the
    registry directory, the new book is written to an exclusive
    0600 temp file in that directory, fsynced, renamed over the
    registry, and the directory is fsynced, so a burn that
    returned is a burn that survives a crash and no second
    process can slip between the check and the write."""
    registry_path = os.fspath(registry_path)
    parent = os.path.dirname(os.path.abspath(registry_path))
    os.makedirs(parent, mode=0o700, exist_ok=True)
    dir_fd = os.open(parent, os.O_RDONLY)
    try:
        fcntl.flock(dir_fd, fcntl.LOCK_EX)
        registry = _load_registry(registry_path)
        used = registry["used_nonce_pubkeys"]
        nonce_hex = ann["nonce_pubkey"]
        existing = used.get(nonce_hex)
        if existing is not None:
            if existing["event_id"] != ann["event_id"] \
                    or existing["vault_id"] != ann["vault_id"] \
                    or existing["message"] != message.hex():
                raise NonceReuseError(
                    f"nonce {nonce_hex[:16]}... already attested "
                    f"(event {existing.get('event_id')!r}); a second "
                    "reveal under one nonce recovers the oracle key")
            if set(existing) == _LEGACY_RECORD_FIELDS:
                return _attestation_dict(
                    ann, step, price_bps, user_sats, hp_sats,
                    message, secret_hex)
            recorded = _recorded_attestation(ann, existing)
            if recorded["secret"] != secret_hex:
                raise ValueError(
                    "recorded attestation secret differs from the "
                    "secret these keys compute for the same "
                    "outcome; the registry was substituted, "
                    "refusing to re-release")
            return recorded
        used[nonce_hex] = {
            "event_id": ann["event_id"],
            "vault_id": ann["vault_id"],
            "step": int(step),
            "price_bps": int(price_bps),
            "user_sats": int(user_sats),
            "hp_sats": int(hp_sats),
            "message": message.hex(),
            "attestation_secret": secret_hex,
            "attested_at": int(time.time()),
        }
        fd, tmp_path = tempfile.mkstemp(
            dir=parent, prefix=".used-nonce-", suffix=".tmp")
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
        return _attestation_dict(ann, step, price_bps, user_sats,
                                 hp_sats, message, secret_hex)
    finally:
        os.close(dir_fd)


def recover_attestation(ann, registry_path):
    """Re-release the attestation recorded for this announcement.

    No oracle or nonce secret is needed (both may be gone -- the
    runbook destroys the nonce secret after attesting): the
    registry burn recorded the outcome and the attestation
    secret, and the record is re-verified against the
    announcement before anything is handed back. This is the
    recovery path when the first attestation output was lost
    after the burn; it can only ever return the one attestation
    already made, never a new outcome."""
    failures = verify_announcement(ann)
    if failures:
        raise ValueError(f"unusable announcement: {failures}")
    registry = _load_registry(os.fspath(registry_path))
    record = registry["used_nonce_pubkeys"].get(ann["nonce_pubkey"])
    if record is None:
        raise ValueError(
            "no attestation recorded for this announcement's "
            "nonce; nothing to recover")
    return _recorded_attestation(ann, record)


def attest(ann, oracle_secret, nonce_secret, *, step, price_bps,
           user_sats, hp_sats, registry_path):
    """Reveal s_m for the settled CET outcome -- once per nonce.

    `registry_path` is required (fail closed): it is the oracle
    operator's used-nonce record, kept outside the repo. The
    returned attestation carries the revealed secret; publishing
    it completes exactly the attested CET."""
    failures = verify_announcement(ann)
    if failures:
        raise ValueError(f"unusable announcement: {failures}")
    # Strict integers: int() truncation let step=120.9 attest
    # step 120 and a float payout attest its floor, silently --
    # the revealed secret binds the truncated outcome, not the
    # one the operator named.
    for name, value in (("step", step), ("price_bps", price_bps),
                        ("user_sats", user_sats), ("hp_sats", hp_sats)):
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{name} {value!r} is not an integer")
    if user_sats < 0 or hp_sats < 0:
        raise ValueError("payout satoshis cannot be negative")
    if not 0 <= step < OUTCOME_COUNT:
        raise ValueError(
            f"step {step} outside the {GRID_STEPS}-step grid "
            f"plus tails {TAIL_BELOW_FLOOR_STEP}/"
            f"{TAIL_ABOVE_CAP_STEP}")
    cls, gv = announcement_grid(ann)
    if price_bps != price_bps_for_step(step, cls, gv):
        raise ValueError(f"price_bps {price_bps} does not match step "
                         f"{step} on the announced {cls} grid v{gv} "
                         "(tails carry only their exact sentinel)")
    x, oracle_pk = _even_secret(oracle_secret)
    k, nonce_pk = _even_secret(nonce_secret)
    if oracle_pk.hex() != ann["oracle_pubkey"]:
        raise ValueError("oracle secret does not match the announcement")
    if nonce_pk.hex() != ann["nonce_pubkey"]:
        raise ValueError("nonce secret does not match the announcement")
    message = cet_message(bytes.fromhex(ann["vault_id"]), step,
                          price_bps, user_sats, hp_sats)
    e = outcome_challenge(ann, message)
    s = (k + e * x) % bip340._N
    if s == 0:
        raise RuntimeError("attestation secret is zero; refusing "
                           "before the burn")
    secret_hex = s.to_bytes(32, "big").hex()
    # Self-check before the burn: s*G must be the outcome point
    # the parties pre-signed under. The secret has not left the
    # process yet, so a failure here burns nothing.
    if not verify_attestation(ann, message, secret_hex):
        raise RuntimeError("attestation self-check failed; "
                           "refusing before the burn")
    # Burn (recording outcome + secret) before returning: after
    # this, the attestation is recoverable from the registry even
    # if this process dies before the caller saves the output.
    return _burn_nonce(registry_path, ann, step, price_bps,
                       user_sats, hp_sats, message, secret_hex)


def verify_attestation(ann, message, secret_hex):
    """True iff secret*G is the outcome adaptor point for `message`
    under this announcement -- i.e. the secret completes that CET
    and (by the challenge binding) no other step's."""
    try:
        s = int.from_bytes(bytes.fromhex(secret_hex), "big")
    except ValueError:
        return False
    if not 1 <= s <= bip340._N - 1:
        return False
    point = bip340._point_mul(s)
    prefix = b"\x02" if point[1] % 2 == 0 else b"\x03"
    compressed = (prefix + point[0].to_bytes(32, "big")).hex()
    return compressed == outcome_adaptor_point(ann, message)
