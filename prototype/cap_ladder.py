"""SFD per-currency supply-cap ladder (ROADMAP.md Phases 3-4).

Why this module exists. The roadmap scales supply only on
evidence: Phase 3 starts at a supply cap of US$ 100,000
equivalent per currency; per currency, 6 months with no
insurance-fund draw and no depeg >1% for >1 hour raises the
cap to US$ 1,000,000, another 6 clean months raises it to
US$ 10,000,000, and any insurance draw pauses scaling for
that currency until a public post-mortem. That evidence
engine had no code. This module is it, built ahead of the
WP6 on-chain roll maturity (2026-12-22) as a standalone,
journaled, replay-verified local module in the shape of
forwards.py: a hash-chained append-only journal whose replay
recomputes every derived field, so a forged tier, clock or
pause flag fails to load even with the hash chain recomputed.

Rules encoded exactly as the roadmap states them, plus
labelled design choices where the roadmap is silent:

- Caps are USD-equivalent cents: CAP_TIERS_USD_CENTS =
  (US$ 100,000, US$ 1,000,000, US$ 10,000,000) in cents.
  Converting a currency's supply to USD-equivalent cents is
  the caller's problem; check_mint invents no price.
- "6 months" is operationalised as CLEAN_PERIOD_SECONDS =
  half a 365-day year (182.5 days). That is a design choice,
  reopenable, not a roadmap quote.
- A depeg disqualifies only when magnitude >100 bps AND
  duration >3600 s. Exactly 100 bps or exactly 3600 s does
  not disqualify: the roadmap says >1% for >1 hour. A
  non-disqualifying depeg is still journaled as
  observed-but-clean evidence, clock unchanged.
- An insurance draw sets scaling_paused and resets the clean
  clock; only a post-mortem clears the pause, and the clean
  clock restarts at the post-mortem (the evidence period
  restarts after it -- a design choice, labelled).
- advance promotes exactly one tier per call, even if two
  clean periods have elapsed, and resets the clock to the
  promotion time (design choice). An advance whose
  conditions are unmet refuses whole and journals nothing:
  failed attempts are not journaled, keeping the journal a
  record of evidence and state changes only.
- No demotion is specified by the roadmap, so none is
  invented: the cap never decreases in this module. That is
  an honest limit / design note, not a claim that demotion
  is undesirable.
- Currencies are validated against lifecycle.CURRENCIES,
  like insurance.py. Every currency starts at tier 0 with
  its clean clock at the genesis time passed to the
  constructor; the journal opens with a genesis entry
  recording it, so replay is self-contained. Event times
  are monotonic per currency: an event earlier than that
  currency's last recorded event refuses whole and journals
  nothing. Malformed input (bool is not an int anywhere)
  likewise refuses whole and journals nothing.

Honest limits. Design/test module, wired opt-in into the
composed mint path (composed.py: a handed-in clean-start
ladder gates mint and the backstop mint leg on
caller-supplied USD-equivalent figures, with ladder
evidence recorded through the composed keeper); without
that opt-in composition nothing here caps any actual
mint, and the wiring is prototype code, not Phase 3's
immutable mainnet cap. No mainnet, no real funds, no
token. Timestamps, draw/depeg facts and magnitudes are
caller assertions: there is no oracle authentication, no
proof a draw really happened, and the existence or quality
of a public post-mortem is not verified -- record_post_mortem
records the assertion that one exists. USD-equivalent
conversion of supply is the caller's problem. The hash
chain detects tampering with a presented journal copy; it
does not anchor one against an external copy.
"""

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import lifecycle  # noqa: E402

CAP_LADDER_VERSION = 1
CAP_LADDER_KIND = "sfd_cap_ladder"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-cap-ladder-v1\n"

# ROADMAP.md Phase 3 initial cap, then Phase 4 promotions,
# in USD-equivalent cents.
CAP_TIERS_USD_CENTS = (100_000_00, 1_000_000_00, 10_000_000_00)
# "6 months" operationalised as half a 365-day year
# (182.5 days = 15,768,000 s): a design choice, reopenable,
# not a roadmap quote.
CLEAN_PERIOD_SECONDS = 365 * 86_400 // 2
DEPEG_THRESHOLD_BPS = 100      # >1% ...
DEPEG_MAX_SECONDS = 3_600      # ... for >1 hour disqualifies
# Audit P1-4 / SOL-12.3 / SOL-03: near-miss accumulator and
# cumulative depeg budget over a rolling 30 days, fund
# adequacy gate on promotion, mint blocked while draw-paused.
NEAR_MISS_THRESHOLD_BPS = 50
NEAR_MISS_MAX_SECONDS = 4 * 3_600
DEPEG_WINDOW_SECONDS = 30 * 86_400
DEPEG_BUDGET_FREE_BPS = 25
DEPEG_BUDGET_BPS_SECONDS = 3_600 * 150
FUND_GATE_BPS = 250            # 2.5% of supply

_GENESIS_FIELDS = {"seq", "prev_hash", "kind", "genesis_at",
                   "currencies", "entry_hash"}
_DRAW_FIELDS = {"seq", "prev_hash", "kind", "currency", "now",
                "tier_after", "clean_since_after",
                "scaling_paused_after", "entry_hash"}
_DEPEG_FIELDS = {"seq", "prev_hash", "kind", "currency",
                 "magnitude_bps", "duration_seconds", "now",
                 "disqualifying", "tier_after",
                 "clean_since_after", "scaling_paused_after",
                 "entry_hash"}
_DEPEG_FIELDS_CURRENT = _DEPEG_FIELDS | {
    "near_miss_seconds_30d", "depeg_budget_bps_seconds_30d",
    "clock_reset"}
_POST_MORTEM_FIELDS = {"seq", "prev_hash", "kind", "currency",
                       "now", "tier_after", "clean_since_after",
                       "scaling_paused_after", "entry_hash"}
_ADVANCE_FIELDS = {"seq", "prev_hash", "kind", "currency",
                   "now", "tier_before", "tier_after",
                   "cap_usd_cents_after", "clean_since_after",
                   "scaling_paused_after", "entry_hash"}
_ADVANCE_FIELDS_CURRENT = _ADVANCE_FIELDS | {
    "fund_usd_cents", "supply_usd_cents"}
_FIELDS = {"genesis": _GENESIS_FIELDS, "draw": _DRAW_FIELDS,
           "depeg": _DEPEG_FIELDS,
           "post_mortem": _POST_MORTEM_FIELDS,
           "advance": _ADVANCE_FIELDS}


class CapLadderError(Exception):
    """Caller error or unloadable journal state. Every raise
    refuses whole: no state change, nothing journaled."""


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


# -- SOL-03 corrected redemption factor (candidate, disabled) -----------

@dataclass(frozen=True)
class RedemptionFactorUpdate:
    """Result of corrected_redemption_factor (all exact Fractions).

    r_new is the clamped factor; liability_cut_units is what the
    factor move actually removes from the liability;
    uncovered_shortfall_units is the part of the uncovered value
    the remaining liability could not absorb. The shortfall is
    always exposed: the clamp never hides insufficiency.
    liability_cut_units + uncovered_shortfall_units ==
    uncovered_value_units exactly."""

    r_new: Fraction
    uncovered_value_units: Fraction
    liability_cut_units: Fraction
    uncovered_shortfall_units: Fraction


def corrected_redemption_factor(r_old, uncovered_sats,
                                supply_units,
                                btc_price_units_per_btc):
    """SOL-03 global redemption factor R_X, corrected form.

    DISABLED CANDIDATE: nothing calls this. It is not wired
    into check_mint, any settlement, or any live path. The
    internal council decided with numbers on 2026-12-17
    (DECISIONS.md, B12 council section): the global factor is
    rejected for v1.0 Tier 1 -- no atomic carrier across
    bilateral CETs, no base in a correlated gap, and the cut
    would pay the safe vault's hedge provider -- and this
    candidate stays as the corrected algebra for a possible
    fungible Tier 2 behind that section's reopening gates.

    Source semantics (formal-solutions audit, SOL-03): R_X is a
    per-currency redemption scale, initialised at 1 and stated
    there as lying in (0, 1]; U is an uncovered deficit in sats
    at a gap settlement; S_X is the currency's supply; P is the
    BTC price in that currency, so the uncovered value is
    U * P / 10**8 in the currency's units. Here supply_units
    and btc_price_units_per_btc must use the same unit (for
    example both cents: supply in cents, price in cents per
    BTC). R = 0 is also accepted as an input even though the
    source states (0, 1]: 0 is the terminal state the clamp
    below can produce, and a further call must expose the full
    shortfall instead of erroring it away.

    The audited form R_new = R_old * (1 - U_value / S) is wrong
    twice, as measured in
    tests/test_audit_20261217_py.py::test_sol03_r_factor_divergence:
    the liability cut S * (R_old - R_new) is R_old * U_value, so
    at R_old = 1/2, S = 1000, U_value = 100 it cuts 50, not 100;
    and U_value > S drives R_new negative. Dividing the bracket
    by R_old would fix the cut but is undefined at R_old = 0.
    The equivalent subtractive form used here needs no such
    division:

        U_value = U * P / 10**8            (exact Fraction)
        absorbed = min(U_value, S * R_old) (liability available)
        R_new = R_old - absorbed / S       (in [0, R_old])
        shortfall = U_value - absorbed     (exposed, >= 0)

    So when the remaining liability suffices the cut is exactly
    U_value, never R_old * U_value; when it does not, R_new
    clamps at exactly 0 and the uncovered residual is returned
    rather than silently dropped. R_new never exceeds R_old:
    this factor only ever haircuts, it never restores.

    Exact arithmetic only: r_old must be an int or Fraction in
    [0, 1], the rest integers (uncovered_sats >= 0,
    supply_units > 0, btc_price_units_per_btc > 0). Bool,
    float, str and out-of-range inputs raise CapLadderError.
    Inputs are caller assertions: no price authentication, no
    proof the deficit or supply is real, and no atomicity or
    bank-run property is claimed for an unwired pure function.
    """
    if isinstance(r_old, bool) \
            or not isinstance(r_old, (int, Fraction)):
        raise CapLadderError(
            "r_old is not an exact int or Fraction")
    r_old = Fraction(r_old)
    if not 0 <= r_old <= 1:
        raise CapLadderError("r_old is outside [0, 1]")
    if not _is_int(uncovered_sats) or uncovered_sats < 0:
        raise CapLadderError(
            "uncovered_sats is not a non-negative integer")
    if not _is_int(supply_units) or supply_units <= 0:
        raise CapLadderError(
            "supply_units is not a positive integer")
    if not _is_int(btc_price_units_per_btc) \
            or btc_price_units_per_btc <= 0:
        raise CapLadderError(
            "btc_price_units_per_btc is not a positive integer")
    uncovered_value = Fraction(
        uncovered_sats * btc_price_units_per_btc, 100_000_000)
    absorbed = min(uncovered_value, supply_units * r_old)
    r_new = r_old - absorbed / supply_units
    # Explicit clamp as a belt over the algebra: absorbed is
    # already bounded by the remaining liability, so this can
    # only bind at the exact endpoints 0 and r_old.
    r_new = min(r_old, max(Fraction(0), r_new))
    return RedemptionFactorUpdate(
        r_new=r_new,
        uncovered_value_units=uncovered_value,
        liability_cut_units=absorbed,
        uncovered_shortfall_units=uncovered_value - absorbed)


class CapLadder:
    """Per-currency supply-cap evidence engine (see header).

    CapLadder(genesis_at) starts every currency at tier 0
    with its clean clock at genesis_at. CapLadder(journal=
    entries) replays a journal instead (genesis_at may also
    be given, and must then match the journal's genesis
    entry). Replay recomputes every derived field and
    rejects forged or tampered entries even if their hashes
    were recomputed; entry shapes are exact per kind."""

    def __init__(self, genesis_at=None, journal=None):
        self._journal = []
        self._state = {}  # currency -> state dict
        self._genesis_at = None
        if journal is None:
            self._apply_genesis(genesis_at)
            return
        if not isinstance(journal, list) or not journal:
            raise CapLadderError(
                "journal is not a non-empty list of entries")
        for raw in journal:
            self._load_entry(raw)
        if genesis_at is not None \
                and (not _is_int(genesis_at)
                     or genesis_at != self._genesis_at):
            raise CapLadderError(
                f"genesis_at {genesis_at!r} does not match the "
                f"journal genesis {self._genesis_at!r}")

    @classmethod
    def from_journal(cls, journal):
        """Replay a journal into a ladder (strict; see header)."""
        return cls(journal=journal)

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    @property
    def genesis_at(self):
        return self._genesis_at

    def to_dict(self):
        return {"version": CAP_LADDER_VERSION,
                "kind": CAP_LADDER_KIND,
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "journal"}:
            raise CapLadderError(
                "ladder state is not the exact writer shape")
        if not _is_int(data["version"]) \
                or data["version"] != CAP_LADDER_VERSION \
                or data["kind"] != CAP_LADDER_KIND:
            raise CapLadderError("ladder version/kind mismatch")
        return cls(journal=data["journal"])

    # -- events --------------------------------------------------------

    def record_draw(self, currency, now):
        """Record an insurance-fund draw for a currency: scaling
        pauses until a post-mortem and the clean clock resets
        to now. Returns the journal entry."""
        return copy.deepcopy(self._apply_draw(currency, now))

    def record_depeg(self, currency, magnitude_bps,
                     duration_seconds, now):
        """Record an observed depeg. Disqualifying (>100 bps
        and >3600 s) resets the clean clock to now; otherwise
        it is journaled as observed-but-clean evidence with
        the clock unchanged. Returns the journal entry."""
        return copy.deepcopy(self._apply_depeg(
            currency, magnitude_bps, duration_seconds, now))

    def record_post_mortem(self, currency, now):
        """Record the public post-mortem for a paused currency:
        clears the pause and restarts the clean clock at now
        (design choice, header). Refuses when not paused.
        Returns the journal entry."""
        return copy.deepcopy(
            self._apply_post_mortem(currency, now))

    def advance(self, currency, now, *, fund_usd_cents=None,
                supply_usd_cents=None):
        """Promote one tier iff not paused, not already at the
        top tier, and a full clean period has elapsed since
        clean_since; the clock restarts at now. One tier per
        call even if two periods elapsed. Unmet conditions
        refuse whole and journal nothing (failed attempts are
        not journaled). Returns the journal entry."""
        return copy.deepcopy(self._apply_advance(
            currency, now, fund_usd_cents=fund_usd_cents,
            supply_usd_cents=supply_usd_cents))

    # -- reporting -----------------------------------------------------

    def tier(self, currency):
        return self._require_currency(currency)["tier"]

    def cap_usd_cents(self, currency):
        """Current cap for the currency, USD-equivalent cents."""
        return CAP_TIERS_USD_CENTS[self.tier(currency)]

    def scaling_paused(self, currency):
        return self._require_currency(currency)["scaling_paused"]

    def clean_since(self, currency):
        """Start of the currency's current clean clock."""
        return self._require_currency(currency)["clean_since"]

    def next_advance_at(self, currency):
        """Earliest time advance could succeed, or None while
        scaling is paused or the top tier is reached. May be
        in the past if a clean period elapsed without an
        advance call yet."""
        state = self._require_currency(currency)
        if state["scaling_paused"] \
                or state["tier"] >= len(CAP_TIERS_USD_CENTS) - 1:
            return None
        return state["clean_since"] + CLEAN_PERIOD_SECONDS

    def check_mint(self, currency, current_supply_usd_cents,
                   mint_usd_cents, fund_usd_cents=None):
        """Pure check, journals nothing: True iff current
        supply + mint fits under the currency's effective cap
        (effective_cap_usd_cents: tier, fund-gated past the
        tier-0 bootstrap cap, DECISIONS.md section 24). All
        amounts are USD-equivalent cents supplied by the
        caller; no price conversion is invented here. Above
        tier 0 the fund figure is required -- omitting it
        raises instead of silently judging the tier alone."""
        self.cap_usd_cents(currency)  # currency must exist
        if not _is_int(current_supply_usd_cents) \
                or current_supply_usd_cents < 0:
            raise CapLadderError(
                "current_supply_usd_cents is not a "
                "non-negative integer")
        if not _is_int(mint_usd_cents) or mint_usd_cents <= 0:
            raise CapLadderError(
                "mint_usd_cents is not a positive integer")
        if self._require_currency(currency)["scaling_paused"]:
            return False  # SOL-12.3: no mint while draw-paused
        cap = self.effective_cap_usd_cents(currency,
                                           fund_usd_cents)
        return current_supply_usd_cents + mint_usd_cents <= cap

    def dynamic_cap_usd_cents(self, currency, fund_usd_cents):
        """Raw SOL-03 conditioned cap min(tier, fund/2.5%).
        Not the mint cap by itself: a zero fund at genesis
        would forbid the first mint that funds it, and
        DECISIONS.md section 21 already prices sub-2.5%
        coverage with the 1.5x class. effective_cap_usd_cents
        applies it with the tier-0 bootstrap floor."""
        if not _is_int(fund_usd_cents) or fund_usd_cents < 0:
            raise CapLadderError("fund_usd_cents malformed")
        return min(self.cap_usd_cents(currency),
                   fund_usd_cents * 10_000 // FUND_GATE_BPS)

    def effective_cap_usd_cents(self, currency,
                                fund_usd_cents=None):
        """The cap check_mint enforces (DECISIONS.md 24):
        min(tier cap, max(tier-0 cap, fund/2.5%)).

        At tier 0 this is the tier cap whatever the fund is,
        so genesis is never deadlocked and no fund figure is
        needed. Above tier 0, growth past the bootstrap cap
        is fund-gated: promotion alone unlocks nothing (a
        promotion earned at 2.5% of US$ 100,000 used to let
        supply jump to US$ 1,000,000 at 0.25% coverage), and
        a missing or malformed fund figure raises -- fail
        closed, never the tier alone. A fund that later
        shrinks (BTC crash, draw) blocks new mint above the
        shrunken cap; it forces no burn or settlement here
        (supply shrink is DECISIONS.md section 25). The fund
        figure is a caller-supplied USD-equivalent like the
        supply figure: the composed caller derives it from
        the insurance ledger's sats at the attested round's
        BTC/USD TWAP (composed.py _cap_check, never a caller
        assertion) and journals it with the cap facts.
        """
        tier_cap = self.cap_usd_cents(currency)
        if fund_usd_cents is not None and (
                not _is_int(fund_usd_cents)
                or fund_usd_cents < 0):
            raise CapLadderError("fund_usd_cents malformed")
        if self.tier(currency) == 0:
            return tier_cap
        if fund_usd_cents is None:
            raise CapLadderError(
                f"{currency} is above tier 0, so the mint cap "
                "is fund-gated (DECISIONS.md section 24) and "
                "fund_usd_cents is required; refusing rather "
                "than judging the tier alone")
        return min(tier_cap,
                   max(CAP_TIERS_USD_CENTS[0],
                       fund_usd_cents * 10_000 // FUND_GATE_BPS))

    # -- application (shared by live path and replay) ------------------

    def _apply_genesis(self, genesis_at):
        if not _is_int(genesis_at) or genesis_at < 0:
            raise CapLadderError(
                "genesis_at is not a non-negative integer; the "
                "genesis time is a required explicit input")
        entry = self._append({
            "kind": "genesis", "genesis_at": genesis_at,
            "currencies": sorted(lifecycle.CURRENCIES)})
        self._genesis_at = genesis_at
        self._state = {
            currency: {"tier": 0, "clean_since": genesis_at,
                       "scaling_paused": False,
                       "depeg_events": [],
                       "last_event_at": genesis_at}
            for currency in lifecycle.CURRENCIES}
        return entry

    def _apply_draw(self, currency, now):
        state = self._require_event(currency, now)
        entry = self._append({
            "kind": "draw", "currency": currency, "now": now,
            "tier_after": state["tier"],
            "clean_since_after": now,
            "scaling_paused_after": True})
        state["scaling_paused"] = True
        state["clean_since"] = now
        state["last_event_at"] = now
        return entry

    def _apply_depeg(self, currency, magnitude_bps,
                     duration_seconds, now, legacy=False):
        state = self._require_event(currency, now)
        if not _is_int(magnitude_bps) or magnitude_bps <= 0:
            raise CapLadderError(
                "magnitude_bps is not a positive integer")
        if not _is_int(duration_seconds) or duration_seconds <= 0:
            raise CapLadderError(
                "duration_seconds is not a positive integer")
        disqualifying = magnitude_bps > DEPEG_THRESHOLD_BPS \
            and duration_seconds > DEPEG_MAX_SECONDS
        state["depeg_events"].append(
            (now, magnitude_bps, duration_seconds))
        window = [e for e in state["depeg_events"]
                  if now - DEPEG_WINDOW_SECONDS < e[0] <= now]
        near = sum(d for _, m, d in window
                   if m > NEAR_MISS_THRESHOLD_BPS)
        budget = sum(max(0, m - DEPEG_BUDGET_FREE_BPS) * d
                     for _, m, d in window)
        clock_reset = disqualifying or (
            not legacy and (near > NEAR_MISS_MAX_SECONDS
                            or budget > DEPEG_BUDGET_BPS_SECONDS))
        clean_since_after = now if clock_reset \
            else state["clean_since"]
        body = {
            "kind": "depeg", "currency": currency,
            "magnitude_bps": magnitude_bps,
            "duration_seconds": duration_seconds, "now": now,
            "disqualifying": disqualifying,
            "tier_after": state["tier"],
            "clean_since_after": clean_since_after,
            "scaling_paused_after": state["scaling_paused"]}
        if not legacy:
            body.update(near_miss_seconds_30d=near,
                        depeg_budget_bps_seconds_30d=budget,
                        clock_reset=clock_reset)
        entry = self._append(body)
        state["clean_since"] = clean_since_after
        state["last_event_at"] = now
        return entry

    def _apply_post_mortem(self, currency, now):
        state = self._require_event(currency, now)
        if not state["scaling_paused"]:
            raise CapLadderError(
                f"scaling for {currency} is not paused; a "
                "post-mortem only clears a draw pause")
        entry = self._append({
            "kind": "post_mortem", "currency": currency,
            "now": now, "tier_after": state["tier"],
            "clean_since_after": now,
            "scaling_paused_after": False})
        state["scaling_paused"] = False
        state["clean_since"] = now
        state["last_event_at"] = now
        return entry

    def _apply_advance(self, currency, now, fund_usd_cents=None,
                       supply_usd_cents=None, legacy=False):
        state = self._require_event(currency, now)
        if state["scaling_paused"]:
            raise CapLadderError(
                f"scaling for {currency} is paused after an "
                "insurance draw until a public post-mortem")
        if state["tier"] >= len(CAP_TIERS_USD_CENTS) - 1:
            raise CapLadderError(
                f"{currency} is already at the top cap tier "
                f"{state['tier']}; the roadmap ladder ends at "
                "US$ 10,000,000")
        if now - state["clean_since"] < CLEAN_PERIOD_SECONDS:
            raise CapLadderError(
                f"{currency} clean period incomplete: clean "
                f"since {state['clean_since']}, advance "
                f"available at "
                f"{state['clean_since'] + CLEAN_PERIOD_SECONDS}, "
                f"now {now}")
        if not legacy:
            if not _is_int(fund_usd_cents) or fund_usd_cents < 0 \
                    or not _is_int(supply_usd_cents) \
                    or supply_usd_cents < 0:
                raise CapLadderError(
                    "advance requires fund_usd_cents and "
                    "supply_usd_cents as non-negative integers "
                    "(fund adequacy gate, audit P1-4)")
            if fund_usd_cents * 10_000 \
                    < supply_usd_cents * FUND_GATE_BPS:
                raise CapLadderError(
                    f"insurance fund {fund_usd_cents} is below "
                    f"2.5% of supply {supply_usd_cents}; cap "
                    "promotion refused (SOL-03)")
        tier_after = state["tier"] + 1
        body = {
            "kind": "advance", "currency": currency, "now": now,
            "tier_before": state["tier"],
            "tier_after": tier_after,
            "cap_usd_cents_after":
                CAP_TIERS_USD_CENTS[tier_after],
            "clean_since_after": now,
            "scaling_paused_after": False}
        if not legacy:
            body.update(fund_usd_cents=fund_usd_cents,
                        supply_usd_cents=supply_usd_cents)
        entry = self._append(body)
        state["tier"] = tier_after
        state["clean_since"] = now
        state["last_event_at"] = now
        return entry

    # -- guards / helpers ------------------------------------------------

    def _require_currency(self, currency):
        if not isinstance(currency, str) \
                or currency not in lifecycle.CURRENCIES:
            raise CapLadderError(
                f"currency {currency!r} is not one of "
                f"{sorted(lifecycle.CURRENCIES)}")
        if currency not in self._state:
            raise CapLadderError(
                "ladder has no genesis yet; a journal must "
                "open with its genesis entry")
        return self._state[currency]

    def _require_event(self, currency, now):
        state = self._require_currency(currency)
        if not _is_int(now) or now < 0:
            raise CapLadderError(
                "now is not a non-negative integer")
        if now < state["last_event_at"]:
            raise CapLadderError(
                f"event time {now} for {currency} is before "
                f"its last recorded event "
                f"{state['last_event_at']}; event times are "
                "monotonic per currency")
        return state

    def _append(self, body):
        entry = {"seq": len(self._journal),
                 "prev_hash": self._journal[-1]["entry_hash"]
                 if self._journal else GENESIS_PREV_HASH,
                 **body}
        entry["entry_hash"] = _entry_hash(entry)
        self._journal.append(entry)
        return entry

    # -- replay ----------------------------------------------------------

    def _load_entry(self, raw):
        if not isinstance(raw, dict):
            raise CapLadderError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind")) \
            if isinstance(raw.get("kind"), str) else None
        current = {"depeg": _DEPEG_FIELDS_CURRENT,
                   "advance": _ADVANCE_FIELDS_CURRENT}.get(
                       raw.get("kind")) \
            if isinstance(raw.get("kind"), str) else None
        if fields is None or set(raw) not in (fields, current):
            raise CapLadderError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise CapLadderError(
                f"journal entry does not canonicalize: {exc}") \
                from exc
        if entry["seq"] != len(self._journal) \
                or isinstance(entry["seq"], bool):
            raise CapLadderError(
                "journal seq breaks the chain order")
        expected_prev = self._journal[-1]["entry_hash"] \
            if self._journal else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise CapLadderError(
                "journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise CapLadderError(
                "journal entry_hash does not recompute")
        kind = entry["kind"]
        if kind == "genesis":
            if self._journal:
                raise CapLadderError(
                    "genesis entry is not the journal's first")
            rebuilt = self._apply_genesis(entry["genesis_at"])
        else:
            if not self._journal:
                raise CapLadderError(
                    "journal does not open with a genesis entry")
            if kind == "draw":
                rebuilt = self._apply_draw(
                    entry["currency"], entry["now"])
            elif kind == "depeg":
                rebuilt = self._apply_depeg(
                    entry["currency"], entry["magnitude_bps"],
                    entry["duration_seconds"], entry["now"],
                    legacy="clock_reset" not in entry)
            elif kind == "post_mortem":
                rebuilt = self._apply_post_mortem(
                    entry["currency"], entry["now"])
            else:  # advance
                rebuilt = self._apply_advance(
                    entry["currency"], entry["now"],
                    fund_usd_cents=entry.get("fund_usd_cents"),
                    supply_usd_cents=entry.get("supply_usd_cents"),
                    legacy="fund_usd_cents" not in entry)
        if rebuilt != entry:
            raise CapLadderError(
                "journal entry does not recompute from the "
                "ladder state at that point: the tier, clock, "
                "pause flag or cap was forged or tampered with")
