# SFD Phase 2 stress-tier booking rule (keeper ledger).
#
# Why this module exists. attestation_v2.validate_round_v2 can
# judge one signed v2 round -- normal (5-of-7) vs stress (6-of-7)
# tier proven by which pinned key verifies, 900s window exactly in
# a stress hour, minting paused and every other purpose
# stress-tier-only while the circuit breaker is active -- but a
# verdict nobody books against enforces nothing. Until now no
# keeper-side record said "this vault settled under this round",
# "this normal-tier round was presented during a breaker and
# refused", or "this round already booked and cannot book again".
# This ledger is that record: the vault's oracle set is pinned
# first (both tier public keys under oracle_set_id, from the
# vault terms), then every booking attempt against a pinned vault
# is judged against the PINNED keys -- never caller-supplied
# keys -- and appended to a hash-chained, append-only entry list,
# booked or rejected. A rejected attempt is preserved as audit
# evidence, not silently dropped: the normal-tier settlement
# presented during a breaker is exactly the event an auditor
# later wants to see, with the keeper's stress/breaker readings
# and the failure list recorded next to it.
#
# The rules, in one place:
# - Pin before booking. Booking against an unpinned vault raises
#   BookingError and records nothing: there is no pinned oracle
#   set to judge against, so an entry would be meaningless.
#   Re-pinning a vault with identical terms is idempotent (no
#   new entry); re-pinning with different terms is refused --
#   a vault's oracle set does not change under a live ledger.
# - The round's oracle_set_id must equal the pinned one, and the
#   round must pass validate_round_v2 under the pinned tier keys
#   for the stated purpose and the keeper's stress/breaker
#   readings. That is where the stress-tier rule bites: during a
#   breaker a normal-tier settlement/roll-check/amm_rate is
#   rejected, a mint is rejected at either tier, and a
#   stress-tier settlement books.
# - A round books once, period. The hash of the full canonical
#   round (signature included) may appear in at most one booked
#   entry in the whole ledger -- same vault or another, same
#   purpose or another. A rejected attempt does not burn the
#   round: a mint refused by the breaker pause may book when
#   presented again after the pause, freshness permitting.
# - Mint and settlement each book at most once per vault (a
#   vault is minted once and settles once); roll_check and
#   amm_rate may book repeatedly, with a distinct round each
#   time (a pool re-centres on many rounds over its life). A
#   rejected attempt does not consume the single use.
#
# Entries store the full round, so the ledger is self-contained
# audit evidence and from_dict does not trust labels: it
# re-derives every entry hash and chain link, re-checks pin
# uniqueness, and re-runs the whole booking evaluation for each
# booking entry against the state built from the entries before
# it, requiring the stored outcome, failures, tier and window to
# match the recomputation exactly. A forged "booked" over an
# invalid round, a forged "rejected" over a valid one, or any
# tampered field therefore fails to load even if the attacker
# recomputes the hash chain.
#
# Honest limits. This is a booking/policy rule for honest
# keepers, NOT an L1 lock: the normal 5-of-7 CET grid exists for
# every funded vault and stays spendable by five colluding
# oracles during a breaker; nothing here makes that grid
# unspendable (same limit attestation_v2 states). The
# stress_fired / breaker_active readings are keeper-supplied
# context recorded for audit, not proven by the ledger -- a
# keeper that lies about the breaker gets a self-consistent
# ledger of the lie, which is why the readings are recorded
# rather than hidden. The pin is the keeper's record of the
# vault terms; this module does not derive oracle_set_id from
# the keys or check the pin against an on-chain vault, and the
# pinned currency is bookkeeping only (a v2 round carries no
# currency field, so no round-to-currency check is possible
# here). One keeper, one in-memory ledger: no consensus, no
# replication, no persistence or fsync discipline (to_dict /
# from_dict is the serialization boundary; storing it safely is
# the caller's problem), and no defence against a keeper that
# forks or truncates its own ledger -- the hash chain detects
# tampering with a presented copy, it does not anchor one.
# Booking a round here moves no coins and completes no CET by
# itself; the consumers are engine.py (mint/redeem/roll) and
# bound_amm.py (AMM genesis/re-centring), each of which owns a
# ledger and requires every booked entry to be consumed by its
# own journal. The pin is vault-shaped (vault_id + currency):
# bound_amm.py pins its pool under that shape (pool id as
# vault_id, pair label as currency) rather than forking the
# ledger format, which keeps one stored shape for both.
#
# Signet/test design only. No mainnet, no token, no real funds.

import copy
import hashlib
import json
import re
from dataclasses import dataclass

import attestation_v2

LEDGER_VERSION = 1
LEDGER_KIND = "sfd_booking_ledger"
GENESIS_PREV_HASH = "0" * 64
# Purposes that book at most once per vault; roll_check and
# amm_rate repeat with distinct rounds.
SINGLE_USE_PURPOSES = ("mint", "settlement")

# Circuit breaker derivation (2026-12-17 audit P0-4): a
# BTC/USD TWAP move strictly over 20% between signed
# rounds recorded in the ledger whose TWAP ends are at
# most one hour apart activates the breaker for 3600 s
# from the later round's TWAP end. Only rounds whose
# recorded evaluation verified the signature under a
# pinned key count -- a forged crash round triggers
# nothing, while a signed round rejected for its tier
# during the breaker is exactly the evidence that the
# breaker is on.
BREAKER_WINDOW_SECONDS = 3600
BREAKER_DURATION_SECONDS = 3600


def round_observation(rnd):
    """(twap_end, btc_usd_twap_cents) of a round, or None
    when either field is not a strict positive int."""
    if not isinstance(rnd, dict):
        return None
    end, price = rnd.get("twap_end"), rnd.get("btc_usd_twap_cents")
    if type(end) is not int or type(price) is not int \
            or end < 0 or price <= 0:
        return None
    return end, price


def breaker_trigger_times(observations):
    """Trigger times of the derived circuit breaker over
    (twap_end, price) observations: for each observation,
    a move strictly over 20% against any other observation
    at most BREAKER_WINDOW_SECONDS earlier (same TWAP end
    with a conflicting signed price included) triggers at
    the later TWAP end. Exact integer arithmetic, the
    stress_twap 20% rule: abs(new-ref) * 5 > ref."""
    ordered = sorted(set(observations))
    triggers = []
    for i, (end, price) in enumerate(ordered):
        for ref_end, ref_price in ordered[:i + 1]:
            if (ref_end, ref_price) == (end, price):
                continue
            if 0 <= end - ref_end <= BREAKER_WINDOW_SECONDS \
                    and abs(price - ref_price) * 5 > ref_price:
                triggers.append(end)
                break
    return triggers


def derived_breaker_active(observations, now):
    """Whether the derived breaker covers now:
    [trigger, trigger + 3600) for some trigger."""
    return any(t <= now < t + BREAKER_DURATION_SECONDS
               for t in breaker_trigger_times(observations))

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_ENTRY_DOMAIN = b"sfd-booking-v1\n"
_ROUND_DOMAIN = b"sfd-booking-round-v1\n"

_PIN_FIELDS = {"seq", "prev_hash", "kind", "vault_id", "currency",
               "oracle_set_id", "tier_pubkeys", "entry_hash"}
_BOOKING_FIELDS = {"seq", "prev_hash", "kind", "vault_id", "purpose",
                   "stress_fired", "breaker_active", "booked_at",
                   "round", "round_hash", "tier", "window_seconds",
                   "outcome", "failures", "entry_hash"}


class BookingError(Exception):
    """Caller error or unloadable ledger (never a booking verdict:
    a well-formed attempt against a pinned vault is recorded as
    booked/rejected, not raised)."""


@dataclass(frozen=True)
class BookingResult:
    """Outcome of one recorded booking attempt."""

    booked: bool
    failures: tuple
    seq: int
    entry_hash: str
    tier: str | None
    window_seconds: int | None
    round_hash: str


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def round_hash(rnd):
    """Hash of the full canonical round, signature included: the
    replay identity. Two presentations of the same signed round
    hash identically whatever key order they arrived in."""
    return hashlib.sha256(_ROUND_DOMAIN + _canonical(rnd)).hexdigest()


def _normalize_round(rnd):
    """JSON round-trip a presented round into canonical shape.

    The ledger stores, hashes and judges exactly this normalized
    copy, so what from_dict re-judges later is byte-for-byte the
    artifact that was judged at booking time (tuple/list and key
    order differences in the caller's dict cannot make a stored
    ledger unloadable). A round that is not strict JSON at all
    cannot be recorded as self-contained evidence: caller error.
    """
    if not isinstance(rnd, dict):
        raise BookingError(
            f"round is not an object ({type(rnd).__name__})")
    try:
        return json.loads(_canonical(rnd))
    except (TypeError, ValueError) as exc:
        raise BookingError(
            f"round does not canonicalize as strict JSON: {exc}") from exc


def _check_name(value, label):
    if not isinstance(value, str) or not value.strip():
        raise BookingError(f"{label} is not a non-empty string")
    return value


def _normalize_tier_pubkeys(tier_pubkeys):
    """Pinned tier keys as {tier: lowercase 64-hex}, fail-closed:
    exactly the two tiers, each a 32-byte bytes value or canonical
    lowercase 64-hex string, and the two keys distinct (one key
    wearing both tier labels would make the stress tier a
    relabel of the normal tier)."""
    if not isinstance(tier_pubkeys, dict) \
            or set(tier_pubkeys) != set(attestation_v2.TIER_THRESHOLDS):
        raise BookingError(
            "tier_pubkeys must map exactly the tiers "
            f"{sorted(attestation_v2.TIER_THRESHOLDS)} to pinned keys")
    normalized = {}
    for tier in sorted(tier_pubkeys):
        key = tier_pubkeys[tier]
        if isinstance(key, (bytes, bytearray)) and len(key) == 32:
            normalized[tier] = bytes(key).hex()
        elif isinstance(key, str) and _HEX64_RE.match(key):
            normalized[tier] = key
        else:
            raise BookingError(
                f"tier_pubkeys[{tier!r}] is not 32 bytes or canonical "
                "lowercase 64-hex")
    if len(set(normalized.values())) != len(normalized):
        raise BookingError("tier pubkeys are not distinct")
    return normalized


def _check_pin_terms(vault_id, currency, oracle_set_id, tier_pubkeys):
    _check_name(vault_id, "vault_id")
    _check_name(currency, "currency")
    if not isinstance(oracle_set_id, str) \
            or not _HEX64_RE.match(oracle_set_id):
        raise BookingError(
            "oracle_set_id is not canonical lowercase 64-hex")
    return _normalize_tier_pubkeys(tier_pubkeys)


class BookingLedger:
    """Append-only booking ledger for one keeper (see header)."""

    def __init__(self):
        self._entries = []
        self._pins = {}            # vault_id -> pin terms dict
        self._pin_seqs = {}        # vault_id -> pin entry seq
        self._booked_rounds = set()        # round_hash, ledger-wide
        self._single_use_done = set()      # (vault_id, purpose)

    def __len__(self):
        return len(self._entries)

    @property
    def entries(self):
        """Deep copy of the entry chain, oldest first."""
        return copy.deepcopy(self._entries)

    # -- pinning ----------------------------------------------------

    def pin_vault(self, vault_id, currency, oracle_set_id,
                  tier_pubkeys):
        """Pin a vault's oracle set; returns the pin entry's seq.

        Identical re-pin is idempotent (returns the original seq,
        appends nothing); different terms for the same vault_id
        raise BookingError. Malformed terms raise BookingError
        and record nothing.
        """
        keys = _check_pin_terms(vault_id, currency, oracle_set_id,
                                tier_pubkeys)
        terms = {"currency": currency, "oracle_set_id": oracle_set_id,
                 "tier_pubkeys": keys}
        existing = self._pins.get(vault_id)
        if existing is not None:
            if existing == terms:
                return self._pin_seqs[vault_id]
            raise BookingError(
                f"vault {vault_id!r} is already pinned with different "
                "terms; a vault's oracle set does not change under a "
                "live ledger")
        entry = self._append({
            "kind": "pin", "vault_id": vault_id, "currency": currency,
            "oracle_set_id": oracle_set_id, "tier_pubkeys": keys})
        self._pins[vault_id] = terms
        self._pin_seqs[vault_id] = entry["seq"]
        return entry["seq"]

    # -- booking ----------------------------------------------------

    def book(self, rnd, *, vault_id, purpose, stress_fired,
             breaker_active, now):
        """Judge and record one booking attempt; returns
        BookingResult. Every well-formed attempt against a pinned
        vault appends an entry, booked or rejected. Caller errors
        raise BookingError and record nothing: unpinned vault,
        unknown purpose, non-boolean stress/breaker readings,
        non-integer now, or a round that is not strict JSON.
        """
        pin = self._pins.get(vault_id) if isinstance(vault_id, str) \
            else None
        if pin is None:
            raise BookingError(
                f"vault {vault_id!r} is not pinned; pin its oracle "
                "set before booking against it")
        if purpose not in attestation_v2.PURPOSES:
            raise BookingError(
                f"purpose {purpose!r} is not one of "
                f"{list(attestation_v2.PURPOSES)}")
        if not isinstance(stress_fired, bool) \
                or not isinstance(breaker_active, bool):
            raise BookingError(
                "stress_fired/breaker_active must be booleans from "
                "the keeper's own reading")
        if not isinstance(now, int) or isinstance(now, bool) or now < 0:
            raise BookingError("now is not a non-negative integer")
        rnd = _normalize_round(rnd)
        failures, verdict = self._evaluate(
            rnd, vault_id=vault_id, pin=pin, purpose=purpose,
            stress_fired=stress_fired, breaker_active=breaker_active,
            now=now)
        booked = not failures
        entry = self._append({
            "kind": "booking", "vault_id": vault_id,
            "purpose": purpose, "stress_fired": stress_fired,
            "breaker_active": breaker_active, "booked_at": now,
            "round": rnd, "round_hash": round_hash(rnd),
            "tier": verdict.tier,
            "window_seconds": verdict.window_seconds,
            "outcome": "booked" if booked else "rejected",
            "failures": list(failures)})
        if booked:
            self._apply_booked(vault_id, purpose, entry["round_hash"])
        return BookingResult(
            booked=booked, failures=tuple(failures), seq=entry["seq"],
            entry_hash=entry["entry_hash"], tier=verdict.tier,
            window_seconds=verdict.window_seconds,
            round_hash=entry["round_hash"])

    def signed_observations(self, vault_id=None, *,
                            before_seq=None, booked_at_or_before=None):
        """(twap_end, price) of every recorded booking round
        whose evaluation verified its signature under the
        pinned keys (header: booked rounds and signed
        rejections alike; forged or wrong-set rounds never
        count). Optionally only one vault, only entries
        before a seq (replay prefix), or only attempts
        booked at or before a time."""
        observations = []
        for entry in self._entries:
            if entry["kind"] != "booking":
                continue
            if vault_id is not None \
                    and entry["vault_id"] != vault_id:
                continue
            if before_seq is not None \
                    and entry["seq"] >= before_seq:
                continue
            if booked_at_or_before is not None \
                    and entry["booked_at"] > booked_at_or_before:
                continue
            if entry["tier"] not in ("normal", "stress"):
                continue
            if any(f.startswith("signature")
                   or f.startswith("threshold_tier")
                   or "oracle_set_id does not match" in f
                   for f in entry["failures"]):
                continue
            observation = round_observation(entry["round"])
            if observation is not None:
                observations.append(observation)
        return observations

    def derived_breaker_active(self, now, *, vault_id=None,
                               candidate_round=None,
                               before_seq=None):
        """Breaker state at now derived from this ledger's
        signed rounds (plus a candidate round being
        presented, whose signature the booking evaluation
        is about to judge -- a forged candidate can only
        get itself rejected, never recorded as signed
        evidence)."""
        observations = self.signed_observations(
            vault_id, before_seq=before_seq,
            booked_at_or_before=None if before_seq is not None
            else now)
        candidate = round_observation(candidate_round)
        if candidate is not None:
            observations.append(candidate)
        return derived_breaker_active(observations, now)

    def preview(self, rnd, *, vault_id, purpose, stress_fired,
                breaker_active, now):
        """Booking failures without recording (audit P6 quote
        validation: signature, tier, freshness, set, replay)."""
        pin = self._pins.get(vault_id) if isinstance(vault_id, str) else None
        if pin is None:
            return (f"vault {vault_id!r} is not pinned",)
        try:
            rnd = _normalize_round(rnd)
        except Exception as exc:
            return (str(exc),)
        return self._evaluate(rnd, vault_id=vault_id, pin=pin,
                              purpose=purpose,
                              stress_fired=stress_fired,
                              breaker_active=breaker_active,
                              now=now)[0]

    def _evaluate(self, rnd, *, vault_id, pin, purpose, stress_fired,
                  breaker_active, now):
        """All booking failures for one attempt against the state
        built so far, plus the attestation verdict. Shared by
        book() and from_dict() so a stored entry is re-judged by
        exactly the code that judged it live. Failure strings are
        static text (no repr of caller values) so recomputation
        is byte-stable."""
        failures = []
        if rnd.get("oracle_set_id") != pin["oracle_set_id"]:
            failures.append(
                "round oracle_set_id does not match the pinned "
                "oracle set for this vault")
        verdict = attestation_v2.validate_round_v2(
            rnd,
            {tier: bytes.fromhex(key)
             for tier, key in pin["tier_pubkeys"].items()},
            purpose=purpose, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)
        failures.extend(verdict.failures)
        if round_hash(rnd) in self._booked_rounds:
            failures.append(
                "round already booked: a round books once, for one "
                "vault and one purpose (replay refused)")
        if purpose in SINGLE_USE_PURPOSES \
                and (vault_id, purpose) in self._single_use_done:
            failures.append(
                f"{purpose} already booked for this vault: mint and "
                "settlement each book at most once per vault")
        return tuple(failures), verdict

    def _apply_booked(self, vault_id, purpose, booked_round_hash):
        self._booked_rounds.add(booked_round_hash)
        if purpose in SINGLE_USE_PURPOSES:
            self._single_use_done.add((vault_id, purpose))

    def _append(self, body):
        entry = {"seq": len(self._entries),
                 "prev_hash": self._entries[-1]["entry_hash"]
                 if self._entries else GENESIS_PREV_HASH,
                 **body}
        entry["entry_hash"] = _entry_hash(entry)
        self._entries.append(entry)
        return entry

    # -- serialization ----------------------------------------------

    def to_dict(self):
        return {"version": LEDGER_VERSION, "kind": LEDGER_KIND,
                "entries": copy.deepcopy(self._entries)}

    @classmethod
    def from_dict(cls, data):
        """Strict load: shape, chain hashes/links, pin uniqueness,
        and a full re-evaluation of every booking entry against
        the state before it. Anything a live ledger could not
        have produced raises BookingError."""
        if not isinstance(data, dict) \
                or set(data) != {"version", "kind", "entries"}:
            raise BookingError("ledger is not the exact writer shape")
        if data["version"] != LEDGER_VERSION \
                or isinstance(data["version"], bool) \
                or data["kind"] != LEDGER_KIND:
            raise BookingError("ledger version/kind mismatch")
        if not isinstance(data["entries"], list):
            raise BookingError("ledger entries is not a list")
        ledger = cls()
        for raw in data["entries"]:
            ledger._load_entry(raw)
        return ledger

    def _load_entry(self, raw):
        if not isinstance(raw, dict):
            raise BookingError("ledger entry is not an object")
        kind = raw.get("kind")
        fields = {"pin": _PIN_FIELDS,
                  "booking": _BOOKING_FIELDS}.get(kind)
        if fields is None or set(raw) != fields:
            raise BookingError(
                f"ledger entry kind/fields are not the writer's "
                f"({kind!r})")
        # Normalize through canonical JSON so nested key order in
        # the presented copy cannot change recomputed hashes or
        # failure strings; non-JSON values refuse here.
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise BookingError(
                f"ledger entry does not canonicalize: {exc}") from exc
        if entry["seq"] != len(self._entries) \
                or isinstance(entry["seq"], bool):
            raise BookingError("ledger entry seq breaks the chain order")
        expected_prev = self._entries[-1]["entry_hash"] \
            if self._entries else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise BookingError("ledger entry prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise BookingError("ledger entry_hash does not recompute")
        if kind == "pin":
            self._load_pin(entry)
        else:
            self._load_booking(entry)
        self._entries.append(entry)

    def _load_pin(self, entry):
        try:
            keys = _check_pin_terms(entry["vault_id"],
                                    entry["currency"],
                                    entry["oracle_set_id"],
                                    entry["tier_pubkeys"])
        except BookingError as exc:
            raise BookingError(f"stored pin is malformed: {exc}") \
                from exc
        if keys != entry["tier_pubkeys"]:
            raise BookingError("stored pin tier keys are not canonical")
        if entry["vault_id"] in self._pins:
            # A live ledger appends no second pin for a vault --
            # identical re-pin is idempotent, different terms
            # refuse -- so any second stored pin is forged.
            raise BookingError(
                "stored ledger pins one vault twice")
        self._pins[entry["vault_id"]] = {
            "currency": entry["currency"],
            "oracle_set_id": entry["oracle_set_id"],
            "tier_pubkeys": keys}
        self._pin_seqs[entry["vault_id"]] = entry["seq"]

    def _load_booking(self, entry):
        vault_id = entry["vault_id"]
        pin = self._pins.get(vault_id) if isinstance(vault_id, str) \
            else None
        if pin is None:
            raise BookingError(
                "stored booking names a vault with no earlier pin")
        if entry["purpose"] not in attestation_v2.PURPOSES \
                or not isinstance(entry["stress_fired"], bool) \
                or not isinstance(entry["breaker_active"], bool) \
                or not isinstance(entry["booked_at"], int) \
                or isinstance(entry["booked_at"], bool) \
                or entry["booked_at"] < 0 \
                or not isinstance(entry["round"], dict) \
                or entry["outcome"] not in ("booked", "rejected") \
                or not isinstance(entry["failures"], list) \
                or not all(isinstance(f, str)
                           for f in entry["failures"]):
            raise BookingError("stored booking fields are malformed")
        if entry["round_hash"] != round_hash(entry["round"]):
            raise BookingError("stored round_hash does not recompute")
        failures, verdict = self._evaluate(
            entry["round"], vault_id=vault_id, pin=pin,
            purpose=entry["purpose"],
            stress_fired=entry["stress_fired"],
            breaker_active=entry["breaker_active"],
            now=entry["booked_at"])
        expected_outcome = "rejected" if failures else "booked"
        if entry["outcome"] != expected_outcome \
                or entry["failures"] != list(failures) \
                or entry["tier"] != verdict.tier \
                or entry["window_seconds"] != verdict.window_seconds:
            raise BookingError(
                "stored booking outcome/failures/tier/window do not "
                "recompute: the label was forged or tampered with")
        if expected_outcome == "booked":
            self._apply_booked(vault_id, entry["purpose"],
                               entry["round_hash"])
