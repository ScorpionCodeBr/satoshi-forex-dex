# SFD routed tail 301: the safe shape, and the proof that the
# atomic gap+draw+fresh-mint route must not exist.
#
# Council record (criteria fixed before counting, every shape
# priced): docs/route301-exit-only-council-2026-12-17.md.
# DECISIONS.md section 42 refused 301 in the swap router by name
# and named "routing a gap settlement plus its draw into a fresh
# mint" a new mechanism, not built. This module is that
# mechanism examined, and built only in the shape that survives
# its own numbers. Emulation only: design, motor and
# simulations, NOT a product; no real funds, no mainnet.
#
# Why the advertised route is a trap, in one paragraph each
# (numbers in the council record, locked by tests):
#
# 1. It cannot fund itself. Below the floor the whole vault is
#    worth less than face, so a same-face fresh mint's user
#    collateral plus mint fee strictly exceeds the gap proceeds
#    (2x, US$ 10,000 at 90,000, -60%: proceeds 22,222,222 sats,
#    same-face collateral+fee 27,805,554, deficit 5,583,332).
#    The only top-up in sight is the insurance draw, and the draw
#    is not the holder's spendable money: section 19 pays the
#    holder-settlement escrow ledger, never the caller, and no
#    per-holder escrow payment exists. A route that mints "with
#    the draw" invents escrow spendability; a route without it
#    silently shrinks face or demands an external top-up, which
#    is not a route.
# 2. The decided pauses forbid exactly its mint leg. Any draw
#    pauses minting for the currency until a post-mortem
#    (cap_ladder.check_mint, SOL-12.3) and a breaker pauses
#    minting at any tier. An atomic gap+draw+mint therefore
#    either refuses whenever it matters or routes around the
#    pause. Worse, the composed keeper's draw() does not itself
#    record the ladder pause -- evidence recording is a separate
#    manual call -- so a naive atomic route would mint inside
#    the gap between the draw and its evidence. This module
#    closes that gap for every exit it routes: the draw and the
#    ladder pause are one journaled sequence, and no mint leg
#    is admitted after a positive shortfall.
# 3. Serial re-levering of a thin fund. At the 5% target the
#    fund holds 555,555 sats per US$ 10,000 2x vault; a -60%
#    shortfall is 5,416,668 sats, 9.75x that share, and the
#    ledger draw is first-come min(fund, shortfall), final --
#    not the pro-rata haircut of the pre-signed cohort fund
#    (section 43). Frictionless re-minting at crashed prices
#    would let one holder present a second obligation to the
#    same fund for one mint fee of new premium. The pause is
#    the decided defence; this route enforces it instead of
#    eroding it.
# 4. The boundary already pays a cliff, and a mint leg would
#    reward collecting it. At the floor a redeem pays the whole
#    vault minus the 10 bp fee and settles the stability
#    payable from proceeds; one cent below, gap_settle waives
#    the fee and records the payable unpaid (measured: 22,222
#    sats of fee on the fixture, plus the whole payable). That
#    cliff is pre-existing engine policy, declared here, not
#    fixed here; what this route guarantees is that it adds
#    exactly 0 sats to the manual sequence and attaches no
#    fresh insured position to a drawn exit.
#
# UPDATE 2026-12-18 (M5): the zero-shortfall mint leg described
# below was REMOVED -- the deductible band re-levered 99.9% of
# face with fresh insurance one cent above a 1-satoshi pause
# trigger (docs/m5-cliff-and-relever-council-2026-12-18.md).
# Execution now refuses every mint leg by name; replay still
# accepts historical version-1 entries that carry one, so old
# journals load. The paragraphs below are the original record.
#
# The safe shape built here. One routed exit, atomic by trial
# on a clone (the router.py discipline): gap_settle through the
# composed keeper (accrual, whole vault, no redeem fee, the
# section 19 obligation derived there -- never asserted here),
# then, iff the shortfall is positive, the single-use draw by
# reference only (deductible and uncovered haircut exactly as
# insurance.py derives them; covered sats land in escrow and
# are reported as escrow, never as user proceeds) and the
# cap-ladder draw pause recorded in the same sequence. An
# optional fresh mint is admitted only in the one case no pause
# and no obligation exist: zero shortfall (the deductible band,
# about 50 bp below the floor), no breaker, ladder not already
# paused, same currency (a cross-currency leg would evade a
# per-currency pause and is the swap router's job, not this
# exit's), a pre-opened unminted vault, distinct rounds, and
# fundable from the gap proceeds alone -- escrow never counted.
# A requested mint that fails any of those refuses the whole
# route before booking, by name, round unburned; the caller
# re-presents exit-only. The composed mint still judges the
# supply cap itself, on the supply after the burn.
#
# A cap ladder must be composed: without one the draw pause is
# unenforceable, so the route refuses to exist rather than
# route an unpaused draw. The pause is recorded at
# max(now, the ladder's last event for the currency), so a
# future-dated manual ladder event can never block a holder's
# exit; the recorded instant is journaled.
#
# Replay. The route journal is hash-chained and versioned
# (route_version 1, the code's, never a caller input).
# from_dict loads the composed keeper through its own strict
# loader, then binds every route entry to the exact composed,
# insurance and ladder entries it consumed: contiguous composed
# seqs in the one legal pattern, obligation recomputed from the
# insurance gap entry, draw and pause present iff the shortfall
# is positive, a mint only with zero shortfall, no breaker and
# proceeds-only arithmetic that recomputes, escrow never inside
# user proceeds, no composed entry claimed by two routes. A
# stored version that is not 1, or any field that does not
# recompute, fails closed even with the chain recomputed.
#
# Honest limits. One keeper, one process, ledger numbers. The
# draw stays first-come and final (section 19); routing the
# exit equalises the trigger -- every routed holder draws at
# exit -- but creates no pro-rata entitlement, and the race
# measured in the council record remains a ledger remainder
# the cohort fund solves only inside a cohort. Escrow is still
# not payable per holder. The boundary cliff is measured, not
# removed. Bonded HP capacity (economics_wiring.py) is not
# composed here, so the zero-shortfall mint leg proves cap,
# pause and fundability, not that a real HP would match it in a
# crash. Booking rejections on the trial clone refuse the route
# whole and journal no rejection evidence, a declared
# difference from router.py. No L1 transaction is built.

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import composed  # noqa: E402
import engine  # noqa: E402
import insurance  # noqa: E402
import lifecycle  # noqa: E402

ROUTE301_VERSION = 1
ROUTE301_KIND = "sfd_route301"
GENESIS = "0" * 64
_DOMAIN = b"sfd-route301-v1\n"

_FIELDS = {
    "seq", "prev_hash", "kind", "route_version", "vault_id",
    "currency", "now", "stress_fired", "breaker_active",
    "rate_bps", "p0_cents", "p1_cents", "floor_price_cents",
    "burned_cents", "proceeds_sats", "owed_sats",
    "deductible_sats", "shortfall_sats", "obligation_ref",
    "covered_escrow_sats", "uncovered_sats", "pause_at",
    "mint_vault_id", "mint_price_cents", "mint_cents",
    "mint_collateral_sats", "mint_fee_sats", "leftover_sats",
    "composed_seqs", "entry_hash"}


class Route301Error(Exception):
    pass


def _canonical(obj):
    return json.dumps(obj, sort_keys=True,
                      separators=(",", ":")).encode()


def _hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_DOMAIN + _canonical(body)).hexdigest()


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


@dataclass(frozen=True)
class Route301Quote:
    vault_id: str
    currency: str
    p0_cents: int
    p1_cents: int
    floor_price_cents: int
    burned_cents: int
    proceeds_sats: int          # whole vault, the user's
    owed_sats: int
    deductible_sats: int
    shortfall_sats: int
    fund_sats_before: int
    covered_escrow_sats: int    # escrow, never user proceeds
    uncovered_sats: int         # the haircut, final
    mint_vault_id: str | None
    mint_refusals: tuple        # named reasons, empty = admitted
    mint_price_cents: int | None
    mint_cents: int | None
    mint_collateral_sats: int | None
    mint_fee_sats: int | None
    leftover_sats: int | None

    @property
    def mint_admitted(self):
        return self.mint_vault_id is not None \
            and not self.mint_refusals


class Route301:
    """Routed tail-301 exit over a composed keeper with a cap
    ladder (header). Takes ownership of the keeper."""

    def __init__(self, keeper):
        if not isinstance(keeper, composed.ComposedKeeper):
            raise Route301Error(
                "route 301 composes a ComposedKeeper, not "
                f"{type(keeper).__name__}")
        if keeper.cap_ladder_journal is None:
            raise Route301Error(
                "no cap ladder was composed, so the draw pause "
                "(SOL-12.3) is unenforceable; route 301 refuses "
                "to route an unpaused draw")
        self.keeper = keeper
        self._journal = []

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    # ---------------------------------------------------------- quote
    def quote(self, vault_id, gap_round, *, breaker_active,
              mint_vault_id=None, mint_round=None):
        """Price the exit (and judge a requested mint leg) from
        the presented rounds and current ledger state. Books
        nothing, judges no signature or freshness; the fund
        figure is the fund now, so covered/uncovered are the
        draw this instant would pay, re-bound at execution."""
        if not isinstance(breaker_active, bool):
            raise Route301Error("breaker_active must be a boolean")
        state = self.keeper.engine.vault(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None or state["status"] != "open":
            raise Route301Error(
                f"vault {vault_id!r} is not an open vault; "
                "tail 301 has nothing to settle")
        cls = state.get("leverage_class", "2x")
        grid = state.get("grid_version", 1)
        try:
            p1 = engine._presented_price(state, gap_round,
                                         "settlement")
        except engine.EngineError as exc:
            raise Route301Error(str(exc)) from exc
        if not _is_int(p1) or p1 <= 0:
            raise Route301Error(
                "the gap round carries no readable positive "
                "settlement price; refusing before booking")
        floor = lifecycle.cet_floor_price_cents(
            state["p0_cents"], cls, grid)
        if not lifecycle.below_cet_floor(state["p0_cents"], p1,
                                         cls):
            raise Route301Error(
                f"settlement price {p1} cents is not strictly "
                f"below the CET floor {floor} cents of P0 "
                f"{state['p0_cents']}; this is not tail 301 -- "
                "redeem, roll or the swap router own that price")
        owed, deductible, shortfall = insurance.gap_obligation_sats(
            state["mint_cents"], p1, state["total_sats"])
        fund = self.keeper.fund_sats(state["currency"])
        covered = min(fund, shortfall)
        mint = self._judge_mint(
            state, gap_round, shortfall, breaker_active,
            mint_vault_id, mint_round)
        return Route301Quote(
            vault_id=vault_id, currency=state["currency"],
            p0_cents=state["p0_cents"], p1_cents=p1,
            floor_price_cents=floor,
            burned_cents=state["mint_cents"],
            proceeds_sats=state["total_sats"], owed_sats=owed,
            deductible_sats=deductible, shortfall_sats=shortfall,
            fund_sats_before=fund, covered_escrow_sats=covered,
            uncovered_sats=shortfall - covered, **mint)

    def _judge_mint(self, state, gap_round, shortfall,
                    breaker_active, mint_vault_id, mint_round):
        blank = dict(mint_vault_id=mint_vault_id, mint_refusals=(),
                     mint_price_cents=None, mint_cents=None,
                     mint_collateral_sats=None, mint_fee_sats=None,
                     leftover_sats=None)
        if mint_vault_id is None:
            if mint_round is not None:
                raise Route301Error(
                    "a mint round without a mint vault; refusing "
                    "rather than ignoring a presented round")
            return blank
        reasons = [
            "the routed mint leg was removed 2026-12-18 (final "
            "adversarial M5, docs/m5-cliff-and-relever-council-"
            "2026-12-18.md): in the deductible band it re-levered "
            "99.9% of face with fresh insurance one cent above a "
            "1-satoshi pause trigger, so this route is exit-only "
            "without exception; a fresh mint is the normal mint "
            "path's decision, with its own vault setup and provider "
            "match, never an atomic leg of a crash exit"]
        if shortfall > 0:
            reasons.append(
                f"positive shortfall of {shortfall} sats: the "
                "draw pauses minting for "
                f"{state['currency']} until a post-mortem "
                "(SOL-12.3), so no fresh mint may ride this exit")
        if breaker_active:
            reasons.append(
                "circuit breaker active: minting is paused at "
                "any tier")
        if self.keeper.cap_scaling_paused(state["currency"]):
            reasons.append(
                f"scaling for {state['currency']} is already "
                "paused after an earlier draw")
        out = self.keeper.engine.vault(mint_vault_id) \
            if isinstance(mint_vault_id, str) else None
        if out is None or out["status"] != "unminted":
            reasons.append(
                f"mint vault {mint_vault_id!r} is not a "
                "pre-opened unminted vault")
            return {**blank, "mint_refusals": tuple(reasons)}
        if out["currency"] != state["currency"]:
            reasons.append(
                f"mint vault is {out['currency']}, the exit is "
                f"{state['currency']}: a cross-currency leg "
                "would evade the per-currency draw pause and is "
                "the swap router's job, not this exit's")
        if mint_round is None:
            reasons.append("no mint round presented")
            return {**blank, "mint_refusals": tuple(reasons)}
        if _canonical(mint_round) == _canonical(gap_round):
            reasons.append(
                "the same round for both legs; a round books "
                "once ledger-wide")
        try:
            price = engine._presented_price(out, mint_round, "mint")
        except engine.EngineError as exc:
            raise Route301Error(str(exc)) from exc
        if not _is_int(price) or price <= 0:
            reasons.append(
                "the mint round carries no readable positive "
                "price")
            return {**blank, "mint_refusals": tuple(reasons)}
        collateral = lifecycle.collateral_sats(price,
                                               out["mint_cents"])
        fee = lifecycle.fee_sats(collateral, lifecycle.MINT_FEE_BPS)
        if collateral == 0:
            reasons.append("mint collateral rounds to 0 sats")
        elif collateral + fee > state["total_sats"]:
            reasons.append(
                f"gap proceeds {state['total_sats']} sats cannot "
                f"fund collateral {collateral} plus mint fee "
                f"{fee} sats; the insurance escrow is not the "
                "holder's spendable money and is never counted, "
                "and no external top-up is invented")
        return dict(
            mint_vault_id=mint_vault_id,
            mint_refusals=tuple(reasons), mint_price_cents=price,
            mint_cents=out["mint_cents"],
            mint_collateral_sats=collateral, mint_fee_sats=fee,
            leftover_sats=state["total_sats"] - collateral - fee
            if not reasons else None)

    # ------------------------------------------------------ execution
    def execute(self, vault_id, gap_round, *, stress_fired,
                breaker_active, now,
                rate_bps=insurance.STABILITY_DEFAULT_BPS,
                mint_vault_id=None, mint_round=None):
        """Route the exit atomically (header). Any refusal --
        a mint leg under pause, a booking rejection on the
        trial clone -- changes and burns nothing."""
        if not isinstance(stress_fired, bool) or not _is_int(now):
            raise Route301Error(
                "stress_fired must be a boolean and now an integer")
        q = self.quote(vault_id, gap_round,
                       breaker_active=breaker_active,
                       mint_vault_id=mint_vault_id,
                       mint_round=mint_round)
        if mint_vault_id is not None and q.mint_refusals:
            raise Route301Error(
                "fresh mint refused on this 301 exit: "
                + "; ".join(q.mint_refusals)
                + " -- nothing booked, the gap round is unburned; "
                "re-present exit-only")
        args = dict(stress_fired=stress_fired,
                    breaker_active=breaker_active, now=now,
                    rate_bps=rate_bps, mint_vault_id=mint_vault_id,
                    mint_round=mint_round)
        # Trial whole on a clone first: a leg the booking judge
        # or the cap refuses must not leave a half-routed exit.
        clone = composed.ComposedKeeper.from_dict(
            self.keeper.to_dict())
        self._sequence(clone, q, gap_round, **args)
        before = len(self.keeper.journal)
        facts = self._sequence(self.keeper, q, gap_round, **args)
        entry = {
            "seq": len(self._journal),
            "prev_hash": self._journal[-1]["entry_hash"]
            if self._journal else GENESIS,
            "kind": "route301_exit",
            "route_version": ROUTE301_VERSION,
            "vault_id": q.vault_id, "currency": q.currency,
            "now": now, "stress_fired": stress_fired,
            "breaker_active": breaker_active, "rate_bps": rate_bps,
            "p0_cents": q.p0_cents, "p1_cents": q.p1_cents,
            "floor_price_cents": q.floor_price_cents,
            "burned_cents": q.burned_cents,
            "proceeds_sats": q.proceeds_sats,
            "owed_sats": q.owed_sats,
            "deductible_sats": q.deductible_sats,
            "shortfall_sats": q.shortfall_sats,
            "obligation_ref": facts["obligation_ref"],
            "covered_escrow_sats": facts["covered"],
            "uncovered_sats": facts["uncovered"],
            "pause_at": facts["pause_at"],
            "mint_vault_id": q.mint_vault_id,
            "mint_price_cents": q.mint_price_cents,
            "mint_cents": q.mint_cents,
            "mint_collateral_sats": q.mint_collateral_sats,
            "mint_fee_sats": q.mint_fee_sats,
            "leftover_sats": q.leftover_sats,
            "composed_seqs": list(range(
                before, len(self.keeper.journal)))}
        entry["entry_hash"] = _hash(entry)
        self._journal.append(entry)
        return copy.deepcopy(entry)

    def _sequence(self, keeper, q, gap_round, *, stress_fired,
                  breaker_active, now, rate_bps, mint_vault_id,
                  mint_round):
        try:
            result = keeper.gap_settle(
                q.vault_id, gap_round, stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                rate_bps=rate_bps)
            if not result.applied:
                raise Route301Error(
                    "gap settlement booking refused: "
                    + "; ".join(result.failures)
                    + " -- the route refuses whole, nothing burned")
            gap = result.entry
            if gap["shortfall_sats"] != q.shortfall_sats \
                    or gap["p1_cents"] != q.p1_cents:
                raise Route301Error(
                    "the applied gap settlement does not match "
                    "the quote; refusing to route past it")
            facts = {"obligation_ref": gap["obligation_ref"],
                     "covered": 0, "uncovered": 0, "pause_at": None}
            if q.shortfall_sats > 0:
                draw = keeper.draw(gap["obligation_ref"])
                facts["covered"] = draw["covered_sats"]
                facts["uncovered"] = draw["uncovered_sats"]
                # The pause, in the same sequence as the draw --
                # never a manual call a mint could race. A
                # future-dated ladder event cannot block the
                # exit: record at the ladder's own last instant.
                last = max(
                    [e.get("now", e.get("genesis_at", 0))
                     for e in keeper.cap_ladder_journal
                     if e.get("currency") in (None, q.currency)]
                    or [0])
                facts["pause_at"] = max(now, last)
                keeper.record_cap_draw(q.currency, facts["pause_at"])
            if mint_vault_id is not None:
                minted = keeper.mint(
                    mint_vault_id, mint_round,
                    stress_fired=stress_fired,
                    breaker_active=breaker_active, now=now)
                if not minted.applied:
                    raise Route301Error(
                        "fresh mint booking refused: "
                        + "; ".join(minted.failures)
                        + " -- the route refuses whole")
                eng = minted.engine_entry
                if eng["p0_cents"] != q.mint_price_cents \
                        or eng["collateral_sats_per_side"] \
                        != q.mint_collateral_sats \
                        or eng["mint_fee_sats"] != q.mint_fee_sats:
                    raise Route301Error(
                        "the applied mint does not match the quote")
            return facts
        except composed.ComposedError as exc:
            raise Route301Error(str(exc)) from exc

    # -------------------------------------------------- serialization
    def to_dict(self):
        return {"version": ROUTE301_VERSION, "kind": ROUTE301_KIND,
                "composed": self.keeper.to_dict(),
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "composed", "journal"} \
                or data["version"] != ROUTE301_VERSION \
                or isinstance(data["version"], bool) \
                or data["kind"] != ROUTE301_KIND \
                or not isinstance(data["journal"], list):
            raise Route301Error(
                "route301 state is not the writer shape, or its "
                "version is not 1; failing closed")
        route = cls(composed.ComposedKeeper.from_dict(
            copy.deepcopy(data["composed"])))
        claimed = set()
        for raw in data["journal"]:
            if not isinstance(raw, dict) or set(raw) != _FIELDS \
                    or raw["seq"] != len(route._journal) \
                    or raw["prev_hash"] != (
                        route._journal[-1]["entry_hash"]
                        if route._journal else GENESIS) \
                    or raw["entry_hash"] != _hash(raw) \
                    or raw["kind"] != "route301_exit" \
                    or raw["route_version"] != ROUTE301_VERSION \
                    or isinstance(raw["route_version"], bool):
                raise Route301Error(
                    "route301 journal chain, shape or version "
                    "does not recompute; failing closed")
            route._replay(raw, claimed)
            route._journal.append(copy.deepcopy(raw))
        return route

    def _replay(self, e, claimed):
        keeper = self.keeper
        seqs = e["composed_seqs"]
        journal = keeper.journal
        if not isinstance(seqs, list) or not seqs \
                or seqs != list(range(seqs[0], seqs[0] + len(seqs))) \
                or not all(_is_int(s) and 0 <= s < len(journal)
                           for s in seqs) \
                or claimed & set(seqs):
            raise Route301Error(
                "composed seqs are not one unclaimed contiguous "
                "run; a route cannot claim another's entries")
        claimed.update(seqs)
        legs = [journal[s] for s in seqs]
        kinds = [leg["kind"] for leg in legs]
        drawn = _is_int(e["shortfall_sats"]) and e["shortfall_sats"] > 0
        expected = ["gap_settle"] + (
            ["draw", "cap_draw"] if drawn
            else ["mint"] if e["mint_vault_id"] is not None else [])
        if kinds != expected:
            raise Route301Error(
                f"route legs {kinds} are not the one legal "
                f"pattern {expected}: a drawn exit carries its "
                "draw and pause and no mint, ever")
        gap_leg = legs[0]
        ins = keeper.insurance_journal
        gaps = [x for x in ins[gap_leg["insurance_len_before"]:
                               gap_leg["insurance_len_after"]]
                if x["kind"] == "gap_settlement"]
        if len(gaps) != 1:
            raise Route301Error("no single insurance gap entry")
        gap = gaps[0]
        owed, deductible, shortfall = insurance.gap_obligation_sats(
            gap["burned_cents"], gap["p1_cents"],
            gap["total_collateral_sats"])
        bound = {
            "vault_id": gap["vault_id"], "currency": gap["currency"],
            "p0_cents": gap["p0_cents"], "p1_cents": gap["p1_cents"],
            "burned_cents": gap["burned_cents"],
            "proceeds_sats": gap["user_sats"], "owed_sats": owed,
            "deductible_sats": deductible,
            "shortfall_sats": shortfall,
            "obligation_ref": gap["obligation_ref"],
            "now": gap_leg["now"], "rate_bps": gap_leg["rate_bps"]}
        if any(e[k] != v for k, v in bound.items()) \
                or not gap_leg["applied"] \
                or gap["hp_sats"] != 0 \
                or not _is_int(e["floor_price_cents"]) \
                or e["p1_cents"] >= e["floor_price_cents"] \
                or not isinstance(e["breaker_active"], bool) \
                or not isinstance(e["stress_fired"], bool):
            raise Route301Error(
                "route entry does not recompute from the "
                "insurance gap settlement it claims")
        if drawn:
            draw_leg, cap_leg = legs[1], legs[2]
            ladder = keeper.cap_ladder_journal
            pauses = ladder[cap_leg["cap_ladder_len_before"]:
                            cap_leg["cap_ladder_len_after"]]
            if draw_leg["obligation_ref"] != e["obligation_ref"] \
                    or draw_leg["covered_sats"] \
                    != e["covered_escrow_sats"] \
                    or draw_leg["uncovered_sats"] \
                    != e["uncovered_sats"] \
                    or e["covered_escrow_sats"] \
                    + e["uncovered_sats"] != shortfall \
                    or len(pauses) != 1 \
                    or pauses[0]["kind"] != "draw" \
                    or pauses[0]["currency"] != e["currency"] \
                    or pauses[0]["now"] != e["pause_at"] \
                    or pauses[0]["scaling_paused_after"] is not True \
                    or e["mint_vault_id"] is not None:
                raise Route301Error(
                    "draw, escrow haircut or ladder pause does "
                    "not recompute, or a drawn exit claims a mint")
        else:
            if e["covered_escrow_sats"] != 0 \
                    or e["uncovered_sats"] != 0 \
                    or e["pause_at"] is not None \
                    or e["obligation_ref"] is not None:
                raise Route301Error(
                    "a zero-shortfall exit claims a draw or pause")
        if e["mint_vault_id"] is not None:
            mint_leg = legs[1]
            eng = {x["seq"]: x for x in keeper.engine.journal}
            minted = eng.get(mint_leg["engine_journal_seq"])
            if e["breaker_active"] or not mint_leg["applied"] \
                    or minted is None or minted["kind"] != "mint" \
                    or minted["vault_id"] != e["mint_vault_id"] \
                    or minted["p0_cents"] != e["mint_price_cents"] \
                    or minted["issued_cents"] != e["mint_cents"] \
                    or minted["collateral_sats_per_side"] \
                    != e["mint_collateral_sats"] \
                    or minted["mint_fee_sats"] != e["mint_fee_sats"] \
                    or e["mint_collateral_sats"] + e["mint_fee_sats"] \
                    + e["leftover_sats"] != e["proceeds_sats"] \
                    or e["leftover_sats"] < 0:
                raise Route301Error(
                    "mint leg does not recompute from proceeds "
                    "alone, or rode a breaker")
        elif any(e[k] is not None for k in (
                "mint_price_cents", "mint_cents",
                "mint_collateral_sats", "mint_fee_sats",
                "leftover_sats")):
            raise Route301Error(
                "an exit-only route carries mint amounts")
