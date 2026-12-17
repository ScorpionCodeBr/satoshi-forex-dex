# Bonded Hedge Provider capacity registry (V1_RULER slice B10,
# DECISIONS.md sections 21 and 25 prerequisite 1).
#
# EMULATION / DESIGN CODE. No real funds, no network, no mainnet.
# Section 21 decided that funding utilisation is "authenticated,
# bonded HP capacity per currency and leverage class, never
# caller-asserted", and section 25 named the missing registry as
# the reason the kinked curve could not be wired: a capacity
# argument passed per call is asserted utilisation in disguise.
# This module is that registry, with its limits stated where they
# bite rather than in a footnote.
#
# What is authenticated here, exactly:
#
# * A capacity commitment is signed with the HP's BIP340 key over
#   every field that matters (currency, class, capacity, bond
#   outpoint, validity window, sequence, mining-fee cap). A field
#   changed after signing fails verification.
# * The bond is a named UTXO checked through an injected chain
#   view at registration AND again at every reservation: unspent,
#   owned by the signing key, confirmed, and worth at least the HP
#   lock the committed capacity implies. No chain view, no
#   capacity -- the registry fails closed instead of trusting a
#   caller. One outpoint backs at most one live commitment, so the
#   same coins cannot be pledged to two currencies.
# * Sequence numbers are strictly increasing per HP key, so an old
#   commitment cannot be replayed after a newer one, and revocation
#   is itself a signed, sequenced statement.
#
# What this does NOT prove, stated plainly: a bond UTXO on today's
# Bitcoin is proof of funds at check time, not a slashable lock.
# Without a covenant or an escrow the HP can move the coins the
# block after any check; re-checking at reservation narrows the
# window, it does not close it. Capacity here is therefore an
# authenticated, funds-backed *offer*, and the vault's own funded
# 2-of-2 output remains the only collateral that actually secures
# a holder. Utilisation derived from offers can still be gamed by
# an HP who pledges, lets the rate fall, and walks away -- the
# cost of that game is the capital it must show, not a slash.
# A slashable bond is a reopening trigger (mature covenant or
# escrow design), not a claim made here.
#
# Prices: bond value needs a BTC price. ``price_cents_per_btc`` is
# an explicit argument that the wired motor must take from the
# authenticated oracle round; this registry authenticates
# signatures and UTXOs, not the price it is handed, and records
# the price used on every check so a wrong price is auditable.
#
# Classes: "2x" (HP lock 100% of notional) and "1.5x" (200%) are
# accounted separately, as section 21 decided. Accounting a 1.5x
# offer does not wire the 1.5x vault: the lifecycle CET grid,
# engine journal and L1 terms still assume equal sides, which
# stays a named remaining bit of B10.

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import funding_curve  # noqa: E402
# Direct bip340 import, never oracle.bip340: the suite imports
# oracle/oracle.py as top-level `oracle`, so the package path
# fails in full discovery (found at hard integration 7).
from bip340 import schnorr_sign, schnorr_verify  # noqa: E402

# HP lock as percent of notional, per class (DECISIONS.md 21).
CLASS_LOCK_PERCENT = {"2x": 100, "1.5x": 200}

COMMITMENT_FIELDS = (
    "hp_pubkey", "currency", "leverage_class", "capacity_cents",
    "bond_txid", "bond_vout", "valid_from", "valid_until",
    "sequence", "mining_cap_sat_vb",
)
REVOCATION_FIELDS = ("hp_pubkey", "sequence", "revokes_sequence")

SATS_PER_BTC = 100_000_000


class CapacityError(ValueError):
    pass


def _canonical_hash(kind, fields, payload):
    body = {name: payload[name] for name in fields}
    text = kind + ":" + json.dumps(body, sort_keys=True,
                                   separators=(",", ":"))
    return hashlib.sha256(text.encode()).digest()


def _require_int(name, value, minimum=None):
    if not isinstance(value, int) or isinstance(value, bool):
        raise CapacityError(f"{name} must be int")
    if minimum is not None and value < minimum:
        raise CapacityError(f"{name} must be >= {minimum}")
    return value


def sign_commitment(secret, commitment):
    """Sign a commitment dict in place of the HP (test/design keys
    only; a real HP signs on its own machine). Returns a copy."""
    signed = dict(commitment)
    digest = _canonical_hash("sfd-hp-capacity-v1",
                             COMMITMENT_FIELDS, signed)
    signed["signature"] = schnorr_sign(secret, digest,
                                       b"\x00" * 32).hex()
    return signed


def sign_revocation(secret, revocation):
    signed = dict(revocation)
    digest = _canonical_hash("sfd-hp-capacity-revoke-v1",
                             REVOCATION_FIELDS, signed)
    signed["signature"] = schnorr_sign(secret, digest,
                                       b"\x00" * 32).hex()
    return signed


def _verify(kind, fields, payload):
    try:
        pubkey = bytes.fromhex(payload["hp_pubkey"])
        signature = bytes.fromhex(payload["signature"])
    except (KeyError, TypeError, ValueError):
        return False
    if set(payload) != set(fields) | {"signature"}:
        return False  # exact field set: no smuggled unsigned fields
    return schnorr_verify(pubkey, _canonical_hash(kind, fields,
                                                  payload), signature)


def required_bond_sats(capacity_cents, leverage_class,
                       price_cents_per_btc):
    """Satoshis the bond must show: the HP lock the committed
    capacity implies at the stated price, rounded up. This covers
    the lock, not future top-ups -- a -30% roll asks the HP for 60
    per 100 notional more (DECISIONS.md 25), which no inception
    bond in the gapping asset honestly pre-funds, and the registry
    must not imply otherwise."""
    if leverage_class not in CLASS_LOCK_PERCENT:
        raise CapacityError(f"unknown leverage class {leverage_class!r}")
    _require_int("capacity_cents", capacity_cents, 1)
    _require_int("price_cents_per_btc", price_cents_per_btc, 1)
    lock_cents = capacity_cents * CLASS_LOCK_PERCENT[leverage_class]
    numerator = lock_cents * SATS_PER_BTC
    denominator = 100 * price_cents_per_btc
    return -(-numerator // denominator)


class BondedCapacityRegistry:
    """Signed, funds-backed HP capacity offers and reservations.

    ``chain_view(txid, vout)`` must return a dict with ``sats``,
    ``owner_pubkey`` (hex x-only), ``confirmations`` and ``spent``,
    or None for an unknown outpoint. In emulation the tests inject
    a labelled fake; the wired motor injects the real chain view.
    Passing no chain view is refused at construction: a registry
    that cannot check bonds is asserted utilisation with extra
    steps.
    """

    def __init__(self, chain_view, min_confirmations=6):
        if chain_view is None:
            raise CapacityError(
                "a chain view is required: unchecked capacity is "
                "caller-asserted utilisation (DECISIONS.md 21/25)")
        self._chain_view = chain_view
        self.min_confirmations = _require_int(
            "min_confirmations", min_confirmations, 1)
        self._commitments = {}    # (hp_pubkey, sequence) -> record
        self._last_sequence = {}  # hp_pubkey -> int
        self._reservations = {}   # vault_id -> record
        self.journal = []         # every check, with the price used

    # ------------------------------------------------------ bonds
    def _check_bond(self, commitment, price_cents_per_btc, when):
        utxo = self._chain_view(commitment["bond_txid"],
                                commitment["bond_vout"])
        needed = required_bond_sats(commitment["capacity_cents"],
                                    commitment["leverage_class"],
                                    price_cents_per_btc)
        ok = bool(utxo) and not utxo.get("spent") \
            and utxo.get("owner_pubkey") == commitment["hp_pubkey"] \
            and utxo.get("confirmations", 0) >= self.min_confirmations \
            and utxo.get("sats", 0) >= needed
        self.journal.append({
            "event": "bond_check", "when": when, "ok": ok,
            "hp_pubkey": commitment["hp_pubkey"],
            "sequence": commitment["sequence"],
            "price_cents_per_btc": price_cents_per_btc,
            "required_bond_sats": needed,
            "seen_sats": (utxo or {}).get("sats"),
        })
        return ok

    # ------------------------------------------------ commitments
    def register(self, commitment, *, now, price_cents_per_btc):
        if not _verify("sfd-hp-capacity-v1", COMMITMENT_FIELDS,
                       commitment):
            raise CapacityError("commitment signature or field set "
                                "invalid")
        c = commitment
        if c["leverage_class"] not in CLASS_LOCK_PERCENT:
            raise CapacityError("unknown leverage class")
        if not isinstance(c["currency"], str) or not c["currency"]:
            raise CapacityError("currency must be a non-empty string")
        for name in ("capacity_cents", "bond_vout", "valid_from",
                     "valid_until", "sequence", "mining_cap_sat_vb"):
            _require_int(name, c[name])
        _require_int("capacity_cents", c["capacity_cents"], 1)
        _require_int("mining_cap_sat_vb", c["mining_cap_sat_vb"], 1)
        if c["valid_until"] <= c["valid_from"]:
            raise CapacityError("validity window is empty")
        if not c["valid_from"] <= now < c["valid_until"]:
            raise CapacityError("commitment not live at registration")
        if c["sequence"] <= self._last_sequence.get(c["hp_pubkey"], -1):
            raise CapacityError("sequence replay or regression")
        outpoint = (c["bond_txid"], c["bond_vout"])
        for record in self._commitments.values():
            other = record["commitment"]
            if record["live"] and (other["bond_txid"],
                                   other["bond_vout"]) == outpoint:
                raise CapacityError(
                    "bond outpoint already pledged: the same coins "
                    "cannot back two commitments")
        if not self._check_bond(c, price_cents_per_btc, "register"):
            raise CapacityError("bond UTXO does not back the "
                                "committed capacity")
        self._last_sequence[c["hp_pubkey"]] = c["sequence"]
        self._commitments[(c["hp_pubkey"], c["sequence"])] = {
            "commitment": dict(c), "live": True}
        self.journal.append({"event": "register", "now": now,
                             "hp_pubkey": c["hp_pubkey"],
                             "sequence": c["sequence"]})
        return (c["hp_pubkey"], c["sequence"])

    def revoke(self, revocation, *, now):
        if not _verify("sfd-hp-capacity-revoke-v1", REVOCATION_FIELDS,
                       revocation):
            raise CapacityError("revocation signature or field set "
                                "invalid")
        hp = revocation["hp_pubkey"]
        if revocation["sequence"] <= self._last_sequence.get(hp, -1):
            raise CapacityError("sequence replay or regression")
        record = self._commitments.get(
            (hp, revocation["revokes_sequence"]))
        if record is None or not record["live"]:
            raise CapacityError("nothing live to revoke")
        self._last_sequence[hp] = revocation["sequence"]
        record["live"] = False
        # Existing reservations are grandfathered: revocation stops
        # new mints against the offer, it cannot un-fund a vault.
        self.journal.append({"event": "revoke", "now": now,
                             "hp_pubkey": hp,
                             "revokes": revocation["revokes_sequence"]})

    # ------------------------------------------------- utilisation
    def _live(self, currency, leverage_class, now):
        return [r for r in self._commitments.values() if r["live"]
                and r["commitment"]["currency"] == currency
                and r["commitment"]["leverage_class"] == leverage_class
                and r["commitment"]["valid_from"] <= now
                < r["commitment"]["valid_until"]]

    def _reserved_cents(self, currency, leverage_class,
                        hp_pubkey=None, sequence=None):
        return sum(r["notional_cents"]
                   for r in self._reservations.values()
                   if r["currency"] == currency
                   and r["leverage_class"] == leverage_class
                   and (hp_pubkey is None
                        or r["hp_pubkey"] == hp_pubkey)
                   and (sequence is None
                        or r["commitment_sequence"] == sequence))

    def utilisation_bps(self, currency, leverage_class, *, now):
        """Reserved over live bonded capacity, in bp, or None when
        no live capacity exists (no capacity is not 0% utilisation;
        it is a paused mint). Grandfathered reservations can push
        this above 10,000 after an expiry or revocation, which is
        exactly the section 25 shrink condition, not an error."""
        capacity = sum(r["commitment"]["capacity_cents"]
                       for r in self._live(currency, leverage_class,
                                           now))
        if capacity == 0:
            return None
        reserved = self._reserved_cents(currency, leverage_class)
        return reserved * 10_000 // capacity

    def funding_quote_bps(self, currency, leverage_class, *, now):
        """Decided capped kinked rate at current authenticated
        utilisation, or None when minting must pause (no live
        capacity, or utilisation above 100%: quantity adjusts,
        never a fee past the 12% cap)."""
        utilisation = self.utilisation_bps(currency, leverage_class,
                                           now=now)
        if utilisation is None or \
                funding_curve.mint_paused_at_funding_cap(utilisation):
            return None
        return funding_curve.kinked_funding_rate_bps(utilisation)

    # ------------------------------------------------ reservations
    def reserve(self, vault_id, currency, leverage_class,
                notional_cents, *, now, price_cents_per_btc,
                hp_pubkey=None):
        """Reserve one bilateral vault against one HP offer.

        The bond is re-checked at reservation time (the coins may
        have moved since registration -- see the module limit).
        The funding rate returned is the post-reservation rate:
        marginal demand pays the utilisation it creates, so a mint
        cannot sneak in at the pre-mint rate and leave the kink to
        the next holder. Deterministic choice: the live offer with
        the most free capacity that fits, ties by pubkey.
        """
        _require_int("notional_cents", notional_cents, 1)
        if vault_id in self._reservations:
            raise CapacityError("vault already reserved")
        candidates = []
        for record in self._live(currency, leverage_class, now):
            c = record["commitment"]
            free = c["capacity_cents"] - self._reserved_cents(
                currency, leverage_class, c["hp_pubkey"],
                c["sequence"])
            if free >= notional_cents and (hp_pubkey is None
                                           or c["hp_pubkey"] == hp_pubkey):
                candidates.append((free, c["hp_pubkey"], c))
        if not candidates:
            raise CapacityError(
                "no live bonded capacity fits: mint pauses, the fee "
                "does not rise past the cap (DECISIONS.md 21/25)")
        candidates.sort(key=lambda item: (-item[0], item[1]))
        commitment = next(
            (c for _free, _hp, c in candidates
             if self._check_bond(c, price_cents_per_btc, "reserve")),
            None)
        if commitment is None:
            raise CapacityError(
                "no bond still backs its offer at reservation time")
        self._reservations[vault_id] = {
            "vault_id": vault_id, "currency": currency,
            "leverage_class": leverage_class,
            "notional_cents": notional_cents,
            "hp_pubkey": commitment["hp_pubkey"],
            "commitment_sequence": commitment["sequence"],
            "mining_cap_sat_vb": commitment["mining_cap_sat_vb"],
            "reserved_at": now,
        }
        utilisation = self.utilisation_bps(currency, leverage_class,
                                           now=now)
        rate = funding_curve.kinked_funding_rate_bps(utilisation)
        hp_bps, fund_bps = funding_curve.funding_split_bps(rate)
        assert hp_bps + fund_bps == rate
        self.assert_conserved(now)
        return {**self._reservations[vault_id],
                "utilisation_bps_after": utilisation,
                "funding_rate_bps": rate,
                "funding_hp_bps": hp_bps,
                "funding_fund_bps": fund_bps}

    # --------------------------------------------------- public views
    def live_capacity_cents(self, currency, leverage_class, *, now):
        """Live bonded capacity, integer cents (0 when none)."""
        return sum(r["commitment"]["capacity_cents"]
                   for r in self._live(currency, leverage_class, now))

    def reserved_cents(self, currency, leverage_class):
        """All reservations, live or grandfathered, integer cents."""
        return self._reserved_cents(currency, leverage_class)

    def reservation(self, vault_id):
        record = self._reservations.get(vault_id)
        return dict(record) if record is not None else None

    def transfer(self, vault_id, successor_vault_id, *, now):
        """Move a reservation to a roll successor, grandfathered.

        A roll is continuation, not a new mint: the same signed
        commitment, cap and notional carry even if the offer has
        since expired or been revoked, and no bond re-check can
        strand a funded vault mid-roll (the funded 2-of-2 output
        is the collateral; the bond was an offer check)."""
        if vault_id not in self._reservations:
            raise CapacityError("unknown vault reservation")
        if successor_vault_id in self._reservations \
                or successor_vault_id == vault_id:
            raise CapacityError("successor already reserved")
        record = self._reservations.pop(vault_id)
        record = {**record, "vault_id": successor_vault_id}
        self._reservations[successor_vault_id] = record
        self.journal.append({"event": "transfer", "now": now,
                             "vault_id": vault_id,
                             "successor_vault_id": successor_vault_id})
        self.assert_conserved(now)
        return dict(record)

    def release(self, vault_id, *, now):
        """Settlement or shrink frees the reservation. Releasing an
        unknown vault is an error, never a silent no-op."""
        if vault_id not in self._reservations:
            raise CapacityError("unknown vault reservation")
        record = self._reservations.pop(vault_id)
        self.journal.append({"event": "release", "now": now,
                             "vault_id": vault_id})
        return record

    def assert_conserved(self, now):
        """No HP is reserved beyond the capacity it ever committed
        for that currency and class, live or grandfathered."""
        committed = {}
        for record in self._commitments.values():
            c = record["commitment"]
            key = (c["hp_pubkey"], c["currency"], c["leverage_class"])
            committed[key] = committed.get(key, 0) \
                + c["capacity_cents"]
        reserved = {}
        for r in self._reservations.values():
            key = (r["hp_pubkey"], r["currency"], r["leverage_class"])
            reserved[key] = reserved.get(key, 0) + r["notional_cents"]
            assert r["notional_cents"] > 0
        for key, cents in reserved.items():
            assert cents <= committed.get(key, 0), (key, cents)
