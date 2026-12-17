# B10 wired economics motor (DECISIONS.md 21/22/25/32).
#
# EMULATION in one process, offline: no real funds, no mainnet, no
# token, no transaction built or broadcast. This is the wiring the
# bonded registry and the capped pass-through were built for, and
# the only place their inputs become authenticated rather than
# caller-asserted:
#
# * Mint reserves bonded HP capacity FIRST, priced off the round
#   being booked (bond re-checked by the registry at reservation),
#   and refuses a spotless round or |divergence| over 10% before
#   anything books. No capacity, no mint: quantity adjusts, the fee
#   never rises past the 12% cap. A booking rejection releases the
#   reservation and journals no wiring event (the booking ledger
#   already records the refusal).
# * Funding accrues in the insurance journal's own funding_accrual
#   shape at the capped kink on registry utilisation (reserved over
#   live bonded capacity per currency/class). The governance 800 bp
#   bound is untouched; the legacy accrual a keeper transition
#   journals after a funding accrual to the same instant is
#   zero-elapsed and charges nothing. If every offer has expired or
#   been revoked under a grandfathered vault, effective capacity is
#   the reserved cents themselves: utilisation 100%, the 12% cap,
#   never a free vault and never a blocked exit.
# * At a roll the holder settles the payable in full (floor-20%
#   fund, remainder HP), then reimburses the CET and roll mining
#   fees capped at the signed commitment's rate; above the cap the
#   HP bears its own fee choice. At redeem the existing keeper path
#   settles the payable from user proceeds and the final CET
#   surcharge is journaled the same way. Shapes follow the engine
#   entry: any top-up is the top-up roll shape, otherwise the
#   withdrawal shape; a zero HP CET leg is the floor CET.
# * M8 reads spot from the booked signed round inside insurance.py;
#   this module only pre-checks the mint pause so a paused mint
#   burns no round and no reservation.
#
# The wiring journal is hash-chained and is what makes replay mean
# something: from_dict reloads engine+insurance through their own
# strict loaders, rebuilds the registry by replaying signed
# commitments, reservations, transfers and releases against an
# injected chain view, and at every funding accrual requires the
# journaled reserved/capacity to equal the registry state at that
# point and the insurance entry to match. Forged capacity that
# insurance arithmetic alone would accept fails here.
#
# Honest limits. The actual mining fee rate is a chain observation
# handed in by the keeper: the cap bounds what a lying rate can
# bill the holder, it does not authenticate the rate. Holder
# payments are ledger lines; no party is proven to have paid, and
# a holder who will not pay is the section 25 shrink case, not
# enforced here. Bond re-checks on load need a chain view that
# still shows the bonds; a moved bond fails the load loudly rather
# than silently trusting history. USD/EUR in BOTH classes (section
# 21): the class is pinned in the engine open, the reservation
# and funding utilisation are per currency and class (2x
# capacity never funds a 1.5x mint, or the reverse), the 1.5x
# bond is the registry's 200%-of-notional lock, and funding is
# charged on notional in both classes, so equal utilisation
# costs the holder the same sats and the 1.5x HP earns half the
# yield on its lock -- the decided trade, stated not hidden.
# default_leverage_class is the section 21 policy default, not
# a gate. BRL stays outside the wired motor (declared limit):
# it executes at its live leg, so M8 there would price the
# wrong gap. One keeper, one process.

import copy
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import engine  # noqa: E402
import funding_curve  # noqa: E402
import hp_capacity  # noqa: E402
import insurance  # noqa: E402

WIRING_VERSION = 1
WIRING_KIND = "sfd_economics_wiring"
GENESIS = "0" * 64
_DOMAIN = b"sfd-economics-wiring-v1\n"
_SPOT = {"USD": "btc_usd_spot_cents", "EUR": "btc_eur_spot_cents"}
_TWAP = {"USD": "btc_usd_twap_cents", "EUR": "btc_eur_derived_cents"}


class WiringError(Exception):
    pass


# DECISIONS.md section 21 class-switch threshold: fund coverage
# below 2.5% of supply defaults new vaults to 1.5x.
FUND_COVERAGE_CLASS_SWITCH_BPS = 250


def default_leverage_class(*, mature, fund_coverage_bps=None):
    """The section 21 DEFAULT class for a new vault.

    1.5x for new/thin currencies and whenever fund coverage is
    below 2.5% of supply (or unknown: an unmeasured fund is not
    a fund at target); 2x only for a mature currency with the
    fund at or above the threshold. This is a default, not a
    hard gate, and no gate is added here: section 21 decided a
    default and a mandatory class was rejected, so an explicit
    leverage_class in the vault terms (open_vault) remains
    possible in either direction -- the bonded capacity of the
    chosen class still has to exist, which is the real quantity
    constraint. Callers who want the policy pass this result
    into open_vault; the motor never silently overrides terms.
    """
    if not isinstance(mature, bool):
        raise WiringError("mature must be a boolean")
    if fund_coverage_bps is not None and (
            not isinstance(fund_coverage_bps, int)
            or isinstance(fund_coverage_bps, bool)
            or fund_coverage_bps < 0):
        raise WiringError(
            "fund_coverage_bps must be a non-negative integer "
            "or None (unknown)")
    if not mature or fund_coverage_bps is None \
            or fund_coverage_bps < FUND_COVERAGE_CLASS_SWITCH_BPS:
        return "1.5x"
    return "2x"


def _hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_DOMAIN + json.dumps(
        body, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode()).hexdigest()


class WiredMotor:
    """Engine + insurance keeper + bonded registry, one journal."""

    def __init__(self, chain_view):
        self.engine = engine.Engine()
        self.keeper = insurance.InsuranceKeeper(self.engine)
        self.registry = hp_capacity.BondedCapacityRegistry(chain_view)
        self._journal = []

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    def _append(self, body):
        entry = {"seq": len(self._journal),
                 "prev_hash": self._journal[-1]["entry_hash"]
                 if self._journal else GENESIS, **body}
        entry["entry_hash"] = _hash(entry)
        self._journal.append(entry)
        return entry

    # ---------------------------------------------------------- inputs
    def register_capacity(self, commitment, *, now, price_cents_per_btc):
        self.registry.register(commitment, now=now,
                               price_cents_per_btc=price_cents_per_btc)
        return copy.deepcopy(self._append({
            "kind": "register", "commitment": copy.deepcopy(commitment),
            "now": now, "price_cents_per_btc": price_cents_per_btc}))

    def revoke_capacity(self, revocation, *, now):
        self.registry.revoke(revocation, now=now)
        return copy.deepcopy(self._append({
            "kind": "revoke", "revocation": copy.deepcopy(revocation),
            "now": now}))

    def open_vault(self, vault_id, **terms):
        if terms.get("currency") not in _SPOT:
            raise WiringError(
                "wired motor is USD/EUR only, in both leverage "
                "classes (module limits); BRL executes at its "
                "live leg and is not silently approximated")
        return self.engine.open_vault(vault_id, **terms)

    def _round_prices(self, currency, rnd):
        if not isinstance(rnd, dict):
            raise WiringError("round is not an object")
        twap, spot = rnd.get(_TWAP[currency]), rnd.get(_SPOT[currency])
        if not all(isinstance(v, int) and not isinstance(v, bool)
                   and v > 0 for v in (twap, spot)):
            raise WiringError(
                "round carries no signed spot pair; the wired motor "
                "refuses caller-asserted divergence, before booking")
        return twap, spot

    # ------------------------------------------------------------ mint
    def mint(self, vault_id, rnd, *, stress_fired, breaker_active, now,
             leverage_class=None):
        # The class comes from the vault terms pinned at open;
        # a caller may restate it, never change it.
        state = self.engine.vault(vault_id)
        if state is None:
            raise WiringError(f"vault {vault_id!r} is not open")
        pinned = state.get("leverage_class", "2x")
        if leverage_class is not None and leverage_class != pinned:
            raise WiringError(
                f"mint class {leverage_class!r} is not the "
                f"vault's pinned class {pinned!r}; terms do not "
                "change at mint, and the other class's bonded "
                "capacity funds nothing here")
        leverage_class = pinned
        currency = state["currency"]
        twap, spot = self._round_prices(currency, rnd)
        divergence = funding_curve.signed_divergence_bps(twap, spot)
        if abs(divergence) > funding_curve.DIVERGENCE_MINT_PAUSE_BPS:
            raise WiringError(
                f"signed divergence {divergence} bp exceeds the 10% "
                "mint pause (DECISIONS.md 21); round not burned")
        reservation = self.registry.reserve(
            vault_id, currency, leverage_class, state["mint_cents"],
            now=now, price_cents_per_btc=twap,
            # The reservation must be the vault's own HP: x-only
            # registry key against the compressed engine key body.
            hp_pubkey=state["hp_pubkey"][2:])
        try:
            result = self.keeper.mint(
                vault_id, rnd, stress_fired=stress_fired,
                breaker_active=breaker_active, now=now)
        except Exception:
            self.registry.release(vault_id, now=now)
            raise
        if not result.applied:
            self.registry.release(vault_id, now=now)
            return result
        m8 = self.keeper.charge_divergence_fee(result.engine_entry)
        self._append({
            "kind": "mint", "vault_id": vault_id, "currency": currency,
            "leverage_class": leverage_class,
            "notional_cents": state["mint_cents"], "now": now,
            "price_cents_per_btc": twap,
            "hp_pubkey": reservation["hp_pubkey"],
            "commitment_sequence": reservation["commitment_sequence"],
            "mining_cap_sat_vb": reservation["mining_cap_sat_vb"],
            "utilisation_bps_after": reservation["utilisation_bps_after"],
            "funding_rate_bps": reservation["funding_rate_bps"],
            "engine_journal_seq": result.engine_entry["seq"],
            "divergence_insurance_seq":
                m8["seq"] if m8 is not None else None})
        return result

    # --------------------------------------------------------- funding
    def accrue_funding(self, vault_id, now):
        record = self.registry.reservation(vault_id)
        if record is None:
            raise WiringError(
                f"vault {vault_id!r} has no bonded reservation; "
                "funding utilisation would be asserted")
        currency, cls = record["currency"], record["leverage_class"]
        reserved = self.registry.reserved_cents(currency, cls)
        live = self.registry.live_capacity_cents(currency, cls, now=now)
        capacity = live if live > 0 else reserved
        entry = self.keeper.accrue_funding(
            vault_id, now, leverage_class=cls,
            reserved_cents=reserved, capacity_cents=capacity)
        self._append({
            "kind": "funding_accrual", "vault_id": vault_id,
            "now": now, "reserved_cents": reserved,
            "capacity_cents": capacity, "live_capacity_cents": live,
            "insurance_seq": entry["seq"]})
        return entry

    # ----------------------------------------------------- roll/redeem
    def _surcharge(self, engine_entry, record, shape, actual):
        return self.keeper.charge_mining_surcharge(
            engine_entry, shape=shape,
            actual_fee_rate_sat_vb=actual,
            cap_fee_rate_sat_vb=record["mining_cap_sat_vb"],
            hp_id=record["hp_pubkey"])

    def roll(self, vault_id, successor_vault_id, rnd, *, stress_fired,
             breaker_active, now, actual_fee_rate_sat_vb,
             keeper_id=None):
        record = self.registry.reservation(vault_id)
        if record is None:
            raise WiringError("roll without a bonded reservation")
        self._round_prices(record["currency"], rnd)
        self.accrue_funding(vault_id, now)
        settled = self.keeper.settle_funding(
            vault_id, hp_id=record["hp_pubkey"])
        result = self.keeper.roll(
            vault_id, successor_vault_id, rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now, keeper_id=keeper_id)
        if not result.applied:
            # Accrual and its settlement stand: the holder paid for
            # elapsed time, the vault continues unrolled.
            return result
        entry = result.engine_entry
        cet = "cet_floor_1in_1out" if entry["hp_sats"] == 0 \
            else "cet_1in_2out"
        shape = "roll_topup_3in_1out" if (
            entry["user_top_up_sats"] or entry["hp_top_up_sats"]) \
            else "roll_withdraw_2in_2out"
        surcharges = [self._surcharge(entry, record, s,
                                      actual_fee_rate_sat_vb)
                      for s in (cet, shape)]
        self.registry.transfer(vault_id, successor_vault_id, now=now)
        self._append({
            "kind": "roll", "vault_id": vault_id,
            "successor_vault_id": successor_vault_id, "now": now,
            "engine_journal_seq": entry["seq"],
            "funding_settlement_seq":
                settled["seq"] if settled is not None else None,
            "surcharge_seqs": [s["seq"] for s in surcharges],
            "actual_fee_rate_sat_vb": actual_fee_rate_sat_vb})
        return result

    def redeem(self, vault_id, rnd, *, stress_fired, breaker_active,
               now, actual_fee_rate_sat_vb):
        record = self.registry.reservation(vault_id)
        if record is None:
            raise WiringError("redeem without a bonded reservation")
        self._round_prices(record["currency"], rnd)
        self.accrue_funding(vault_id, now)
        result = self.keeper.redeem(
            vault_id, rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            hp_id=record["hp_pubkey"])
        if not result.applied:
            return result
        entry = result.engine_entry
        m8 = self.keeper.charge_divergence_fee(entry)
        cet = "cet_floor_1in_1out" if entry["hp_sats"] == 0 \
            else "cet_1in_2out"
        surcharge = self._surcharge(entry, record, cet,
                                    actual_fee_rate_sat_vb)
        self.registry.release(vault_id, now=now)
        self._append({
            "kind": "redeem", "vault_id": vault_id, "now": now,
            "engine_journal_seq": entry["seq"],
            "divergence_insurance_seq":
                m8["seq"] if m8 is not None else None,
            "surcharge_seqs": [surcharge["seq"]],
            "actual_fee_rate_sat_vb": actual_fee_rate_sat_vb})
        return result

    def gap_settle(self, vault_id, rnd, *, stress_fired,
                   breaker_active, now):
        """Below-floor exit: funding accrues and stays unpaid per
        section 19, no M8 and no mining surcharge are collected
        from a holder already short of the peg, reservation frees."""
        record = self.registry.reservation(vault_id)
        if record is None:
            raise WiringError("gap settlement without a reservation")
        self.accrue_funding(vault_id, now)
        result = self.keeper.gap_settle(
            vault_id, rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)
        if not result.applied:
            return result
        self.registry.release(vault_id, now=now)
        self._append({"kind": "gap_settlement", "vault_id": vault_id,
                      "now": now,
                      "engine_journal_seq":
                          result.engine_entry["seq"]})
        return result

    # ---------------------------------------------------- serialization
    def to_dict(self):
        return {"version": WIRING_VERSION, "kind": WIRING_KIND,
                "insurance": self.keeper.to_dict(),
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data, chain_view):
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "insurance", "journal"} \
                or data["version"] != WIRING_VERSION \
                or data["kind"] != WIRING_KIND \
                or not isinstance(data["journal"], list):
            raise WiringError("wiring state is not the writer shape")
        motor = cls(chain_view)
        motor.keeper = insurance.InsuranceKeeper.from_dict(
            data["insurance"])
        motor.engine = motor.keeper.engine
        ins = {e["seq"]: e for e in motor.keeper.journal}
        for raw in data["journal"]:
            if not isinstance(raw, dict) \
                    or raw.get("seq") != len(motor._journal) \
                    or raw.get("prev_hash") != (
                        motor._journal[-1]["entry_hash"]
                        if motor._journal else GENESIS) \
                    or raw.get("entry_hash") != _hash(raw):
                raise WiringError("wiring journal chain does not recompute")
            motor._replay(raw, ins)
            motor._journal.append(copy.deepcopy(raw))
        return motor

    def _replay(self, e, ins):
        kind = e.get("kind")
        try:
            if kind == "register":
                self.registry.register(
                    e["commitment"], now=e["now"],
                    price_cents_per_btc=e["price_cents_per_btc"])
            elif kind == "revoke":
                self.registry.revoke(e["revocation"], now=e["now"])
            elif kind == "mint":
                state = self.engine.vault(e["vault_id"])
                if state is None \
                        or state.get("leverage_class", "2x") \
                        != e["leverage_class"] \
                        or state["currency"] != e["currency"] \
                        or state["mint_cents"] != e["notional_cents"]:
                    raise WiringError(
                        "mint class/currency/notional do not match "
                        "the engine terms pinned at open")
                r = self.registry.reserve(
                    e["vault_id"], e["currency"], e["leverage_class"],
                    e["notional_cents"], now=e["now"],
                    price_cents_per_btc=e["price_cents_per_btc"])
                for field in ("hp_pubkey", "commitment_sequence",
                              "mining_cap_sat_vb",
                              "utilisation_bps_after",
                              "funding_rate_bps"):
                    if r[field] != e[field]:
                        raise WiringError(
                            f"mint reservation {field} does not "
                            "recompute from the registry")
            elif kind == "funding_accrual":
                record = self.registry.reservation(e["vault_id"])
                if record is None:
                    raise WiringError("accrual with no reservation")
                reserved = self.registry.reserved_cents(
                    record["currency"], record["leverage_class"])
                live = self.registry.live_capacity_cents(
                    record["currency"], record["leverage_class"],
                    now=e["now"])
                capacity = live if live > 0 else reserved
                if (reserved, capacity, live) != (
                        e["reserved_cents"], e["capacity_cents"],
                        e["live_capacity_cents"]):
                    raise WiringError(
                        "funding capacity does not equal registry "
                        "state at that point: asserted utilisation")
                entry = ins.get(e["insurance_seq"])
                if entry is None or entry["kind"] != "funding_accrual" \
                        or entry["vault_id"] != e["vault_id"] \
                        or entry["reserved_cents"] != reserved \
                        or entry["capacity_cents"] != capacity \
                        or entry["checkpoint_after"] != e["now"]:
                    raise WiringError(
                        "insurance funding entry does not match the "
                        "registry-checked accrual")
            elif kind == "roll":
                self._check_surcharges(e, ins)
                self.registry.transfer(e["vault_id"],
                                       e["successor_vault_id"],
                                       now=e["now"])
            elif kind == "redeem":
                self._check_surcharges(e, ins)
                self.registry.release(e["vault_id"], now=e["now"])
            elif kind == "gap_settlement":
                if self.registry.reservation(e["vault_id"]) is None:
                    raise WiringError("gap with no reservation")
                self.registry.release(e["vault_id"], now=e["now"])
            else:
                raise WiringError(f"unknown wiring kind {kind!r}")
        except hp_capacity.CapacityError as exc:
            raise WiringError(f"registry replay refuses: {exc}") from exc
        except (KeyError, TypeError) as exc:
            raise WiringError(f"malformed wiring entry: {exc}") from exc

    def _check_surcharges(self, e, ins):
        record = self.registry.reservation(e["vault_id"])
        if record is None:
            raise WiringError("settlement with no reservation")
        for seq in e["surcharge_seqs"]:
            entry = ins.get(seq)
            if entry is None or entry["kind"] != "mining_surcharge" \
                    or entry["cap_fee_rate_sat_vb"] \
                    != record["mining_cap_sat_vb"] \
                    or entry["hp_id"] != record["hp_pubkey"] \
                    or entry["actual_fee_rate_sat_vb"] \
                    != e["actual_fee_rate_sat_vb"] \
                    or entry["engine_journal_seq"] \
                    != e["engine_journal_seq"]:
                raise WiringError(
                    "surcharge cap/HP does not match the signed "
                    "commitment behind the reservation")
