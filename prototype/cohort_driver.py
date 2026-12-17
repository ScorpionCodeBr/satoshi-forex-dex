# Driver-side cohort choice and pinning (slice A15 sub-item 3,
# audit C6/M4; DECISIONS.md section 33).
#
# Which driver, precisely. The driver that mints today is wp5.py:
# one single-oracle, per-vault announcement (vault id inside),
# a 301-step Rust setup, maturity created_at + 7 days to the
# second, 2x only (slice B10). A cohort vault is a different
# animal -- threshold tiers, a standardized 00:00 UTC maturity,
# a variable-length CET plan -- and its transaction layer is
# A15 sub-item 1, not this module. What this module is, and all
# it claims: the choice a minting driver makes before any
# transaction exists, wired into wp5.py as `pin-cohort`, plus
# the journal that makes the pin survive reopening. The
# variable-length pre-signing has landed (cohort_tx.rs) and
# wp5.py `setup` now consumes the pin recorded here through
# the Rust `cohort-setup` mode -- never the per-vault path,
# which would leak exactly the vault id the pin was made to
# protect, and with the uncovered cases (1.5x, a single-oracle
# secret, a re-timed creation, complete/roll) still refusing
# by name there. No code in this module builds a transaction.
#
# The choice, with no discretion left in it:
# - The maturity is derived from the mint time, not picked:
#   the first 00:00 UTC at least 7 days out
#   (threshold_cohort.cohort_maturity_for_mint), so the weekly
#   cycle of section 32 holds for a vault funded any day, and
#   the 8-day announcement lead means the cohort necessarily
#   existed before the vault did. A candidate for any other
#   maturity, announced late, announced after the mint, in the
#   wrong currency, carrying a vault id, with inconsistent
#   tiers, or signed under keys that are not the pinned tier
#   keys is refused by name. The pinned keys matter: an
#   announcement is signed by the key it carries, so without
#   them anyone with two DKGs invents a perfectly valid cohort.
# - Two DISTINCT valid signed sets for the one cohort (the
#   threshold signed a second pair) refuse as equivocation
#   evidence rather than picking the first arrival: only the
#   pinned set funds (section 33), and a driver that silently
#   chooses between two is how two vaults end up in two cohorts
#   with one name. Duplicates of one set dedupe.
# - The pin records the signed pair, the recomputed
#   cohort_set_id, currency, maturity, mint time and class, in
#   a hash-chained journal (one pin per vault key; an identical
#   re-pin is idempotent, a different one refuses). Reopening
#   replays the chain and re-verifies every pin from first
#   principles against tier keys the CALLER supplies again --
#   never keys read back out of the journal -- so a swapped
#   announcement, a swapped set id, or a re-dated mint does not
#   load. Honest bound, same as every journal here: an attacker
#   who rewrites the whole file and the caller's pinned keys is
#   outside what a hash chain can see; tampering with the
#   record alone is not.
# - A reveal is accepted only for the pinned cohort_set_id,
#   judged by threshold_cohort.verify_cohort_reveal (adaptor
#   point and BIP340 signature under the pinned announcement),
#   and the driver reports which bucket row of the vault's own
#   class plan it settles -- or that the bucket is outside the
#   band and no CET exists, the refund fallback, never a
#   clamped invention.
#
# Emulation, labelled: one process, caller-supplied candidates
# and clock; per-operator transport of the same material is
# oracle/cohort_transport.py. Privacy precisely: the tiers learn
# no vault id, entry, notional or party from this choice, and
# cannot single one vault out; funding amounts and timing stay
# public on chain. Non-singling-out by the oracle, not
# anonymity. Test only: no mainnet, no real funds, no token.

import copy
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from prototype.oracle import cohort_attestation as cohort  # noqa: E402
from prototype.oracle import threshold_cohort as tc  # noqa: E402

JOURNAL_VERSION = 1
JOURNAL_KIND = "sfd_cohort_pin_journal"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-cohort-pin-v1\n"
PIN_FIELDS = {"version", "kind", "vault_key", "currency",
              "maturity", "minted_at", "leverage_class",
              "cohort_set_id", "signed_announcements"}
_ENTRY_FIELDS = PIN_FIELDS | {"seq", "prev_hash", "entry_hash"}


class CohortDriverError(ValueError):
    pass


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _announcements(signed_pair):
    return {t: signed_pair[t]["announcement"]
            for t in ("normal", "stress")}


def _candidate_failures(signed_pair, *, currency, maturity, now,
                        tier_pubkeys):
    failures = tc.verify_signed_cohort_set(signed_pair, tier_pubkeys)
    if failures:
        return failures
    anns = _announcements(signed_pair)
    for tier, ann in anns.items():
        if ann["currency"] != currency:
            failures.append(f"{tier}: currency {ann['currency']} "
                            f"is not the vault's {currency}")
        if ann["maturity"] != maturity:
            failures.append(
                f"{tier}: maturity {ann['maturity']} is not the "
                f"cohort this mint funds against ({maturity}); "
                "the maturity is derived from the mint time, "
                "not chosen")
        if ann["announced_at"] > now:
            failures.append(f"{tier}: announced after the mint; "
                            "a cohort that did not exist before "
                            "the vault is a per-vault event")
    return failures


def choose_cohort(candidates, *, vault_key, currency, now,
                  tier_pubkeys, leverage_class="2x"):
    """The one pin a mint at `now` may fund against, or a refusal
    naming every candidate's failures.

    `candidates` is a list of {tier: signed announcement} pairs
    however they arrived (transport, board, file); arrival order
    decides nothing. `tier_pubkeys` are the caller's pinned
    compressed tier keys."""
    if not isinstance(vault_key, str) or not vault_key:
        raise CohortDriverError("vault_key is not a non-empty string")
    if currency not in cohort.CURRENCIES:
        raise CohortDriverError(f"unknown currency {currency!r}")
    try:
        cohort.require_leverage_class(leverage_class)
        maturity = tc.cohort_maturity_for_mint(now)
    except ValueError as exc:
        raise CohortDriverError(str(exc)) from exc
    if not isinstance(candidates, list) or not candidates:
        raise CohortDriverError(
            "no cohort candidates; a mint with no announced "
            "cohort waits, it does not fall back to a per-vault "
            "event")
    usable, refused = {}, []
    for index, signed_pair in enumerate(candidates):
        failures = _candidate_failures(
            signed_pair, currency=currency, maturity=maturity,
            now=now, tier_pubkeys=tier_pubkeys)
        if failures:
            refused.append(f"candidate {index}: {failures}")
            continue
        set_id = tc.cohort_set_id(_announcements(signed_pair))
        usable.setdefault(set_id, copy.deepcopy(signed_pair))
    if not usable:
        raise CohortDriverError(
            f"no usable cohort for {currency} maturing "
            f"{maturity}: " + "; ".join(refused))
    if len(usable) > 1:
        raise CohortDriverError(
            f"{len(usable)} distinct valid signed sets for the "
            f"one {currency} cohort maturing {maturity} "
            f"({sorted(usable)}): the threshold signed a second "
            "pair, which is equivocation evidence, not a menu; "
            "refusing to fund until it is explained")
    set_id, signed_pair = next(iter(usable.items()))
    pin = {"version": JOURNAL_VERSION, "kind": "sfd_cohort_pin",
           "vault_key": vault_key, "currency": currency,
           "maturity": maturity, "minted_at": now,
           "leverage_class": leverage_class,
           "cohort_set_id": set_id,
           "signed_announcements": signed_pair}
    failures = verify_pin(pin, tier_pubkeys)
    if failures:
        raise CohortDriverError(f"chosen pin does not verify: "
                                f"{failures}")
    return pin


def verify_pin(pin, tier_pubkeys):
    """Failure strings; empty = the pin a driver could have made.

    Independent of the chooser's scan: shape, schedule re-derived
    from the recorded mint time, signatures under the caller's
    pinned tier keys, set id recomputed from the announcements
    actually stored. This is what reopening runs, so a record
    edited after the fact is judged by the same rules as a
    candidate on the wire."""
    if not isinstance(pin, dict) or set(pin) != PIN_FIELDS:
        return ["pin fields are not the writer's"]
    failures = []
    if pin.get("version") != JOURNAL_VERSION \
            or isinstance(pin.get("version"), bool) \
            or pin.get("kind") != "sfd_cohort_pin":
        failures.append("version/kind mismatch")
    if not isinstance(pin.get("vault_key"), str) \
            or not pin.get("vault_key"):
        failures.append("vault_key is not a non-empty string")
    if pin.get("currency") not in cohort.CURRENCIES:
        failures.append(f"currency {pin.get('currency')!r} unknown")
    if pin.get("leverage_class") not in cohort.LEVERAGE_CLASSES:
        failures.append(f"leverage class "
                        f"{pin.get('leverage_class')!r} unknown")
    minted_at = pin.get("minted_at")
    if not isinstance(minted_at, int) or isinstance(minted_at, bool) \
            or minted_at <= 0:
        return failures + ["minted_at is not a positive integer"]
    maturity = tc.cohort_maturity_for_mint(minted_at)
    if pin.get("maturity") != maturity:
        failures.append(
            f"maturity {pin.get('maturity')!r} is not the cohort "
            f"a mint at {minted_at} funds against ({maturity})")
    signed_pair = pin.get("signed_announcements")
    failures += _candidate_failures(
        signed_pair, currency=pin.get("currency"),
        maturity=maturity, now=minted_at, tier_pubkeys=tier_pubkeys)
    if not failures and pin.get("cohort_set_id") \
            != tc.cohort_set_id(_announcements(signed_pair)):
        failures.append("cohort_set_id does not recompute from "
                        "the stored announcements; the pin was "
                        "swapped or edited")
    return failures


class CohortPinJournal:
    """Hash-chained pins, one per vault key, replayed on load."""

    def __init__(self):
        self._entries = []
        self._pins = {}

    def pin(self, vault_key):
        found = self._pins.get(vault_key)
        return copy.deepcopy(found) if found is not None else None

    def __len__(self):
        return len(self._entries)

    def record(self, pin, tier_pubkeys):
        """Append a verified pin. Identical re-pin idempotent; a
        different pin for one vault key refuses -- the cohort a
        vault funded against does not change under it."""
        failures = verify_pin(pin, tier_pubkeys)
        if failures:
            raise CohortDriverError(f"pin does not verify: {failures}")
        existing = self._pins.get(pin["vault_key"])
        if existing is not None:
            if existing == pin:
                return copy.deepcopy(existing)
            raise CohortDriverError(
                f"vault {pin['vault_key']!r} is already pinned to "
                f"cohort {existing['cohort_set_id']}; refusing "
                f"the different pin {pin['cohort_set_id']}")
        entry = {"seq": len(self._entries),
                 "prev_hash": self._entries[-1]["entry_hash"]
                 if self._entries else GENESIS_PREV_HASH,
                 **copy.deepcopy(pin)}
        entry["entry_hash"] = _entry_hash(entry)
        self._entries.append(entry)
        self._pins[pin["vault_key"]] = copy.deepcopy(pin)
        return copy.deepcopy(pin)

    def to_dict(self):
        return {"version": JOURNAL_VERSION, "kind": JOURNAL_KIND,
                "entries": copy.deepcopy(self._entries)}

    @classmethod
    def from_dict(cls, data, tier_pubkeys):
        """Strict replay: chain order, hashes, and every pin
        re-verified against the caller's pinned tier keys. A
        swapped announcement, set id, mint date or class -- with
        or without a recomputed entry hash -- does not load,
        because the pin itself is re-judged, not just its hash."""
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "entries"} \
                or data.get("version") != JOURNAL_VERSION \
                or isinstance(data.get("version"), bool) \
                or data.get("kind") != JOURNAL_KIND \
                or not isinstance(data.get("entries"), list):
            raise CohortDriverError("journal is not the exact "
                                    "writer shape")
        journal = cls()
        for raw in data["entries"]:
            if not isinstance(raw, dict) or set(raw) != _ENTRY_FIELDS:
                raise CohortDriverError("journal entry fields are "
                                        "not the writer's")
            try:
                entry = json.loads(_canonical(raw))
            except (TypeError, ValueError) as exc:
                raise CohortDriverError(
                    f"journal entry does not canonicalize: {exc}"
                ) from exc
            if entry["seq"] != len(journal._entries) \
                    or isinstance(entry["seq"], bool):
                raise CohortDriverError("journal seq breaks the "
                                        "chain order")
            expected = journal._entries[-1]["entry_hash"] \
                if journal._entries else GENESIS_PREV_HASH
            if entry["prev_hash"] != expected \
                    or entry["entry_hash"] != _entry_hash(entry):
                raise CohortDriverError(
                    "journal hash chain does not recompute; the "
                    "record was edited after the pin")
            pin = {k: entry[k] for k in PIN_FIELDS}
            journal.record(pin, tier_pubkeys)
            if journal._entries[-1] != entry:
                raise CohortDriverError("journal entry does not "
                                        "replay as written")
        return journal


def accept_reveal(pin, reveal, *, tier_pubkeys, p0_cents,
                  mint_cents):
    """Judge a reveal against the pin and the vault's own plan.

    Returns the settled row (bucket, representative, shares,
    tier) or, when the attested bucket is outside the class
    band, a no-CET verdict naming the refund fallback. A reveal
    for another set, event or bucket secret raises: a vault
    accepts the reveal of the cohort_set_id it pinned, or none."""
    failures = verify_pin(pin, tier_pubkeys)
    if failures:
        raise CohortDriverError(f"pin does not verify: {failures}")
    announcements = _announcements(pin["signed_announcements"])
    failures = tc.verify_cohort_reveal(reveal, announcements)
    if failures:
        raise CohortDriverError(f"reveal refused: {failures}")
    terms, plan = cohort.cohort_plan_for_terms(
        p0_cents, mint_cents, pin["leverage_class"])
    rows = {r["bucket"]: r for r in plan}
    bucket = reveal["bucket"]
    if bucket not in rows:
        return {"settled": False, "tier": reveal["tier"],
                "bucket": bucket,
                "price_cents":
                    cohort.bucket_representative_cents(bucket),
                "cohort_set_id": pin["cohort_set_id"],
                "reason": "attested bucket is outside the "
                          f"{pin['leverage_class']} band; no CET "
                          "exists for it and the refund fallback "
                          "is the exit, exactly the per-vault "
                          "semantics"}
    row = rows[bucket]
    assert row["user_sats"] + row["hp_sats"] == terms["total_sats"]
    return {"settled": True, "tier": reveal["tier"],
            "cohort_set_id": pin["cohort_set_id"],
            "total_sats": terms["total_sats"], **row}
