#!/usr/bin/env python3
"""Exhaustive property verification of the SFD forwards math.

Phase 3 preparation (ROADMAP.md: formal verification), fourth
part, done locally ahead of that phase and mirroring
scripts/verify_payout_properties.py,
scripts/verify_amm_properties.py and
scripts/verify_insurance_properties.py. This is property
verification over a broad deterministic grid -- it is NOT a
formal proof and NOT an independent audit; both Phase 3
audits and any mainnet step remain future and owner-gated,
and forwards themselves launch in Phase 4, after spot is
proven (whitepaper section 4.4, roadmap Phase 4).

The oracle is the specification, not the implementation:

- WHITEPAPER.md section 4.4: a forward is a DLC with a future
  settlement date between a hedger and a hedge provider, a
  premium paid to the HP, no margin calls, both sides fully
  collateralized at inception, payout bounded by the DLC
  range, rolls if the move exceeds +-30% before maturity;
  the exporter locks a guaranteed amount (spot proceeds plus
  forward profit equal the locked amount inside the range).
- prototype/forwards.py header (the module's documented
  design): EUR/USD only, tenors 7/30/90 days, strike and
  premium are required agreed inputs (no pricing model),
  the DLC range is [0.5x, 2.0x] applied to both the spot leg
  (clamped to [ceil(K/2), 2K]) and the BTC conversion leg
  (clamped to [ceil(P0/2), 2*P0]); each side posts at least
  its bounded worst case (hedger 2x, HP 1x the locked amount
  in sats at the inception BTC price P0, ceiling-rounded);
  settlement pnl is floor(notional * (K - S) * 100 / BTC
  price) in sats; outside the range the payout is the
  boundary amount with cap flags naming the leg and
  direction; excess collateral is part of that side's
  payout; the premium is accounted separately, never netted
  into the settlement split.

Where a spec formula itself is the oracle (the ceiling
collateral bounds and the floor pnl), it is asserted as
exact-rational bounds (required - 1 < exact worst case <=
required, pnl <= exact < pnl + 1), never by copying the
integer expression from prototype/forwards.py. Everything
else is a spec-level invariant: conservation, non-negative
payouts at required collateral (the no-margin-call claim),
clamping and cap-flag behaviour, the guaranteed-amount
identity inside the range and its measured break outside
it, monotonicity, splitting/scaling bounds, excess
pass-through, trigger boundaries, refusal atomicity of the
open-terms validation.

Honest scope: the pure functions (required_collateral_sats,
settlement_amounts, the +-30% trigger) are verified over
the full grid. The pure functions do not validate their
inputs -- validation lives in open_forward/_validate_open_
terms, whose refusal matrix is checked here; calling the
pure math with malformed inputs (zero/negative prices) is
measured and reported, not asserted away. The journal,
booking and roll application layers are covered by
prototype/tests/test_forwards.py, not re-verified here;
the roll successor's re-derived collateral is composed
from the two pure functions and its top-up measured.

Usage: python3 scripts/verify_forwards_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prototype"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import forwards  # noqa: E402
import lifecycle  # noqa: E402


class Results:
    """Per-property check counts, worst measured values, failures.

    Refusals are counted separately (self.refusals) and never
    counted as passes of a property; only the atomicity of a
    refusal is a check."""

    def __init__(self):
        self.counts = {}
        self.worst = {}       # name -> (Fraction, description), max |.|
        self.worst_max = {}   # name -> (Fraction, description), signed max
        self.worst_min = {}   # name -> (Fraction, description), signed min
        self.refusals = {}    # kind -> count
        self.failures = []    # (property, counterexample text)

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok and len(self.failures) < 20:
            self.failures.append((name, counterexample))
        return ok

    def measure(self, name, value, description):
        value = abs(Fraction(value))
        if name not in self.worst or value > self.worst[name][0]:
            self.worst[name] = (value, description)

    def measure_max(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_max or value > self.worst_max[name][0]:
            self.worst_max[name] = (value, description)

    def measure_min(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_min or value < self.worst_min[name][0]:
            self.worst_min[name] = (value, description)

    def refuse(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1


def check_constants(r):
    # Spec constants (whitepaper section 4.4; forwards header;
    # roadmap Phase 4 tenors; lifecycle roll trigger).
    r.check("constants", forwards.TENORS_DAYS == (7, 30, 90))
    r.check("constants", forwards.STRIKE_MIN_MICRO == 500_000
            and forwards.STRIKE_MAX_MICRO == 2_000_000)
    r.check("constants", forwards.SECONDS_PER_DAY == 86_400)
    r.check("constants", lifecycle.ROLL_TRIGGER_BPS == 3_000)
    r.check("constants", forwards.PAIR_LABEL == "EUR/USD")


# Grids: notionals from 1 cent (dust) to 10^10 EUR, strikes at
# and inside the attestation sanity range including odd
# micro values (ceil(K/2) boundaries), inception BTC prices
# from dust to 10^10 USD including odd cents.
NOTIONAL_FULL = [1, 2, 100, 9_999, 100_000, 10_000_000, 10**12]
NOTIONAL_REDUCED = [1, 100_000, 10_000_000]
STRIKE_FULL = [500_000, 500_001, 1_080_000, 1_080_001, 1_999_999,
               2_000_000]
STRIKE_REDUCED = [500_001, 1_080_000, 2_000_000]
P0_FULL = [3, 999_999, 9_000_000, 9_000_001, 10**12]
P0_REDUCED = [999_999, 9_000_000, 9_000_001, 10**12]


def _locked_sats_exact(notional, strike, p0):
    """Locked amount in sats at P0, exact: notional cents of
    EUR at strike micro USD/EUR is notional*strike microcents
    of USD; at p0 cents/BTC that is the fraction below. This
    is the section 4.4 guaranteed amount converted at P0 --
    the spec quantity both collateral sides are multiples
    of, not a copy of the implementation's integer form."""
    return Fraction(notional * strike, 1_000_000) \
        * Fraction(100_000_000, p0)


def check_required_collateral(r, reduced):
    """Header: hedger posts 2x and HP 1x the locked amount in
    sats at P0, ceiling-rounded, each covering its bounded
    worst case over the [0.5x, 2.0x] range."""
    notionals = NOTIONAL_REDUCED if reduced else NOTIONAL_FULL
    strikes = STRIKE_REDUCED if reduced else STRIKE_FULL
    p0s = P0_REDUCED if reduced else P0_FULL
    for notional in notionals:
        for strike in strikes:
            for p0 in p0s:
                hedger, hp = forwards.required_collateral_sats(
                    notional, strike, p0)
                base = _locked_sats_exact(notional, strike, p0)
                where = f"N={notional} K={strike} P0={p0}"
                # Ceiling bounds: each side covers its exact
                # worst case (2x / 1x the locked amount), by
                # less than 1 sat of ceiling excess.
                r.check("collateral_hp_ceiling",
                        hp - 1 < base <= hp and hp >= 1,
                        f"{where} hp={hp} base={base}")
                r.check("collateral_hedger_ceiling",
                        hedger - 1 < 2 * base <= hedger
                        and hedger >= 1,
                        f"{where} hedger={hedger} 2base={2 * base}")
                r.measure("collateral_hp_ceiling", hp - base, where)
                r.measure("collateral_hedger_ceiling",
                          hedger - 2 * base, where)
                # Asymmetry: hedger is 2x HP up to the two
                # ceilings (EUR doubling hurts twice what EUR
                # halving gains).
                r.check("collateral_asymmetry_2_to_1",
                        0 <= 2 * hp - hedger <= 1,
                        f"{where} hedger={hedger} hp={hp}")
                # Capital locked: total is 3x the locked amount
                # up to < 2 sats of ceiling; measured as a
                # ratio, dust notionals lock far more than 3x
                # in relative terms (1-sat minimums).
                total = hedger + hp
                r.check("collateral_total_3x_bounds",
                        3 * base <= total < 3 * base + 2,
                        f"{where} total={total} 3base={3 * base}")
                r.measure_max("collateral_total_ratio_to_locked",
                              Fraction(total, 1) / base, where)
                # Dust floor: a locked amount under 1 sat still
                # requires 1 sat from each side.
                if base <= Fraction(1, 2):
                    r.check("collateral_dust_floor",
                            hedger == 1 and hp == 1,
                            f"{where} hedger={hedger} hp={hp} "
                            f"base={base}")
    # Monotonicity: non-decreasing in notional and strike,
    # non-increasing in inception BTC price.
    for strike in strikes:
        for p0 in p0s:
            prev = None
            for notional in sorted(notionals):
                req = forwards.required_collateral_sats(
                    notional, strike, p0)
                if prev is not None:
                    r.check("collateral_monotonic_notional",
                            req[0] >= prev[0] and req[1] >= prev[1],
                            f"K={strike} P0={p0} N={notional} "
                            f"{prev}->{req}")
                prev = req
    for notional in notionals:
        for p0 in p0s:
            prev = None
            for strike in sorted(strikes):
                req = forwards.required_collateral_sats(
                    notional, strike, p0)
                if prev is not None:
                    r.check("collateral_monotonic_strike",
                            req[0] >= prev[0] and req[1] >= prev[1],
                            f"N={notional} P0={p0} K={strike} "
                            f"{prev}->{req}")
                prev = req
        for strike in strikes:
            prev = None
            for p0 in sorted(p0s):
                req = forwards.required_collateral_sats(
                    notional, strike, p0)
                if prev is not None:
                    r.check("collateral_monotonic_p0",
                            req[0] <= prev[0] and req[1] <= prev[1],
                            f"N={notional} K={strike} P0={p0} "
                            f"{prev}->{req}")
                prev = req
    # Splitting a notional across two forwards never lowers
    # total required collateral and raises it by at most 1
    # sat per side (ceiling subadditivity, reversed): the
    # dust-splitting cost, measured.
    for strike in strikes:
        for p0 in p0s:
            for a in notionals:
                for b in notionals:
                    ha, pa = forwards.required_collateral_sats(
                        a, strike, p0)
                    hb, pb = forwards.required_collateral_sats(
                        b, strike, p0)
                    hab, pab = forwards.required_collateral_sats(
                        a + b, strike, p0)
                    r.check("collateral_splitting_bounds",
                            hab <= ha + hb <= hab + 1
                            and pab <= pa + pb <= pab + 1,
                            f"K={strike} P0={p0} a={a} b={b} "
                            f"hedger {hab} vs {ha + hb}, "
                            f"hp {pab} vs {pa + pb}")
                    r.measure_max("collateral_splitting_cost_sats",
                                  (ha + hb - hab) + (pa + pb - pab),
                                  f"K={strike} P0={p0} a={a} b={b}")
    # Doubling the notional doubles required collateral up to
    # 1 sat per side of ceiling.
    for notional in notionals:
        for strike in strikes:
            for p0 in p0s:
                h1, p1 = forwards.required_collateral_sats(
                    notional, strike, p0)
                h2, p2 = forwards.required_collateral_sats(
                    2 * notional, strike, p0)
                r.check("collateral_doubling_bounds",
                        2 * h1 - 1 <= h2 <= 2 * h1
                        and 2 * p1 - 1 <= p2 <= 2 * p1,
                        f"N={notional} K={strike} P0={p0} "
                        f"({h1},{p1})->({h2},{p2})")


def _state(notional, strike, p0, hedger_excess=0, hp_excess=0):
    hedger_req, hp_req = forwards.required_collateral_sats(
        notional, strike, p0)
    return {
        "eur_notional_cents": notional,
        "strike_micro": strike,
        "inception_btc_usd_cents": p0,
        "hedger_collateral_sats": hedger_req + hedger_excess,
        "hp_collateral_sats": hp_req + hp_excess,
        "_hedger_req": hedger_req, "_hp_req": hp_req}


def _spot_grid(strike, reduced):
    ceil_half = -(-strike // 2)
    values = [1, strike // 4, ceil_half - 1, ceil_half,
              7 * strike // 10, strike - 1, strike, strike + 1,
              13 * strike // 10, 2 * strike - 1, 2 * strike,
              2 * strike + 1, 10 * strike]
    if reduced:
        values = [1, ceil_half - 1, ceil_half, strike,
                  2 * strike, 2 * strike + 1, 10 * strike]
    return sorted({v for v in values if v >= 1})


def _btc_grid(p0, reduced):
    ceil_half = -(-p0 // 2)
    values = [1, p0 // 4, ceil_half - 1, ceil_half, p0 - 1, p0,
              p0 + 1, 2 * p0 - 1, 2 * p0, 2 * p0 + 1, 10 * p0]
    if reduced:
        values = [1, ceil_half - 1, ceil_half, p0, 2 * p0,
                  2 * p0 + 1, 10 * p0]
    return sorted({v for v in values if v >= 1})


def check_settlement(r, reduced):
    """Header/section 4.4: bounded cash settlement, exact
    conservation, no margin calls (payouts non-negative at
    required collateral over the whole grid, inside and
    outside the range), cap flags, guaranteed amount."""
    notionals = NOTIONAL_REDUCED if reduced else NOTIONAL_FULL
    strikes = STRIKE_REDUCED if reduced else STRIKE_FULL
    p0s = P0_REDUCED if reduced else P0_FULL
    for notional in notionals:
        for strike in strikes:
            for p0 in p0s:
                state = _state(notional, strike, p0)
                hedger_req = state.pop("_hedger_req")
                hp_req = state.pop("_hp_req")
                total_coll = (state["hedger_collateral_sats"]
                              + state["hp_collateral_sats"])
                locked_microcents = notional * strike
                for spot in _spot_grid(strike, reduced):
                    for btc in _btc_grid(p0, reduced):
                        amounts = forwards.settlement_amounts(
                            state, spot, btc)
                        where = (f"N={notional} K={strike} "
                                 f"P0={p0} S={spot} BTC={btc}")
                        pnl = amounts["pnl_sats"]
                        hedger_pay = amounts["hedger_payout_sats"]
                        hp_pay = amounts["hp_payout_sats"]
                        s_clamped = amounts["spot_clamped_micro"]
                        b_clamped = amounts["btc_clamped_cents"]
                        # Conservation: the two payouts are
                        # exactly the posted collateral (premium
                        # is outside the split, never netted).
                        r.check("settlement_conservation",
                                hedger_pay + hp_pay == total_coll
                                and amounts["total_collateral_sats"]
                                == total_coll,
                                f"{where} payouts {hedger_pay}+"
                                f"{hp_pay} != {total_coll}")
                        # No margin calls: at exactly required
                        # collateral neither payout is ever
                        # negative, however far spot/BTC move,
                        # and neither exceeds the total.
                        r.check("settlement_payouts_nonnegative",
                                0 <= hedger_pay <= total_coll
                                and 0 <= hp_pay <= total_coll,
                                f"{where} payouts "
                                f"({hedger_pay},{hp_pay})")
                        r.measure_min("settlement_min_payout_sats",
                                      min(hedger_pay, hp_pay), where)
                        # Pnl bounded by the other side's
                        # required collateral: the hedger can
                        # lose at most its 2x, gain at most
                        # the HP's 1x.
                        r.check("settlement_pnl_bounds",
                                -hedger_req <= pnl <= hp_req,
                                f"{where} pnl={pnl} bounds "
                                f"[-{hedger_req},{hp_req}]")
                        # Clamping: clamped legs inside
                        # [0.5x, 2.0x] (ceiling on the low
                        # bound), cap flags name leg/direction,
                        # uncapped legs pass through unchanged,
                        # capped legs sit on the boundary.
                        spot_low = 2 * spot < strike
                        spot_high = spot > 2 * strike
                        btc_low = 2 * btc < p0
                        btc_high = btc > 2 * p0
                        r.check("settlement_clamp_bounds",
                                Fraction(strike, 2) <= s_clamped
                                <= 2 * strike
                                and Fraction(p0, 2) <= b_clamped
                                <= 2 * p0,
                                f"{where} clamped "
                                f"({s_clamped},{b_clamped})")
                        r.check("settlement_cap_flags",
                                amounts["spot_capped"]
                                == ("low" if spot_low else
                                    "high" if spot_high else None)
                                and amounts["btc_capped"]
                                == ("low" if btc_low else
                                    "high" if btc_high else None),
                                f"{where} flags "
                                f"({amounts['spot_capped']},"
                                f"{amounts['btc_capped']})")
                        r.check("settlement_clamp_behaviour",
                                (s_clamped == spot
                                 if not (spot_low or spot_high)
                                 else s_clamped == 2 * strike
                                 if spot_high
                                 else Fraction(strike, 2)
                                 <= s_clamped
                                 < Fraction(strike, 2) + 1)
                                and (b_clamped == btc
                                     if not (btc_low or btc_high)
                                     else b_clamped == 2 * p0
                                     if btc_high
                                     else Fraction(p0, 2)
                                     <= b_clamped
                                     < Fraction(p0, 2) + 1),
                                f"{where} clamped "
                                f"({s_clamped},{b_clamped})")
                        # Floor pnl: within [0, 1) sat below the
                        # exact rational pnl at the clamped
                        # legs. The floor systematically
                        # favours the HP by that fraction --
                        # measured, including when the hedger
                        # loses (floor of a negative is more
                        # negative).
                        exact_pnl = Fraction(
                            notional * (strike - s_clamped),
                            1_000_000) * Fraction(100_000_000,
                                                  b_clamped)
                        r.check("settlement_pnl_floor",
                                pnl <= exact_pnl < pnl + 1,
                                f"{where} pnl={pnl} "
                                f"exact={exact_pnl}")
                        r.measure("settlement_pnl_floor",
                                  exact_pnl - pnl, where)
                        if exact_pnl != 0:
                            r.measure_max(
                                "settlement_floor_relative_error",
                                (exact_pnl - pnl) / abs(exact_pnl),
                                where)
                        # Pnl sign follows spot vs strike; at
                        # the strike pnl is exactly 0 and both
                        # sides recover their collateral.
                        r.check("settlement_pnl_sign",
                                (pnl >= 0 if s_clamped < strike
                                 else pnl <= -1
                                 if s_clamped > strike
                                 else pnl == 0),
                                f"{where} pnl={pnl} "
                                f"s_clamped={s_clamped}")
                        if spot == strike and btc == p0:
                            r.check("settlement_at_strike",
                                    pnl == 0
                                    and hedger_pay
                                    == state[
                                        "hedger_collateral_sats"]
                                    and hp_pay
                                    == state["hp_collateral_sats"],
                                    f"{where} pnl={pnl}")
                        # Guaranteed amount (section 4.4):
                        # spot proceeds plus forward profit
                        # equal the locked amount exactly in
                        # USD terms at the attested spot --
                        # the identity the cap then breaks in
                        # sats terms outside the range.
                        r.check("settlement_guaranteed_amount_usd",
                                amounts["spot_proceeds_microcents"]
                                + amounts["pnl_usd_microcents"]
                                == locked_microcents
                                and amounts[
                                    "locked_usd_microcents"]
                                == locked_microcents,
                                f"{where} proceeds+pnl != locked")
                        # Effective hedged total with the
                        # bounded (clamped) pnl, as a ratio of
                        # locked: exactly 1 inside the spot
                        # range; outside it the guarantee is
                        # capped -- measured both ways. Below
                        # the range the hedger keeps only
                        # ~half the locked amount; above it
                        # the total exceeds locked without
                        # bound as spot rises (HP loss capped,
                        # hedger windfall not).
                        effective = Fraction(
                            notional * spot
                            + notional * (strike - s_clamped),
                            locked_microcents)
                        if not (spot_low or spot_high):
                            r.check(
                                "settlement_guarantee_inside_range",
                                effective == 1,
                                f"{where} effective={effective}")
                        else:
                            r.measure_max(
                                "settlement_guarantee_ratio_capped",
                                effective, where)
                            r.measure_min(
                                "settlement_guarantee_ratio_capped",
                                effective, where)
    # Monotonicity sweeps on representative states: pnl
    # non-increasing in spot; in BTC price it moves toward
    # zero from either side (a higher BTC price makes a
    # positive pnl fewer sats and a negative pnl less
    # negative), never crossing sign.
    for notional, strike, p0 in (
            (10_000_000, 1_080_000, 9_000_000),
            (100, 500_001, 999_999),
            (1, 2_000_000, 9_000_001)):
        state = _state(notional, strike, p0)
        state.pop("_hedger_req"); state.pop("_hp_req")
        prev = None
        for spot in _spot_grid(strike, False):
            pnl = forwards.settlement_amounts(
                state, spot, p0)["pnl_sats"]
            if prev is not None:
                r.check("settlement_monotonic_spot", pnl <= prev,
                        f"N={notional} K={strike} S={spot} "
                        f"pnl {prev}->{pnl}")
            prev = pnl
        for spot in (strike // 2, strike, 2 * strike):
            prev = None
            for btc in _btc_grid(p0, False):
                pnl = forwards.settlement_amounts(
                    state, spot, btc)["pnl_sats"]
                if prev is not None:
                    if spot < strike:
                        ok = pnl <= prev
                    elif spot > strike:
                        ok = pnl >= prev
                    else:
                        ok = pnl == 0
                    r.check("settlement_monotonic_btc", ok,
                            f"N={notional} K={strike} S={spot} "
                            f"BTC={btc} pnl {prev}->{pnl}")
                prev = pnl
    # Excess collateral passes through exactly: posting X
    # extra sats returns exactly X extra to that side and
    # leaves pnl and the other payout unchanged.
    base_state = _state(10_000_000, 1_080_000, 9_000_000)
    base_state.pop("_hedger_req"); base_state.pop("_hp_req")
    for spot, btc in ((540_000, 4_500_000), (1_080_000, 9_000_000),
                      (2_160_000, 4_500_000), (10_800_000, 90_000_000)):
        base = forwards.settlement_amounts(base_state, spot, btc)
        for excess in (1, 50_000, 10**9):
            for side in ("hedger", "hp"):
                state = dict(base_state)
                state[f"{side}_collateral_sats"] += excess
                amounts = forwards.settlement_amounts(
                    state, spot, btc)
                other = "hp" if side == "hedger" else "hedger"
                r.check("settlement_excess_passthrough",
                        amounts[f"{side}_payout_sats"]
                        == base[f"{side}_payout_sats"] + excess
                        and amounts[f"{other}_payout_sats"]
                        == base[f"{other}_payout_sats"]
                        and amounts["pnl_sats"] == base["pnl_sats"],
                        f"S={spot} BTC={btc} side={side} "
                        f"excess={excess}")
    # Splitting a notional across two forwards: combined pnl
    # differs from the whole by at most 1 sat of flooring
    # (whole - sum of floors is 0 or 1), measured.
    for strike, p0 in ((1_080_000, 9_000_000), (500_001, 999_999)):
        for a, b in ((1, 1), (100, 9_999), (5_000_000, 5_000_000),
                     (1, 10_000_000)):
            for spot in _spot_grid(strike, True):
                for btc in _btc_grid(p0, True):
                    def pnl_of(n):
                        st = _state(n, strike, p0)
                        st.pop("_hedger_req"); st.pop("_hp_req")
                        return forwards.settlement_amounts(
                            st, spot, btc)["pnl_sats"]
                    diff = pnl_of(a + b) - pnl_of(a) - pnl_of(b)
                    r.check("settlement_splitting_bounds",
                            diff in (0, 1),
                            f"K={strike} P0={p0} a={a} b={b} "
                            f"S={spot} BTC={btc} diff={diff}")
                    r.measure_max("settlement_splitting_diff_sats",
                                  diff, f"K={strike} a={a} b={b}")


def check_trigger(r, reduced):
    """Section 4.4: rolls if the move exceeds +-30% before
    maturity. The documented trigger is inclusive at exactly
    +-30% (spot >= 1.3K or spot <= 0.7K), checked as exact
    rational comparisons around both boundaries."""
    strikes = STRIKE_REDUCED if reduced else STRIKE_FULL + [
        999_999, 1_234_567]
    for strike in strikes:
        # Boundary neighbourhoods in micro units.
        candidates = set()
        for num, den in ((13, 10), (7, 10)):
            boundary = Fraction(strike * num, den)
            floor_b = boundary.numerator // boundary.denominator
            for delta in (-2, -1, 0, 1, 2):
                candidates.add(floor_b + delta)
        candidates.update({1, strike // 2, strike - 1, strike,
                           strike + 1, 2 * strike, 10 * strike})
        for spot in sorted(c for c in candidates if c >= 1):
            due = forwards._trigger_due(strike, spot)
            expected = (Fraction(spot, strike) >= Fraction(13, 10)
                        or Fraction(spot, strike)
                        <= Fraction(7, 10))
            r.check("trigger_boundaries_exact", due == expected,
                    f"K={strike} S={spot} due={due}")
        # Inside the open band (0.7K, 1.3K) never due; the
        # band is not reciprocal-symmetric (1/1.3 = 0.769, not
        # 0.7), so a +30% move rolled and re-anchored needs a
        # further -30% -- to 0.91 of the original strike --
        # to trigger back. Measured as ratios.
        r.measure_max("trigger_band_reciprocal_gap",
                      Fraction(10, 13) - Fraction(7, 10),
                      f"K={strike}")
    # Due reason composition: trigger and/or maturity.
    maturity = 1_800_000_000
    cases = [
        (1_080_000, maturity - 1, None),
        (1_404_000, maturity - 1, "trigger"),
        (756_000, maturity - 1, "trigger"),
        (1_080_000, maturity, "maturity"),
        (1_404_000, maturity, "trigger_and_maturity"),
        (None, maturity, None),
        (1_404_000, None, None),
    ]
    for spot, signed_at, expected in cases:
        reason = forwards._due_reason(1_080_000, spot, signed_at,
                                      maturity)
        r.check("trigger_due_reason", reason == expected,
                f"S={spot} signed_at={signed_at} reason={reason}")


def check_roll_composition(r, reduced):
    """Roll composition of the pure functions (header): at a
    +-30% trigger the successor re-anchors at attested spot
    and BTC price with re-derived collateral; each side's
    old payout funds its successor side. The top-up a side
    must add is measured against its original collateral --
    a simultaneous BTC halving can make it exceed the
    original posting, which is a liquidity fact of the
    design, not a margin call on the old forward."""
    notional, strike, p0 = 10_000_000, 1_080_000, 9_000_000
    state = _state(notional, strike, p0)
    hedger_req = state.pop("_hedger_req")
    hp_req = state.pop("_hp_req")
    # Trigger spots inside the attestation sanity range
    # [500_000, 2_000_000] a signed round can actually attest.
    spots = [500_000, 756_000, 1_404_000, 2_000_000] \
        if not reduced else [756_000, 1_404_000]
    btcs = [4_500_000, 9_000_000, 18_000_000] if not reduced \
        else [4_500_000, 18_000_000]
    for spot in spots:
        for btc in btcs:
            amounts = forwards.settlement_amounts(state, spot, btc)
            succ_hedger, succ_hp = \
                forwards.required_collateral_sats(
                    notional, spot, btc)
            where = f"S={spot} BTC={btc}"
            for side, payout, succ_req, orig_req in (
                    ("hedger", amounts["hedger_payout_sats"],
                     succ_hedger, hedger_req),
                    ("hp", amounts["hp_payout_sats"],
                     succ_hp, hp_req)):
                top_up = max(0, succ_req - payout)
                excess = max(0, payout - succ_req)
                # Funding identity: payout + top-up - excess
                # is exactly the successor requirement, and
                # top-up/excess never both positive.
                r.check("roll_successor_funding_identity",
                        payout + top_up - excess == succ_req
                        and top_up * excess == 0
                        and payout >= 0,
                        f"{where} side={side} payout={payout} "
                        f"succ_req={succ_req}")
                r.measure_max(
                    f"roll_{side}_top_up_ratio_to_original",
                    Fraction(top_up, orig_req), where)
                r.measure_max(f"roll_{side}_top_up_sats",
                              top_up, where)


def check_open_validation(r, reduced):
    """Open-terms validation refusals (the pure math itself
    does not validate -- see check_pure_math_malformed).
    Refusals are counted separately; the validator is pure,
    so atomicity is that it returns nothing and the valid
    terms still validate afterwards."""
    valid = dict(
        forward_id="fwd-1", hedger_id="hedger-1", hp_id="hp-1",
        eur_notional_cents=10_000_000, strike_micro=1_080_000,
        inception_btc_usd_cents=9_000_000, premium_sats=50_000,
        tenor_days=30, inception_at=1_796_990_000,
        hedger_collateral_sats=None, hp_collateral_sats=None)
    # Every roadmap tenor validates; maturity is inception
    # plus tenor days exactly; required collateral recorded.
    for tenor in (7, 30, 90):
        terms = forwards.ForwardBook._validate_open_terms(
            **{**valid, "tenor_days": tenor})
        r.check("open_terms_valid_tenors",
                terms["maturity"]
                == valid["inception_at"] + tenor * 86_400
                and terms["hedger_required_sats"] == 240_000_000
                and terms["hp_required_sats"] == 120_000_000
                and terms["hedger_collateral_sats"] == 240_000_000
                and terms["hp_collateral_sats"] == 120_000_000,
                f"tenor={tenor} terms={terms}")
    bad = [
        {"forward_id": ""}, {"forward_id": "  "},
        {"forward_id": None}, {"hedger_id": ""},
        {"hp_id": 7}, {"hp_id": "hedger-1"},
        {"eur_notional_cents": 0}, {"eur_notional_cents": -1},
        {"eur_notional_cents": True},
        {"eur_notional_cents": 1.5},
        {"strike_micro": 499_999}, {"strike_micro": 2_000_001},
        {"strike_micro": True}, {"strike_micro": "1080000"},
        {"inception_btc_usd_cents": 0},
        {"inception_btc_usd_cents": -9_000_000},
        {"premium_sats": -1}, {"premium_sats": True},
        {"premium_sats": None}, {"premium_sats": 1.5},
        {"tenor_days": 0}, {"tenor_days": 14},
        {"tenor_days": 365}, {"tenor_days": True},
        {"tenor_days": "30"},
        {"inception_at": -1}, {"inception_at": True},
        {"hedger_collateral_sats": 239_999_999},
        {"hp_collateral_sats": 119_999_999},
        {"hedger_collateral_sats": True},
        {"hp_collateral_sats": "120000000"},
    ]
    for override in bad:
        try:
            forwards.ForwardBook._validate_open_terms(
                **{**valid, **override})
            r.check("open_terms_malformed_refused", False,
                    f"override={override} did not refuse")
        except forwards.ForwardError:
            r.refuse("open_terms_malformed")
            r.check("open_terms_malformed_refused", True)
    # Boundary strikes and zero premium are valid agreed
    # inputs; excess collateral at/above required validates.
    for override in ({"strike_micro": 500_000},
                     {"strike_micro": 2_000_000},
                     {"premium_sats": 0},
                     {"hedger_collateral_sats": 240_000_000},
                     {"hp_collateral_sats": 10**12}):
        terms = forwards.ForwardBook._validate_open_terms(
            **{**valid, **override})
        r.check("open_terms_boundary_valid",
                terms["forward_id"] == "fwd-1",
                f"override={override}")


def check_pure_math_malformed(r, reduced):
    """Measured finding, not asserted away: the pure functions
    assume validated inputs (like the insurance stability
    fee's rate band). Zero denominators raise ZeroDivision-
    Error, not ForwardError; negative inputs return nonsense
    numbers instead of refusing. Every live path validates
    first (open terms, booked rounds), so this is a caller
    contract, recorded here so it is a known one."""
    outcomes = []
    for label, call in (
            ("required p0=0",
             lambda: forwards.required_collateral_sats(
                 10_000_000, 1_080_000, 0)),
            ("required notional<0",
             lambda: forwards.required_collateral_sats(
                 -10_000_000, 1_080_000, 9_000_000)),
            ("settlement btc=0",
             lambda: forwards.settlement_amounts(
                 {"eur_notional_cents": 10_000_000,
                  "strike_micro": 1_080_000,
                  "inception_btc_usd_cents": 9_000_000,
                  "hedger_collateral_sats": 240_000_000,
                  "hp_collateral_sats": 120_000_000},
                 1_080_000, 0))):
        try:
            result = call()
            outcomes.append(f"{label} returned {result}")
            r.refuse("pure_math_malformed_returned")
        except ZeroDivisionError:
            outcomes.append(f"{label} raised ZeroDivisionError")
            r.refuse("pure_math_malformed_zero_division")
        except forwards.ForwardError:
            outcomes.append(f"{label} raised ForwardError")
            r.refuse("pure_math_malformed_forward_error")
    # The check is only that the behaviour was measured and
    # is one of the recorded kinds; the docstring above and
    # the printed refusals carry the finding.
    r.check("pure_math_malformed_measured",
            len(outcomes) == 3, "; ".join(outcomes))
    for outcome in outcomes:
        r.measure_max("pure_math_malformed_outcomes", 1, outcome)


def run_all(reduced=False):
    r = Results()
    check_constants(r)
    check_required_collateral(r, reduced)
    check_settlement(r, reduced)
    check_trigger(r, reduced)
    check_roll_composition(r, reduced)
    check_open_validation(r, reduced)
    check_pure_math_malformed(r, reduced)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD forwards property verification "
          "(oracle: WHITEPAPER.md section 4.4 and the "
          "forwards.py documented design, exact Fraction "
          "arithmetic; no forwards.py formula reimplemented "
          "as its own oracle)")
    for name in sorted(r.counts):
        line = f"  {name}: {r.counts[name]} checks"
        if name in r.worst:
            value, where = r.worst[name]
            line += f", worst measured {_fmt(value)} at {where}"
        if name in r.worst_max:
            value, where = r.worst_max[name]
            line += f", worst measured max {_fmt(value)} at {where}"
        if name in r.worst_min:
            value, where = r.worst_min[name]
            line += f", worst measured min {_fmt(value)} at {where}"
        print(line)
    measured_only = (set(r.worst) | set(r.worst_max) | set(r.worst_min)) \
        - set(r.counts)
    for name in sorted(measured_only):
        for label, table in (("worst measured", r.worst),
                             ("worst measured max", r.worst_max),
                             ("worst measured min", r.worst_min)):
            if name in table:
                value, where = table[name]
                print(f"  {name}: {label} {_fmt(value)} at {where}")
    for kind in sorted(r.refusals):
        print(f"  refusals[{kind}]: {r.refusals[kind]} "
              "(counted separately, not property passes)")
    print(f"  TOTAL: {total} checks, {len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures:
            print(f"FAIL {name}: {counterexample}", file=sys.stderr)
        return 1
    print("All properties hold on the grid. Honest limits: property "
          "verification over a grid is not a formal proof and not "
          "an independent audit (Phase 3); forwards launch in "
          "Phase 4 after spot is proven; the pure math assumes "
          "validated inputs and does not itself refuse malformed "
          "ones.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
