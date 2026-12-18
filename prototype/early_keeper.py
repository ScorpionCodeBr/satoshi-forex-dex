# Driver/keeper wiring for unilateral early settlement (C8
# remainder 2, wiring round; design in
# docs/early-settlement-council.md).
#
# Until this module the early exits existed at the oracle and
# transaction layers and nothing watched for them: a public
# reveal nobody broadcasts settles nothing, and the council's
# vigilance argument ("either side can broadcast, waiting is
# weakly dominated") needs the watcher it assumes. EarlyKeeper
# is that watcher, chain-agnostic exactly as keeper_chain.py is:
# one injected actions object --
#   broadcast_early_cet(registration, completion) -> dict
#       {"txid": 64 hex, "outputs_sats": [ints]}
# -- binds it to a node plus the Rust completion
# (early_settle.complete_early_cet over the stored SFDE set) in
# a rehearsal, or to a recording fake in tests. No policy below
# can broadcast anything by itself, and every amount the actions
# report is checked against the row and the fee rule before
# success is journaled.
#
# What it watches, both paths:
# - per-vault: the signed first-passage announcement and the
#   trigger rows. A board reveal {event_id, step, secret} is
#   verified against the pinned nonce and the row's exact split
#   before anything moves; a step with no row (in band) or a
#   secret for another step refuses by name.
# - cohort: the signed checkpoint announcements and the plan a
#   checkpoint. A reveal is verified digit by digit; an in-band
#   bucket completes no row and is journaled as the no-op it is,
#   never an error and never a broadcast; a trigger or tail
#   bucket completes exactly one row or the plan itself is
#   refused as broken (two completions would let the broadcaster
#   pick the split).
#
# Rules that are the point, not decoration:
# - unilateral: no counterparty input exists in any signature
#   below. Refusal is not a state this keeper can be in.
# - never before the locktime: a reveal seen early (a leaked or
#   privately handed digit set) waits for its checkpoint; the
#   keeper records the wait instead of broadcasting a non-final
#   transaction or pretending it settled.
# - once: a settled vault refuses a second broadcast whatever
#   later checkpoints attest -- one UTXO, one spend, and the
#   journal says which row spent it.
# - settlement pays out; it does not roll. An early CET's
#   outputs belong to their owners, and no script today can
#   force them into a successor. What autoroll gets is a named
#   cooperative successor proposal -- root#r<generation+1>, at
#   the settled row's real price when the row has one, and
#   explicitly priceless on a tail (a clamp names a boundary,
#   not a reopening price; reopening then is a fresh vault at a
#   fresh round). Naming it here, in the settlement entry, is
#   what stops a successor being invented later from a stale
#   price or a sentinel.
# - fees: the agreed fee from the HP share, the user only the
#   floor shortfall (the Rust rule, re-derived here); a CPFP
#   bump is the bumper's and is not fired by this layer.
#
# Honest limits: the board is caller-supplied reveals (the
# authenticated board exists in oracle/bulletin_board.py; polling
# it over a transport is operator work, named in the runbook),
# caller-supplied clock, no mempool watching or fee bumping, one
# process, journal returned rather than persisted with fsync
# discipline. The private-reveal free option a colluding
# threshold could hand one party is a limit of Bitcoin today,
# not fixed here. Regtest/test design only: no mainnet, no
# token, no real funds.

import copy
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from prototype.oracle import early_settlement as es  # noqa: E402

P2TR_DUST_SATS = 330
_TXID = re.compile(r"^[0-9a-f]{64}$")
_ENTRY_DOMAIN = b"sfd-early-keeper-v1\n"


class EarlyKeeperError(Exception):
    """Caller error, a forged or foreign reveal, a broken plan,
    or a chain result that does not match the row it was asked
    to spend."""


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def expected_outputs(row, fee_sats):
    """The Rust CET fee rule re-derived: HP carries the fee when
    its output stays above dust, else one user output of the
    total minus the effective fee."""
    total = row["user_sats"] + row["hp_sats"]
    if row["hp_sats"] >= fee_sats + P2TR_DUST_SATS:
        return [row["user_sats"], row["hp_sats"] - fee_sats]
    return [total - max(fee_sats, row["hp_sats"])]


def successor_proposal(registration, row, *, tail):
    """The cooperative successor an early settlement names.
    A tail carries no reopening price, ever."""
    return {
        "successor_id": f"{registration['root_id']}"
                        f"#r{registration['generation'] + 1}",
        "kind": "fresh_vault" if tail else "cooperative_roll",
        "price_cents": None if tail else row["price_cents"],
        "reason": ("tail clamp names a boundary, not a price; "
                   "reopening needs a fresh round" if tail else
                   "settled row's attested price; both parties "
                   "must still co-sign the successor"),
    }


class EarlyKeeper:
    def __init__(self, actions):
        self._actions = actions
        self._registrations = {}
        self._journal = []

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    def _append(self, body):
        previous = self._journal[-1]["hash"] if self._journal else "0" * 64
        entry = {"seq": len(self._journal), "previous": previous, **body}
        entry["hash"] = hashlib.sha256(
            _ENTRY_DOMAIN + json.dumps(
                entry, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        self._journal.append(entry)
        return copy.deepcopy(entry)

    def _register(self, vault_id, registration):
        if not isinstance(vault_id, str) or not vault_id:
            raise EarlyKeeperError("vault_id is not a non-empty string")
        if vault_id in self._registrations:
            raise EarlyKeeperError(f"vault {vault_id} already registered")
        for name in ("fee_sats", "total_sats", "maturity", "generation"):
            if not _is_int(registration[name]) or registration[name] < 0:
                raise EarlyKeeperError(f"{name} is not a non-negative int")
        if registration["fee_sats"] == 0:
            raise EarlyKeeperError("a zero-fee early CET would not relay")
        registration["vault_id"] = vault_id
        registration["settled"] = None
        self._registrations[vault_id] = registration
        return self._append({"action": "register", "vault_id": vault_id,
                             "path": registration["path"]})

    def register_threshold(self, vault_id, *, signed_announcement,
                           rows, fee_sats, total_sats, root_id=None,
                           generation=0):
        """Rows: [{step, price_cents, user_sats, hp_sats}], the
        trigger set of the announcement's class, judged here --
        an in-band or non-conserving row never registers."""
        failures = es.verify_signed_early_announcement(signed_announcement)
        if failures:
            raise EarlyKeeperError(f"announcement refused: {failures}")
        ann = signed_announcement["announcement"]
        steps = es.trigger_steps(
            ann["leverage_class"],
            es.announcement_grid_version(ann))
        if sorted(r.get("step") for r in rows) != sorted(steps):
            raise EarlyKeeperError(
                "rows are not exactly the trigger set of the class "
                "(an in-band row or a missing tail registers nothing)")
        for row in rows:
            if row["user_sats"] + row["hp_sats"] != total_sats:
                raise EarlyKeeperError(
                    f"step {row['step']} does not conserve")
        return self._register(vault_id, {
            "path": "threshold", "announcement": ann,
            "rows": copy.deepcopy(rows), "fee_sats": fee_sats,
            "total_sats": total_sats, "maturity": ann["maturity"],
            "root_id": root_id or vault_id, "generation": generation})

    def register_cohort(self, vault_id, *, checkpoints, fee_sats,
                        total_sats, maturity, p0_cents, root_id=None,
                        generation=0):
        """Checkpoints: [(signed_announcement, plan)] in time
        order, plans as cohort_early_plan built them. A bucket
        row inside the trigger band, a locktime that is not its
        checkpoint, or a duplicate adaptor point refuses."""
        seen_points = set()
        judged = []
        for signed, plan in checkpoints:
            failures = es.verify_signed_checkpoint_announcement(signed)
            if failures:
                raise EarlyKeeperError(f"checkpoint refused: {failures}")
            ann = signed["announcement"]
            if ann["checkpoint"] >= maturity:
                raise EarlyKeeperError(
                    "checkpoint at or after maturity is not early")
            for row in plan:
                if row["user_sats"] + row["hp_sats"] != total_sats \
                        or row["locktime"] != ann["checkpoint"]:
                    raise EarlyKeeperError(
                        "cohort row does not conserve or is re-timed")
                if row["kind"] == "bucket" and not (
                        row["price_cents"] * 10_000
                        <= p0_cents * (10_000 - es.TRIGGER_BPS)
                        or row["price_cents"] * 10_000
                        >= p0_cents * (10_000 + es.TRIGGER_BPS)):
                    raise EarlyKeeperError(
                        "in-band bucket row in an early plan")
                if row["adaptor_point"] in seen_points:
                    raise EarlyKeeperError(
                        "duplicate adaptor point: one reveal would "
                        "complete two CETs")
                seen_points.add(row["adaptor_point"])
            judged.append((ann, copy.deepcopy(plan)))
        if [a["checkpoint"] for a, _ in judged] != sorted(
                a["checkpoint"] for a, _ in judged) or not judged:
            raise EarlyKeeperError("checkpoints are empty or unordered")
        return self._register(vault_id, {
            "path": "cohort", "checkpoints": judged,
            "fee_sats": fee_sats, "total_sats": total_sats,
            "maturity": maturity, "root_id": root_id or vault_id,
            "generation": generation})

    def _require(self, vault_id):
        if vault_id not in self._registrations:
            raise EarlyKeeperError(f"vault {vault_id} is not registered")
        return self._registrations[vault_id]

    def _broadcast(self, registration, *, row, secret, tail, now,
                   event_id):
        completion = {
            "vault_id": registration["vault_id"], "event_id": event_id,
            "row": copy.deepcopy(row), "secret": secret,
            "fee_sats": registration["fee_sats"],
            "expected_outputs_sats": expected_outputs(
                row, registration["fee_sats"])}
        result = self._actions.broadcast_early_cet(
            copy.deepcopy(registration), completion)
        if not isinstance(result, dict) \
                or not _TXID.match(str(result.get("txid", ""))) \
                or result.get("outputs_sats") \
                != completion["expected_outputs_sats"]:
            raise EarlyKeeperError(
                f"chain result {result!r} does not match the row "
                f"and fee rule {completion['expected_outputs_sats']}; "
                "nothing journaled as settled")
        registration["settled"] = result["txid"]
        return self._append({
            "action": "early_settlement",
            "vault_id": registration["vault_id"],
            "path": registration["path"], "event_id": event_id,
            "at": now, "txid": result["txid"],
            "outputs_sats": result["outputs_sats"],
            "user_sats": row["user_sats"], "hp_sats": row["hp_sats"],
            "tail": tail,
            "successor": successor_proposal(registration, row, tail=tail)})

    def observe_threshold_reveal(self, vault_id, reveal, *, now):
        """One board reveal {event_id, step, secret}. Returns the
        journal entry: settlement, or a recorded wait before
        starts_at. Forged, foreign or in-band raises."""
        reg = self._require(vault_id)
        if reg["path"] != "threshold":
            raise EarlyKeeperError("vault is not on the threshold path")
        if reg["settled"]:
            raise EarlyKeeperError(
                "vault already settled early; one UTXO, one spend")
        ann = reg["announcement"]
        if not isinstance(reveal, dict) \
                or reveal.get("event_id") != ann["event_id"]:
            raise EarlyKeeperError("reveal is not this event's")
        row = next((r for r in reg["rows"]
                    if r["step"] == reveal.get("step")), None)
        if row is None:
            raise EarlyKeeperError(
                f"step {reveal.get('step')} has no early row "
                "(in band attests nothing here)")
        if not es.verify_early_attestation(
                ann, reveal.get("secret", ""), step=row["step"],
                user_sats=row["user_sats"], hp_sats=row["hp_sats"]):
            raise EarlyKeeperError(
                "secret does not attest this step's exact split")
        if now < ann["starts_at"]:
            return self._append({
                "action": "wait_locktime", "vault_id": vault_id,
                "at": now, "locktime": ann["starts_at"],
                "event_id": ann["event_id"]})
        return self._broadcast(
            reg, row=row, secret=reveal["secret"],
            tail=row["step"] in (301, 302), now=now,
            event_id=ann["event_id"])

    def observe_checkpoint_reveal(self, vault_id, reveal, *, now):
        """One checkpoint reveal. In band is a journaled no-op;
        a trigger/tail bucket broadcasts the one row it
        completes; before the checkpoint it waits."""
        reg = self._require(vault_id)
        if reg["path"] != "cohort":
            raise EarlyKeeperError("vault is not on the cohort path")
        if reg["settled"]:
            raise EarlyKeeperError(
                "vault already settled early; one UTXO, one spend")
        match = next(((a, p) for a, p in reg["checkpoints"]
                      if isinstance(reveal, dict)
                      and a["event_id"] == reveal.get("event_id")), None)
        if match is None:
            raise EarlyKeeperError("reveal names no pinned checkpoint")
        ann, plan = match
        failures = es.verify_checkpoint_reveal(ann, reveal)
        if failures:
            raise EarlyKeeperError(f"reveal refused: {failures}")
        hits = [(row, es.completion_secret(row, reveal)) for row in plan]
        hits = [(r, s) for r, s in hits if s is not None]
        if not hits:
            return self._append({
                "action": "in_band_noop", "vault_id": vault_id,
                "at": now, "event_id": ann["event_id"],
                "bucket": reveal["bucket"]})
        if len(hits) != 1:
            raise EarlyKeeperError(
                f"reveal completes {len(hits)} rows; the plan is "
                "broken and the broadcaster must not pick the split")
        row, secret = hits[0]
        if now < ann["checkpoint"]:
            return self._append({
                "action": "wait_locktime", "vault_id": vault_id,
                "at": now, "locktime": ann["checkpoint"],
                "event_id": ann["event_id"]})
        return self._broadcast(
            reg, row=row, secret=secret, tail=row["kind"] != "bucket",
            now=now, event_id=ann["event_id"])
