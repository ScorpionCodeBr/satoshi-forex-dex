# SFD v1.0 slice A13: the auto-roll keeper drives a chain roll.
#
# autoroll.AutoRollKeeper already decides, over the emulated
# engine, when a watched vault is due (+-30% trigger or maturity,
# from a booked signed round). Until this module nothing carried
# that decision to a chain: the regtest rolls of A3/A11 were
# rehearsal scripts that knew the step in advance, and no code
# said what happens when the counterparty will not co-sign.
#
# ChainKeeper is that missing policy layer, chain-agnostic on
# purpose. It owns one AutoRollKeeper plus an injected actions
# object with three methods --
#   settle_cet(registration, plan) -> dict
#   roll(registration, plan, cet) -> dict
#   refund(registration) -> dict
# -- so the regtest rehearsal (regtest/rehearse_keeper.py) binds
# them to a throwaway bitcoind plus the existing Rust transaction
# builders, the unit tests bind them to a recording fake, and no
# policy below can broadcast anything by itself. Every amount the
# actions report back is checked against the plan before the
# keeper records success: a chain result that does not match the
# planned CET/roll/refund amounts raises instead of being
# journaled as the roll that was asked for.
#
# The fallback table is the point of the slice, and it is NOT
# "refusal means refund". A refund returns the original
# collateral to each side; an attested CET pays the grid split.
# When the price fell, the hedge provider profits from the refund
# exactly by the amount the user loses, so a keeper that answered
# a co-sign refusal with a refund would let the refusing party
# choose its own exit and unwind the vault at par. DECISIONS.md
# section 25 already decided the economics (a vault whose HP does
# not top up settles at its CET and its supply burns) and section
# 29 the fee-market form (the fallback is settle, not a forced
# roll). This module implements that table:
# - attested CET + co-signature in time  -> CET, then roll;
# - attested CET + refusal, or silence past the deadline, or a
#   signature that arrives after it -> the CET settles alone,
#   supply burns in the ledger, no refund is ever broadcast;
# - no attestation at all (oracle silent) -> wait until the
#   pre-signed refund locktime, then broadcast the refund, the
#   only exit a 2-of-2 without an attestation has;
# - attested price outside the CET grid -> the tail CET
#   settles alone (301 below the floor: whole vault, booked in
#   the ledger as the gap settlement it is; 302 above the cap:
#   exactly the cap split, booked as a redeem). A tail never
#   rolls -- it carries no real reopening price -- and never
#   refunds: before the tails this case blocked with nothing
#   broadcast and the refund cliff behind it. Only a
#   non-positive (non-)price still blocks.
# CET-first ordering makes reneging safe: the CET confirms before
# the roll spends its payouts (the runbook order), so a party
# that promises to co-sign and then does not leaves both payouts
# in their owners' hands, never funds trapped in the 2-of-2.
#
# Timing is bounded by three clocks, whichever bites first: the
# co-sign timeout itself, the signed round's 600-second booking
# freshness (oracle.py FRESHNESS_SECONDS; a roll resolved after
# it could not be booked in the ledger at the price the chain
# used), and a safety margin before the refund locktime (a CET
# still unconfirmed then races a refund the party who profits
# from unwinding at par can bump at will, DECISIONS.md section
# 29). An automated co-signer answers in minutes; a party that
# is offline for hours gets the CET settlement, not a vault held
# open past its own evidence. If the deadline has already passed
# when the roll begins, there is no waiting period at all.
#
# Who pays, every line of the plan: the CET miner fee comes out
# of the HP share (the Rust CET shape; at the floor, where the HP
# share cannot carry fee plus dust, the CET is single-output and
# no existing roll builder can spend it, so the plan is
# settlement-only and says so). The roll miner fee is the HP's:
# inside the top-up outlay in the top-up shape, out of the
# withdrawal in the withdrawal shape, with the user's sub-dust
# rounding excess riding into the fee instead of vanishing, as
# in A11. Conservation is asserted when the plan is built, not
# trusted. Protocol fees are ledger numbers: the emulated engine
# charges the 0.10% redeem fee on a refusal settlement and
# records would-be fees on a roll, but no CET output collects a
# protocol fee on chain, and this module never claims otherwise.
# Whether an HP-refusal settlement should be fee-free was left to
# this slice (DECISIONS.md section 25): it is not, in v1.0,
# because a timeout proves nothing about who was silent -- an
# unsigned "refusal" and a manufactured timeout are
# indistinguishable here, so waiving the fee on either would pay
# 0.10% of the user payout to whoever learns to fake one. A
# signed refusal over an authenticated co-sign transport is the
# reopening trigger; no such transport exists yet.
#
# Chain terms are authoritative, the emulated engine is not. The
# Rust roll reopens at the CET step price, the engine at the
# exact attested price, so off-grid the two successors differ.
# On an exact step the keeper books the engine roll and checks
# its amounts against the chain plan; off-grid it records the
# divergence by name, unwatches the emulated lineage and keeps
# the chain registration, rather than booking a successor the
# chain did not open. The engine likewise has no refund
# transition: a refund is terminal in this journal and the watch
# is removed, while the emulated vault record stays open -- a
# named ledger gap, never silently reconciled.
#
# Honest limits. The co-sign response is a caller-supplied
# status ("signed" / "refused" / silence), not an interactive
# MuSig2 session over a transport, and in the rehearsal both
# test keys sign inside the Rust example, as in A3/A11. The CET
# attestation there is the rehearsal test oracle, not a
# threshold set or the signed round wired to the step. One
# keeper process, caller-supplied clock, no mempool watching, no
# fee bumping (A12 built the builder; firing it is driver work),
# no persistence discipline beyond the journal returned here.
# Regtest/test design only: no mainnet, no token, no real funds.

import copy
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import autoroll  # noqa: E402
import lifecycle  # noqa: E402
import oracle as oracle_module  # noqa: E402

COSIGN_TIMEOUT_SECONDS = 240
BOOKING_MARGIN_SECONDS = 60
REFUND_SAFETY_SECONDS = 3_600
P2TR_DUST_SATS = 330
REFUND_GRACE_SECONDS = 86_400  # maturity + 1 day, as wp5.py

_TXID = re.compile(r"^[0-9a-f]{64}$")
_ENTRY_DOMAIN = b"sfd-keeper-chain-v1\n"


class KeeperChainError(Exception):
    """Caller error, an unplannable roll, or a chain result that
    does not match the plan it was asked to execute."""


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _require_int(name, value, minimum=0):
    if not _is_int(value) or value < minimum:
        raise KeeperChainError(
            f"{name} is not an integer >= {minimum}: {value!r}")
    return value


def _price_cents(currency, rnd):
    if not isinstance(rnd, dict):
        return None
    field = ("btc_usd_twap_cents" if currency == "USD"
             else "btc_eur_derived_cents")
    price = rnd.get(field)
    return price if _is_int(price) else None


def plan_roll(state, price_cents, *, cet_fee_sats, roll_fee_sats):
    """The exact chain plan for settling `state` (an engine vault
    record) at an attested price, or None for a non-positive
    price. A tail price plans its tail CET, settlement-only.

    Amounts follow the Rust builders: CET fee out of the HP
    share, successor collateral at the CET step price, roll fee
    the HP's. Shapes: "top_up", "withdrawal", or
    "settlement_only" with the reason named (floor CET with no
    HP output, sub-dust top-up/withdrawal, exact funding no
    builder spends). Conservation is asserted, never trusted."""
    cet_fee_sats = _require_int("cet_fee_sats", cet_fee_sats, 1)
    roll_fee_sats = _require_int("roll_fee_sats", roll_fee_sats, 1)
    cls = state.get("leverage_class", "2x")
    if type(price_cents) is int and price_cents <= 0:
        return None
    cet = lifecycle.outcome_for_price(state["p0_cents"],
                                      state["mint_cents"],
                                      state["total_sats"],
                                      price_cents, cls,
                                      state.get("grid_version", 1))
    new_collateral = lifecycle.collateral_sats(cet["price_cents"],
                                               state["mint_cents"])
    plan = {
        "attested_price_cents": price_cents,
        "step": cet["step"], "step_price_cents": cet["price_cents"],
        "exact_step": cet["price_cents"] == price_cents,
        "user_sats": cet["user_sats"], "hp_sats": cet["hp_sats"],
        "cet_fee_sats": cet_fee_sats,
        "roll_fee_sats": roll_fee_sats,
        "leverage_class": cls,
        "grid_version": state.get("grid_version", 1),
        "new_collateral_sats_per_side": new_collateral,
        # Successor keeps the class: 2C_new total at 2x,
        # 3C_new at 1.5x. user_excess stays against C_new.
        "new_total_sats": lifecycle.total_collateral_sats(
            new_collateral, cls),
        "user_excess_sats": cet["user_sats"] - new_collateral,
        "top_up_outlay_sats": 0, "withdrawal_sats": 0,
        "settlement_only_reason": None,
    }
    if lifecycle.is_tail_step(cet["step"]):
        # Settlement-only by construction: the successor fields
        # above are boundary figures (a tail's price_cents is
        # the edge it crossed), never a reopening anyone may
        # build. Outputs follow the same fee/dust rules as a
        # grid CET: 301 is single-output (HP 0), 302 pays the
        # cap split with the fee out of the HP share.
        if cet["hp_sats"] < cet_fee_sats + P2TR_DUST_SATS:
            plan.update(hp_output_sats=0,
                        user_output_sats=state["total_sats"]
                        - max(cet_fee_sats, cet["hp_sats"]))
        else:
            plan.update(user_output_sats=cet["user_sats"],
                        hp_output_sats=cet["hp_sats"] - cet_fee_sats)
        plan.update(shape="settlement_only",
                    settlement_only_reason=(
                        f"tail outcome {cet['step']}: the attested "
                        "price is outside the grid and a tail "
                        "carries no real reopening price; the tail "
                        "CET settles alone, never rolls, never "
                        "refunds"))
        return plan
    if cet["hp_sats"] < cet_fee_sats + P2TR_DUST_SATS:
        # The Rust CET is single-output here (fee out of the
        # whole vault); both roll builders spend two payouts.
        plan.update(shape="settlement_only",
                    hp_output_sats=0,
                    # Rust cet_effective_fee_sats: the sub-dust HP
                    # share is absorbed into the fee, never paid.
                    user_output_sats=state["total_sats"]
                    - max(cet_fee_sats, cet["hp_sats"]),
                    settlement_only_reason=(
                        "HP share cannot carry the CET fee plus dust; "
                        "the CET is single-output and no roll builder "
                        "spends it"))
        return plan
    plan["user_output_sats"] = cet["user_sats"]
    plan["hp_output_sats"] = cet["hp_sats"] - cet_fee_sats
    inputs = plan["user_output_sats"] + plan["hp_output_sats"]
    needed = plan["new_total_sats"] + roll_fee_sats
    if inputs < needed:
        outlay = needed - inputs
        if outlay < P2TR_DUST_SATS:
            plan.update(shape="settlement_only",
                        settlement_only_reason=(
                            f"top-up outlay {outlay} sats is below "
                            f"the {P2TR_DUST_SATS}-sat dust threshold; "
                            "reprice the fees or settle"))
            return plan
        plan.update(shape="top_up", top_up_outlay_sats=outlay)
        assert inputs + outlay == needed
    elif inputs > needed:
        withdrawal = inputs - needed
        if withdrawal < P2TR_DUST_SATS:
            plan.update(shape="settlement_only",
                        settlement_only_reason=(
                            f"withdrawal {withdrawal} sats is below "
                            f"the {P2TR_DUST_SATS}-sat dust threshold; "
                            "reprice the fees or settle"))
            return plan
        plan.update(shape="withdrawal", withdrawal_sats=withdrawal)
        assert inputs == needed + withdrawal
    else:
        plan.update(shape="settlement_only",
                    settlement_only_reason=(
                        "the two payouts fund the successor and fee "
                        "exactly; no existing builder spends that "
                        "shape"))
    return plan


def cosign_deadline(*, now, twap_end, refund_locktime,
                    timeout_seconds=COSIGN_TIMEOUT_SECONDS):
    """When silence stops being waiting and becomes settlement:
    the earliest of the timeout, the round's booking freshness
    minus a margin, and the refund locktime minus its safety
    margin. Never before `now` -- a deadline already passed
    means no waiting period, not a negative one."""
    now = _require_int("now", now)
    twap_end = _require_int("twap_end", twap_end)
    refund_locktime = _require_int("refund_locktime", refund_locktime)
    timeout_seconds = _require_int("timeout_seconds",
                                   timeout_seconds, 1)
    return max(now, min(
        now + timeout_seconds,
        twap_end + oracle_module.FRESHNESS_SECONDS
        - BOOKING_MARGIN_SECONDS,
        refund_locktime - REFUND_SAFETY_SECONDS))


class ChainKeeper:
    """AutoRollKeeper decisions executed through injected chain
    actions (see header). Register a watched vault's funding
    outpoint, check() rounds until due, begin() a roll on a fresh
    settlement round, resolve() the co-sign response, or
    expire() a vault no attestation ever arrived for."""

    def __init__(self, keeper, actions):
        if not isinstance(keeper, autoroll.AutoRollKeeper):
            raise KeeperChainError("keeper is not an AutoRollKeeper")
        for method in ("settle_cet", "roll", "refund"):
            if not callable(getattr(actions, method, None)):
                raise KeeperChainError(
                    f"actions object has no callable {method}")
        self._keeper = keeper
        self._actions = actions
        self._registrations = {}
        self._pending = {}
        self._terminal = {}
        self._journal = []

    @property
    def keeper(self):
        return self._keeper

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    def registration(self, vault_id):
        found = self._registrations.get(vault_id)
        return copy.deepcopy(found) if found else None

    def _append(self, body):
        entry = {"seq": len(self._journal),
                 "prev_hash": self._journal[-1]["entry_hash"]
                 if self._journal else "0" * 64, **body}
        canonical = json.dumps(entry, sort_keys=True,
                               separators=(",", ":"),
                               allow_nan=False).encode()
        entry["entry_hash"] = hashlib.sha256(
            _ENTRY_DOMAIN + canonical).hexdigest()
        self._journal.append(entry)
        return copy.deepcopy(entry)

    def register(self, vault_id, *, funding_txid, funding_vout,
                 refund_locktime=None, refund_fee_each_sats=100,
                 cet_fee_sats=200, roll_fee_sats=200):
        """Bind a watched, open engine vault to its funding
        outpoint. The refund locktime defaults to maturity plus
        the one-day grace wp5.py uses, and may not sit inside
        that grace, as the Rust refund builder requires (a
        custom +1 s locktime registered here until 2026-12-17
        and only failed later, in Rust, at broadcast time)."""
        state = self._keeper.engine.vault(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None or state["status"] != "open":
            raise KeeperChainError(
                f"vault {vault_id!r} is not open in the engine")
        if vault_id not in self._keeper.watched():
            raise KeeperChainError(
                f"vault {vault_id!r} is not watched; watch() it first")
        if vault_id in self._registrations \
                or vault_id in self._terminal:
            raise KeeperChainError(
                f"vault {vault_id!r} is already registered or terminal")
        if not isinstance(funding_txid, str) \
                or not _TXID.match(funding_txid):
            raise KeeperChainError("funding_txid is not a 64-hex txid")
        if refund_locktime is None:
            refund_locktime = state["maturity"] + REFUND_GRACE_SECONDS
        refund_locktime = _require_int("refund_locktime",
                                       refund_locktime, 1)
        if refund_locktime < state["maturity"] \
                + REFUND_GRACE_SECONDS:
            raise KeeperChainError(
                "refund locktime sits inside the one-day minimum "
                "grace after maturity; the refund would race the "
                "CET it is the fallback for")
        registration = {
            "vault_id": vault_id, "currency": state["currency"],
            "leverage_class": state.get("leverage_class", "2x"),
            "grid_version": state.get("grid_version", 1),
            "funding_txid": funding_txid,
            "funding_vout": _require_int("funding_vout", funding_vout),
            "p0_cents": state["p0_cents"],
            "mint_cents": state["mint_cents"],
            "total_sats": state["total_sats"],
            "collateral_sats_per_side":
                state["collateral_sats_per_side"],
            "maturity": state["maturity"],
            "refund_locktime": refund_locktime,
            "refund_fee_each_sats": _require_int(
                "refund_fee_each_sats", refund_fee_each_sats, 1),
            "cet_fee_sats": _require_int("cet_fee_sats",
                                         cet_fee_sats, 1),
            "roll_fee_sats": _require_int("roll_fee_sats",
                                          roll_fee_sats, 1),
            "chain_only": False,
        }
        if registration["refund_fee_each_sats"] \
                >= registration["collateral_sats_per_side"]:
            raise KeeperChainError(
                "refund fee share swallows a whole collateral side")
        self._registrations[vault_id] = registration
        self._append({"kind": "registered", **registration})
        return copy.deepcopy(registration)

    def _require(self, vault_id):
        registration = self._registrations.get(vault_id) \
            if isinstance(vault_id, str) else None
        if registration is None:
            raise KeeperChainError(
                f"vault {vault_id!r} has no live chain registration"
                + (" (it is terminal here)"
                   if vault_id in self._terminal else ""))
        return registration

    def check(self, vault_id, rnd, *, stress_fired, breaker_active,
              now):
        """One roll-check round through the emulated keeper. A
        vault already flagged due is not checked again: its next
        round is a settlement round and belongs to begin()."""
        self._require(vault_id)
        if self._keeper.is_due(vault_id):
            raise KeeperChainError(
                f"vault {vault_id!r} is already due; begin() the "
                "roll on a fresh settlement round")
        return self._keeper.step(
            vault_id, rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)

    def begin(self, vault_id, rnd, *, stress_fired, breaker_active,
              now, timeout_seconds=COSIGN_TIMEOUT_SECONDS):
        """Plan the roll a due vault's fresh settlement round
        attests, and start the co-sign clock. Broadcasts nothing:
        the CET waits for resolve(), so a refusal still settles
        the same CET and a signature still rolls it. An
        out-of-grid or no-longer-due round is refused here with
        nothing pending, mirroring the emulated keeper."""
        registration = self._require(vault_id)
        if vault_id in self._pending:
            raise KeeperChainError(
                f"vault {vault_id!r} already has a roll pending")
        if not self._keeper.is_due(vault_id):
            raise KeeperChainError(
                f"vault {vault_id!r} is not flagged due; check() "
                "rounds until the trigger or maturity flags it")
        now = _require_int("now", now)
        state = self._keeper.engine.vault(vault_id)
        price = _price_cents(state["currency"], rnd)
        signed_at = rnd.get("signed_at") if isinstance(rnd, dict) \
            else None
        twap_end = rnd.get("twap_end") if isinstance(rnd, dict) \
            else None
        if price is None or not _is_int(signed_at) \
                or not _is_int(twap_end):
            raise KeeperChainError(
                "settlement round carries no readable price, "
                "signed_at or twap_end; nothing pending")
        if not lifecycle.roll_due(state["p0_cents"], price,
                                  signed_at, state["maturity"]):
            raise KeeperChainError(
                "roll is no longer due at this round (price "
                "reverted inside +-30% before maturity); step the "
                "emulated keeper to lapse the flag, broadcast "
                "nothing")
        plan = plan_roll(state, price,
                         cet_fee_sats=registration["cet_fee_sats"],
                         roll_fee_sats=registration["roll_fee_sats"])
        if plan is None:
            entry = self._append({
                "kind": "blocked_out_of_range", "vault_id": vault_id,
                "attested_price_cents": price, "now": now,
                "detail": "attested price is not a positive "
                          "price; nothing broadcast"})
            return {"action": "blocked_out_of_range", "plan": None,
                    "deadline": None, "entry": entry}
        deadline = cosign_deadline(
            now=now, twap_end=twap_end,
            refund_locktime=registration["refund_locktime"],
            timeout_seconds=timeout_seconds)
        self._pending[vault_id] = {
            "round": copy.deepcopy(rnd), "plan": plan,
            "deadline": deadline, "began_at": now,
            "stress_fired": stress_fired,
            "breaker_active": breaker_active}
        entry = self._append({
            "kind": "cosign_requested", "vault_id": vault_id,
            "now": now, "deadline": deadline, "plan": plan})
        return {"action": "cosign_requested",
                "plan": copy.deepcopy(plan), "deadline": deadline,
                "entry": entry}

    def _check_cet(self, plan, cet):
        expected = [plan["user_output_sats"]]
        if plan["hp_output_sats"]:
            expected.append(plan["hp_output_sats"])
        if not isinstance(cet, dict) \
                or not _TXID.match(str(cet.get("txid", ""))) \
                or cet.get("outputs_sats") != expected:
            raise KeeperChainError(
                f"chain CET {cet!r} does not match the planned "
                f"outputs {expected}; recording nothing as success")

    def _check_roll(self, plan, rolled):
        expected = [plan["new_total_sats"]]
        if plan["withdrawal_sats"]:
            expected.append(plan["withdrawal_sats"])
        if not isinstance(rolled, dict) \
                or not _TXID.match(str(rolled.get("txid", ""))) \
                or rolled.get("outputs_sats") != expected:
            raise KeeperChainError(
                f"chain roll {rolled!r} does not match the planned "
                f"outputs {expected}; recording nothing as success")

    def resolve(self, vault_id, response, *, now):
        """Resolve the pending co-sign: "signed" in time rolls,
        "refused" settles the CET alone at once, silence (None)
        waits until the deadline and then settles, and a
        signature after the deadline is a timeout, not a roll.
        A settlement-only plan settles whatever the response."""
        registration = self._require(vault_id)
        pending = self._pending.get(vault_id)
        if pending is None:
            raise KeeperChainError(
                f"vault {vault_id!r} has no roll pending")
        if response not in ("signed", "refused", None):
            raise KeeperChainError(
                f"co-sign response {response!r} is not 'signed', "
                "'refused' or None (silence)")
        now = _require_int("now", now)
        if now < pending["began_at"]:
            raise KeeperChainError("now predates the co-sign request")
        if response is None and now < pending["deadline"]:
            return {"action": "waiting", "deadline": pending["deadline"]}
        plan = pending["plan"]
        signed_in_time = response == "signed" \
            and now <= pending["deadline"]
        cause = ("co-signed" if signed_in_time else
                 "refused" if response == "refused" else "timeout")
        cet = self._actions.settle_cet(copy.deepcopy(registration),
                                       copy.deepcopy(plan))
        self._check_cet(plan, cet)
        del self._pending[vault_id]
        if signed_in_time and plan["shape"] != "settlement_only":
            return self._finish_roll(vault_id, registration, pending,
                                     cet, now)
        if signed_in_time:
            cause = "settlement_only"
        return self._finish_settlement(vault_id, registration,
                                       pending, cet, now, cause)

    def _book(self, call):
        """One ledger booking, reported, never allowed to undo a
        confirmed chain transaction: a stale or refused round is
        a named sync outcome, not a failed roll."""
        try:
            result = call()
        except Exception as exc:  # keeper/engine caller errors
            return f"refused: {exc}", None
        return result

    def _finish_roll(self, vault_id, registration, pending, cet, now):
        plan = pending["plan"]
        rolled = self._actions.roll(copy.deepcopy(registration),
                                    copy.deepcopy(plan),
                                    copy.deepcopy(cet))
        self._check_roll(plan, rolled)
        successor_id = None
        if plan["exact_step"]:
            def call():
                result = self._keeper.step(
                    vault_id, pending["round"],
                    stress_fired=pending["stress_fired"],
                    breaker_active=pending["breaker_active"], now=now)
                if result.action != autoroll.ACTION_ROLLED:
                    return (f"refused: engine action "
                            f"{result.action} {list(result.failures)}",
                            None)
                if result.entry["new_total_sats"] \
                        != plan["new_total_sats"] \
                        or result.entry["user_sats"] != plan["user_sats"]:
                    return ("refused: engine amounts differ from "
                            "the chain plan", None)
                return "exact", result.successor_vault_id
            sync, successor_id = self._book(call)
        else:
            sync = ("diverged_off_grid: chain successor opens at "
                    f"the step price {plan['step_price_cents']}, the "
                    f"engine would book {plan['attested_price_cents']}")
        if successor_id is None:
            # Chain terms are authoritative; the emulated lineage
            # must not keep watching a vault the chain replaced.
            if vault_id in self._keeper.watched():
                self._keeper.unwatch(vault_id)
            successor_id = f"{vault_id}#chain-{rolled['txid'][:12]}"
            chain_only = True
        else:
            chain_only = False
        del self._registrations[vault_id]
        successor = {
            **registration, "vault_id": successor_id,
            "funding_txid": rolled["txid"], "funding_vout": 0,
            "p0_cents": plan["step_price_cents"],
            "total_sats": plan["new_total_sats"],
            "collateral_sats_per_side":
                plan["new_collateral_sats_per_side"],
            "maturity": rolled.get("successor_maturity",
                                   registration["maturity"]
                                   + lifecycle.MATURITY_SECONDS),
            "chain_only": chain_only}
        successor["refund_locktime"] = rolled.get(
            "successor_refund_locktime",
            successor["maturity"] + REFUND_GRACE_SECONDS)
        self._registrations[successor_id] = successor
        entry = self._append({
            "kind": "rolled", "vault_id": vault_id, "now": now,
            "plan": plan, "cet": cet, "roll": rolled,
            "successor_vault_id": successor_id,
            "ledger_sync": sync})
        return {"action": "rolled", "plan": copy.deepcopy(plan),
                "cet": cet, "roll": rolled,
                "successor_vault_id": successor_id,
                "ledger_sync": sync, "entry": entry}

    def _finish_settlement(self, vault_id, registration, pending,
                           cet, now, cause):
        plan = pending["plan"]

        def call():
            # Tail 301 in the ledger is the gap settlement
            # (whole vault, no redeem fee, obligation derived
            # from it); everything else, tail 302 included, is
            # a redeem. Booking 301 as a redeem would refuse
            # and leave the ledger open behind a settled chain.
            transition = (self._keeper.engine.gap_settle
                          if plan["step"]
                          == lifecycle.TAIL_BELOW_FLOOR_STEP
                          else self._keeper.engine.redeem)
            result = transition(
                vault_id, pending["round"],
                stress_fired=pending["stress_fired"],
                breaker_active=pending["breaker_active"], now=now)
            if not result.applied:
                return (f"refused: {list(result.failures)}", None)
            return "exact", result.entry
        sync, engine_entry = self._book(call)
        if vault_id in self._keeper.watched():
            self._keeper.unwatch(vault_id)
        del self._registrations[vault_id]
        self._terminal[vault_id] = cause
        entry = self._append({
            "kind": "settled_without_roll", "vault_id": vault_id,
            "now": now, "cause": cause, "plan": plan, "cet": cet,
            "ledger_sync": sync,
            "redeem_fee_sats_ledger_only":
                engine_entry.get("redeem_fee_sats")
                if engine_entry else None,
            "detail": "the attested CET settled alone; no refund "
                      "was broadcast, so refusing to co-sign "
                      "cannot unwind the vault at par"})
        return {"action": "settled_without_roll", "cause": cause,
                "plan": copy.deepcopy(plan), "cet": cet,
                "ledger_sync": sync, "entry": entry}

    def expire(self, vault_id, *, now, attestation_available=False):
        """The oracle-silent exit. Refuses while an attestation
        exists (that vault settles at its CET, header), waits
        before the refund locktime, and at or after it broadcasts
        the pre-signed refund and checks both shares."""
        registration = self._require(vault_id)
        if vault_id in self._pending:
            raise KeeperChainError(
                f"vault {vault_id!r} has a roll pending; an "
                "attested vault never expires into a refund")
        if attestation_available:
            raise KeeperChainError(
                "an attestation is available; settle the CET -- a "
                "refund would hand the refusing party par")
        now = _require_int("now", now)
        if now < registration["refund_locktime"]:
            return {"action": "waiting_for_refund_locktime",
                    "refund_locktime": registration["refund_locktime"]}
        refund = self._actions.refund(copy.deepcopy(registration))
        # A refund returns each side's own lock minus its fee
        # share: C and C at 2x, C and 2C at 1.5x.
        each = registration["collateral_sats_per_side"] \
            - registration["refund_fee_each_sats"]
        hp_share = lifecycle.hp_collateral_sats(
            registration["collateral_sats_per_side"],
            registration.get("leverage_class", "2x")) \
            - registration["refund_fee_each_sats"]
        if not isinstance(refund, dict) \
                or not _TXID.match(str(refund.get("txid", ""))) \
                or refund.get("outputs_sats") != [each, hp_share]:
            raise KeeperChainError(
                f"chain refund {refund!r} does not match the "
                f"planned shares {[each, hp_share]}")
        if vault_id in self._keeper.watched():
            self._keeper.unwatch(vault_id)
        del self._registrations[vault_id]
        self._terminal[vault_id] = "refund"
        entry = self._append({
            "kind": "refunded", "vault_id": vault_id, "now": now,
            "refund": refund, "each_sats": each,
            "hp_share_sats": hp_share,
            "ledger_sync": "none: the emulated engine has no "
                           "refund transition; its vault record "
                           "stays open and this journal is the "
                           "terminal record"})
        return {"action": "refunded", "refund": refund,
                "each_sats": each, "hp_share_sats": hp_share,
                "entry": entry}
