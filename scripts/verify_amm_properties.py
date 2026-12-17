#!/usr/bin/env python3
"""Exhaustive property verification of the SFD hybrid AMM swap math.

Phase 3 preparation (ROADMAP.md: formal verification), second part,
done locally ahead of that phase and mirroring
scripts/verify_payout_properties.py. This is property verification
over a broad deterministic grid -- it is NOT a formal proof and NOT
an independent audit; both Phase 3 audits and any mainnet step
remain future and owner-gated.

The oracle is the specification, not the implementation:

- WHITEPAPER.md section 4.2: AMM pools are centred on the oracle
  cross rate, a swap is atomic, and the fee is 0.05% (5 bps) of
  gross output. The fee rule asserted below is exactly that spec
  rule with the stated rounding: fee = floor(gross * 5 / 10000),
  net = gross - fee.
- WHITEPAPER.md section 4.5: hybrid routing -- concentrated
  liquidity (CL) primary with a hard stop at the range edge,
  stableswap fallback for the remainder, mint/redeem backstop on
  refusal (a refused swap mutates nothing).
- DECISIONS.md section 8: genesis A = 25, CL range 50 bps for a
  major pair, range scaled by volatility squared and clamped to
  [25, 200] bps, A = 10 above 11% vol; fee split 80/20/0
  (LP / insurance fund / protocol), cumulative-floor with the
  rounding remainder to the insurance fund.
- DECISIONS.md section 9: genesis reserves split CL 50% /
  stableswap 50% per currency, CL leg floored, exact remainder to
  stableswap.
- DECISIONS.md section 10: swaps pause during a circuit breaker
  (enforced in bound_amm.py, not this unbound layer; not checked
  here).

No expected value is produced by copying a formula from
prototype/amm.py: _cl_quote, _ss_get_d and _ss_get_y are never
reimplemented here. Every property is a spec-level invariant --
conservation, reserve bounds, the CL price staying inside its
range, no free money at the oracle rate from a balanced pool,
round-trip and splitting bounds, refusal atomicity, fee-split
conservation -- checked with exact rational arithmetic
(fractions.Fraction) where a rate conversion is involved, and the
worst measured value is printed for each property.

Accounting identity (observed from balances, asserted exactly):
a swap adds cl_in / ss_in to the input-side CL / stableswap
reserves, subtracts cl_out / ss_out (gross, fee included) from
the output-side reserves, and credits the fee to the fee balance
in the output currency -- the fee does NOT stay in the reserves.
So per currency: input-side reserves+fees rise by exactly
amount_in, output-side reserves+fees fall by exactly net_out, and
gross = fee + net is the amount that left the output reserves.

Precondition that matters: "no free money at the oracle rate" is
asserted only for pools balanced at the oracle rate (each
sub-pool's base side worth its quote side at the oracle rate,
within one cent -- the genesis shape of sections 4.2/9). A pool
whose reserves are imbalanced against the oracle rate quotes the
rebalancing direction better than the oracle rate; that is
arbitrage toward balance, not a math error, and it is measured
below (imbalanced_oracle_gain) rather than asserted away. The
same applies to round trips: asserted never to profit from a
balanced pool and from reachable states after a whale swap or a
re-centring, and measured on artificially imbalanced genesis
pools, where a centred CL leg beside a heavily imbalanced
stableswap leg can be arbitraged across the two legs (a state
swaps alone cannot reach from balanced genesis, because CL
routes first: stableswap imbalance built by swaps implies the CL
leg is already at its edge).

Usage: python3 scripts/verify_amm_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import copy
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prototype"))

import amm  # noqa: E402

BASE_TO_QUOTE = amm.BASE_TO_QUOTE
QUOTE_TO_BASE = amm.QUOTE_TO_BASE
DIRECTIONS = (BASE_TO_QUOTE, QUOTE_TO_BASE)
REVERSE = {BASE_TO_QUOTE: QUOTE_TO_BASE, QUOTE_TO_BASE: BASE_TO_QUOTE}


class Results:
    """Per-property check counts, worst measured values, failures.

    Refusals are counted separately (self.refusals) and never
    counted as passes of a swap property; only the atomicity of a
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


# Pool configurations: (name, rate_num, rate_den, cl (base, quote),
# ss (base, quote), amplification, range_bps, balanced_at_oracle).
# Balanced means each sub-pool's base side is worth its quote side
# at the oracle rate within one cent (checked, not trusted).
_BAL = ((23_148_148, 25_000_000), (23_148_148, 25_000_000))
CONFIGS_FULL = [
    # Genesis-like major pair at 1.08, decided defaults A=25, 50 bps.
    ("genesis_major", 108, 100, _BAL[0], _BAL[1], 25, 50, True),
    ("genesis_small", 108, 100, (925_926, 1_000_000),
     (925_926, 1_000_000), 25, 50, True),
    ("tiny", 108, 100, (926, 1_000), (926, 1_000), 25, 50, True),
    ("dust_pool", 108, 100, (93, 100), (93, 100), 25, 50, True),
    ("large", 108, 100, (231_481_481, 250_000_000),
     (231_481_481, 250_000_000), 25, 50, True),
    ("rate_one", 100, 100, (10_000_000, 10_000_000),
     (10_000_000, 10_000_000), 25, 50, True),
    # USD/BRL-style rate 5.40 (whitepaper section 4.2).
    ("rate_5_40", 540, 100, (10_000_000, 54_000_000),
     (10_000_000, 54_000_000), 25, 50, True),
    ("rate_0_85", 85, 100, (20_000_000, 17_000_000),
     (20_000_000, 17_000_000), 25, 50, True),
    # Volatile-pair genesis terms and other constructor parameters.
    ("volatile_A10_range200", 108, 100, _BAL[0], _BAL[1], 10, 200, True),
    ("tight_A100_range10", 108, 100, _BAL[0], _BAL[1], 100, 10, True),
    ("A5_range25", 108, 100, _BAL[0], _BAL[1], 5, 25, True),
    ("A50_range100", 108, 100, _BAL[0], _BAL[1], 50, 100, True),
    ("A1000_range50", 108, 100, _BAL[0], _BAL[1], 1000, 50, True),
    # USD/JPY-style rate 160.00.
    ("rate_160", 16_000, 100, (10_000_000, 1_600_000_000),
     (10_000_000, 1_600_000_000), 25, 50, True),
    # Imbalanced reserves: conservation etc. still asserted;
    # oracle-rate gain and round-trip profit measured, not asserted.
    ("cl_toward_low_edge", 108, 100, (30_000_000, 18_000_000),
     _BAL[1], 25, 50, False),
    ("cl_toward_high_edge", 108, 100, (15_000_000, 33_000_000),
     _BAL[1], 25, 50, False),
    ("cl_no_quote", 108, 100, (23_148_148, 0), _BAL[1], 25, 50, False),
    ("cl_no_base", 108, 100, (0, 25_000_000), _BAL[1], 25, 50, False),
]
CONFIGS_REDUCED = [c for c in CONFIGS_FULL if c[0] in (
    "genesis_major", "genesis_small", "tiny", "rate_5_40",
    "volatile_A10_range200", "cl_toward_low_edge")]

# Amounts: dust from 1 cent, round numbers, and fractions of the
# total input-side reserves up to 4x (beyond reserves: refusals).
AMOUNTS_ABS_FULL = list(range(1, 101)) + [
    99, 100, 101, 999, 1_000, 9_999, 10_000, 99_999, 100_000,
    999_999, 1_000_000, 9_999_999, 10_000_000]
AMOUNTS_ABS_REDUCED = [1, 2, 3, 5, 10, 100, 1_000, 10_000, 100_000,
                       1_000_000]
FRACTIONS_FULL = [Fraction(1, 10_000), Fraction(1, 1_000),
                  Fraction(1, 200), Fraction(1, 100),
                  Fraction(3, 100), Fraction(1, 20), Fraction(1, 10),
                  Fraction(3, 20), Fraction(1, 5), Fraction(1, 4),
                  Fraction(3, 10), Fraction(2, 5), Fraction(1, 2),
                  Fraction(3, 5), Fraction(7, 10), Fraction(3, 4),
                  Fraction(4, 5), Fraction(9, 10),
                  Fraction(19, 20), Fraction(99, 100), Fraction(1),
                  Fraction(11, 10), Fraction(5, 4), Fraction(3, 2),
                  Fraction(2), Fraction(4)]
FRACTIONS_REDUCED = [Fraction(1, 1_000), Fraction(1, 100),
                     Fraction(1, 10), Fraction(1, 2), Fraction(9, 10),
                     Fraction(11, 10), Fraction(2)]


def make_pool(cfg):
    _name, num, den, cl, ss, amplification, range_bps, _bal = cfg
    return amm.HybridAmm(
        "EUR", "USD", oracle_rate_num=num, oracle_rate_den=den,
        cl_base_cents=cl[0], cl_quote_cents=cl[1],
        cl_range_bps=range_bps, ss_base_cents=ss[0],
        ss_quote_cents=ss[1], ss_amplification=amplification)


def snapshot(pool):
    return (pool.cl_reserves, pool.ss_reserves, pool.fee_balances,
            pool.swap_fee_balances, pool.fee_split_balances,
            len(pool.journal))


def amounts_for(cfg, direction, reduced):
    _name, _num, _den, cl, ss, _a, _r, _bal = cfg
    idx = 0 if direction == BASE_TO_QUOTE else 1
    total_in = cl[idx] + ss[idx]
    amounts = set(AMOUNTS_ABS_REDUCED if reduced else AMOUNTS_ABS_FULL)
    for frac in (FRACTIONS_REDUCED if reduced else FRACTIONS_FULL):
        amounts.add(max(1, int(total_in * frac)))
    return sorted(amounts)


def value_in_quote_cents(amount_cents, is_base, rate):
    """Exact value in quote cents at the oracle rate."""
    return amount_cents * rate if is_base else Fraction(amount_cents)


def check_constants(r):
    # Spec constants (whitepaper 4.2, DECISIONS.md sections 8-9).
    r.check("constants", amm.SWAP_FEE_BPS == 5)
    r.check("constants", amm.GENESIS_SS_AMPLIFICATION == 25)
    r.check("constants", amm.GENESIS_CL_RANGE_BPS == 50)
    r.check("constants", amm.FEE_SPLIT_LP_PERCENT == 80
            and amm.FEE_SPLIT_INSURANCE_PERCENT == 20
            and amm.FEE_SPLIT_PROTOCOL_PERCENT == 0)
    r.check("constants", amm.GENESIS_CL_RESERVE_SHARE_PERCENT == 50)
    # Constructor defaults are the decided genesis terms.
    pool = amm.HybridAmm(
        "EUR", "USD", oracle_rate_num=108, oracle_rate_den=100,
        cl_base_cents=_BAL[0][0], cl_quote_cents=_BAL[0][1],
        ss_base_cents=_BAL[1][0], ss_quote_cents=_BAL[1][1])
    r.check("constants", pool.ss_amplification == 25
            and pool.cl_range_bps == 50)
    for ss in ((40_000_000, 10_000_000), (10_000_000, 40_000_000)):
        try:
            amm.HybridAmm("EUR", "USD", oracle_rate_num=108,
                          oracle_rate_den=100, cl_base_cents=_BAL[0][0],
                          cl_quote_cents=_BAL[0][1],
                          ss_base_cents=ss[0], ss_quote_cents=ss[1])
            r.check("g6_imbalanced_ss_genesis_refused", False, str(ss))
        except amm.AmmError:
            r.check("g6_imbalanced_ss_genesis_refused", True, str(ss))
    # Volatility scaling (section 8): range =
    # clamp(25, round(50 * (vol/8%)^2), 200) bps, A = 10 above
    # 11% vol. Hand-computed points.
    for vol_bps, expected in ((100, (25, 25)), (400, (25, 25)),
                              (800, (25, 50)), (1100, (25, 95)),
                              (1101, (10, 95)), (1600, (10, 200)),
                              (3200, (10, 200))):
        got = amm.genesis_params_for_volatility(vol_bps)
        r.check("genesis_params_for_volatility", got == expected,
                f"vol={vol_bps} got={got} expected={expected}")
    # Genesis reserve split (section 9): CL leg floored at the
    # share, stableswap takes the exact remainder, legs sum to
    # the totals per currency.
    for total_base, total_quote in ((101, 203), (1_000_000, 1_080_000),
                                    (46_296_296, 50_000_000),
                                    (999, 1)):
        for share in (1, 25, 50, 75, 99):
            try:
                cl_b, cl_q, ss_b, ss_q = amm.genesis_reserves(
                    total_base, total_quote, share)
            except amm.AmmError:
                r.refuse("genesis_reserves_dust")
                continue
            r.check("genesis_reserve_split",
                    cl_b + ss_b == total_base
                    and cl_q + ss_q == total_quote
                    and cl_b == total_base * share // 100
                    and cl_q == total_quote * share // 100
                    and min(cl_b, cl_q, ss_b, ss_q) > 0,
                    f"totals=({total_base},{total_quote}) share={share} "
                    f"got=({cl_b},{cl_q},{ss_b},{ss_q})")


def check_fee_split(r, pool, where):
    """80/20/0 cumulative-floor split (section 8) and the
    fee-claim conservation identity, from public accessors."""
    for currency, total in pool.swap_fee_balances.items():
        split = pool.fee_split_balances[currency]
        lp_exact = Fraction(total * 80, 100)
        r.check("fee_split_conservation",
                split["lp"] + split["insurance"] + split["protocol"]
                == total
                and split["lp"] <= lp_exact < split["lp"] + 1
                and split["protocol"] == 0
                and split["insurance"] == total - split["lp"],
                f"{where} {currency} total={total} split={split}")
        claims = pool.fee_claim_balances[currency]
        # No re-centring in these pools, so fee balance is exactly
        # the cumulative swap fees, decomposed as outstanding
        # slices plus the keeper bucket/claimable (module header
        # identity with recentre dust = 0).
        r.check("fee_claim_conservation",
                pool.fee_balances[currency] == total
                and claims["lp_outstanding"]
                + claims["insurance_outstanding"]
                + claims["protocol_outstanding"]
                + claims["recentre_keeper_bucket"]
                + claims["recentre_keeper_claimable"] == total
                and claims["lp_outstanding"] + claims["lp_paid"]
                + claims["recentre_keeper_allocation"]
                == split["lp"]
                and claims["recentre_keeper_allocation"]
                == claims["recentre_keeper_bucket"]
                + claims["recentre_keeper_claimable"]
                + claims["recentre_keeper_paid"]
                and claims["insurance_outstanding"]
                + claims["insurance_paid"] == split["insurance"],
                f"{where} {currency} total={total} claims={claims}")


def check_quote(r, cfg, direction, amount):
    """Quote-level properties on a fresh pool. Returns the quote
    or None (refusal counted, atomicity checked)."""
    name, num, den, cl, ss, _a, range_bps, balanced = cfg
    rate = Fraction(num, den)
    pool = make_pool(cfg)
    # The balanced flag is verified, not trusted.
    for leg in (cl, ss):
        is_bal = abs(leg[0] * rate - leg[1]) <= 1
        if balanced and not is_bal:
            r.check("config_balanced_flag", False,
                    f"{name} leg={leg} rate={rate} not balanced")
    before = snapshot(pool)
    try:
        q = pool.quote(direction, amount)
    except amm.AmmError:
        r.refuse("quote")
        r.check("refusal_atomicity", snapshot(pool) == before,
                f"{name} {direction} amount={amount} quote refusal "
                "mutated state")
        return None
    where = f"{name} {direction} amount={amount}"
    r.check("quote_purity", snapshot(pool) == before,
            f"{where} quote mutated state")
    in_is_base = direction == BASE_TO_QUOTE
    in_idx = 0 if in_is_base else 1
    out_idx = 1 - in_idx

    # Conservation of the split and of gross/fee/net.
    r.check("conservation_input_split",
            q.cl_in_cents + q.ss_in_cents == amount
            and q.cl_in_cents >= 0 and q.ss_in_cents >= 0,
            f"{where} cl_in={q.cl_in_cents} ss_in={q.ss_in_cents}")
    r.check("conservation_gross",
            q.cl_out_cents + q.ss_out_cents == q.gross_out_cents
            and q.cl_out_cents >= 0 and q.ss_out_cents >= 0,
            f"{where} cl_out={q.cl_out_cents} ss_out={q.ss_out_cents} "
            f"gross={q.gross_out_cents}")
    r.check("conservation_net_fee",
            q.net_out_cents + q.fee_cents == q.gross_out_cents
            and q.net_out_cents >= 0 and q.fee_cents >= 0,
            f"{where} net={q.net_out_cents} fee={q.fee_cents} "
            f"gross={q.gross_out_cents}")
    # Fee spec (whitepaper 4.2): 5 bps of gross, floored.
    exact_fee = Fraction(q.gross_out_cents * 5, 10_000)
    r.check("fee_spec_5bp_floor",
            q.fee_cents <= exact_fee < q.fee_cents + 1,
            f"{where} fee={q.fee_cents} exact={exact_fee}")
    r.measure("fee_spec_5bp_floor", exact_fee - q.fee_cents, where)
    # Dust rule: a leg that takes input pays at least one cent.
    r.check("dust_leg_rule",
            (q.cl_in_cents == 0 or q.cl_out_cents > 0)
            and (q.ss_in_cents == 0 or q.ss_out_cents > 0),
            f"{where} cl {q.cl_in_cents}->{q.cl_out_cents} "
            f"ss {q.ss_in_cents}->{q.ss_out_cents}")
    # Output never exceeds output-side reserves; the stableswap
    # leg never drains its output reserve to zero.
    r.check("output_within_reserves",
            q.cl_out_cents <= cl[out_idx]
            and q.ss_out_cents <= ss[out_idx]
            and q.gross_out_cents <= cl[out_idx] + ss[out_idx]
            and (q.ss_in_cents == 0 or q.ss_out_cents < ss[out_idx]),
            f"{where} cl_out={q.cl_out_cents} cl_reserve={cl[out_idx]} "
            f"ss_out={q.ss_out_cents} ss_reserve={ss[out_idx]}")
    # CL-first routing with hard stop (section 4.5): if the
    # stableswap leg is used at all, the CL output reserve is
    # drained to dust -- at most the value of the <1 input cent
    # lost to capacity flooring, priced at the range edge, plus
    # one output cent of output flooring.
    if q.ss_in_cents > 0:
        remain = cl[out_idx] - q.cl_out_cents
        edge_price = rate * (1 + Fraction(range_bps, 10_000)) \
            if in_is_base else (1 + Fraction(range_bps, 10_000)) / rate
        r.check("cl_hard_stop_before_stableswap",
                remain <= edge_price + 1,
                f"{where} CL output reserve remaining={remain} "
                f"bound={edge_price + 1}")
        r.measure("cl_hard_stop_before_stableswap", remain, where)
    # CL leg price stays inside the range: value out / value in
    # (at the oracle rate) within [1/(1+r), 1+r], up to the
    # flooring of one output cent.
    if q.cl_in_cents > 0:
        vin = value_in_quote_cents(q.cl_in_cents, in_is_base, rate)
        vout = value_in_quote_cents(q.cl_out_cents, not in_is_base, rate)
        slack = value_in_quote_cents(1, not in_is_base, rate)
        bound = 1 + Fraction(range_bps, 10_000)
        r.check("cl_leg_price_within_range",
                vout <= vin * bound + slack
                and vout >= vin / bound - slack,
                f"{where} cl value in={vin} out={vout} "
                f"range_bps={range_bps}")
        r.measure_max("cl_leg_value_ratio", vout / vin, where)
        r.measure_min("cl_leg_value_ratio", vout / vin, where)
    # No free money at the oracle rate, and slippage, from a
    # balanced pool; measured (not asserted) when imbalanced.
    vin = value_in_quote_cents(amount, in_is_base, rate)
    v_gross = value_in_quote_cents(q.gross_out_cents, not in_is_base, rate)
    v_net = value_in_quote_cents(q.net_out_cents, not in_is_base, rate)
    if balanced:
        r.check("no_free_money_balanced_gross", v_gross <= vin + 1,
                f"{where} gross value={v_gross} in value={vin}")
        r.check("no_free_money_balanced_net", v_net <= vin + 1,
                f"{where} net value={v_net} in value={vin}")
        r.measure_max("balanced_gross_gain_cents", v_gross - vin, where)
        slippage_bps = (vin - v_net) / vin * 10_000
        r.measure_max("balanced_net_slippage_bps", slippage_bps, where)
        total_in = cl[in_idx] + ss[in_idx]
        if q.net_out_cents >= 10_000 and amount * 100 <= total_in:
            r.measure_max("balanced_net_slippage_bps_up_to_1pct_pool",
                          slippage_bps, where)
    else:
        r.measure_max("imbalanced_oracle_gain_bps",
                      (v_gross - vin) / vin * 10_000, where)
        r.measure_max("imbalanced_oracle_gain_cents", v_gross - vin, where)
    # min_amount_out boundary: exactly net succeeds identically,
    # net+1 refuses and mutates nothing.
    q_min = pool.quote(direction, amount, min_amount_out_cents=q.net_out_cents)
    r.check("min_amount_out_boundary",
            q_min.net_out_cents == q.net_out_cents
            and q_min.gross_out_cents == q.gross_out_cents,
            f"{where} min=net quote differs")
    try:
        pool.quote(direction, amount,
                   min_amount_out_cents=q.net_out_cents + 1)
        r.check("min_amount_out_boundary", False,
                f"{where} min=net+1 did not refuse")
    except amm.AmmError:
        r.refuse("min_amount_out")
        r.check("min_amount_out_boundary", snapshot(pool) == before,
                f"{where} min=net+1 refusal mutated state")
    return q


def check_swap_applied(r, cfg, direction, amount, quoted):
    """Apply the swap on a fresh pool: exact reserve/fee
    accounting identities (see module docstring), quote == swap,
    refusal atomicity."""
    name = cfg[0]
    pool = make_pool(cfg)
    before = snapshot(pool)
    where = f"{name} {direction} amount={amount}"
    if quoted is None:
        try:
            pool.swap(direction, amount)
            r.check("refusal_atomicity", False,
                    f"{where} quote refused but swap succeeded")
        except amm.AmmError:
            r.refuse("swap")
            r.check("refusal_atomicity", snapshot(pool) == before,
                    f"{where} swap refusal mutated state")
        return
    # min_amount_out refusal is atomic on the swap path too.
    try:
        pool.swap(direction, amount,
                  min_amount_out_cents=quoted.net_out_cents + 1)
        r.check("refusal_atomicity", False,
                f"{where} swap min=net+1 did not refuse")
    except amm.AmmError:
        r.refuse("swap_min_amount_out")
        r.check("refusal_atomicity", snapshot(pool) == before,
                f"{where} swap min=net+1 refusal mutated state")
    applied = pool.swap(direction, amount)
    r.check("quote_equals_swap",
            (applied.cl_in_cents, applied.cl_out_cents,
             applied.ss_in_cents, applied.ss_out_cents,
             applied.gross_out_cents, applied.fee_cents,
             applied.net_out_cents)
            == (quoted.cl_in_cents, quoted.cl_out_cents,
                quoted.ss_in_cents, quoted.ss_out_cents,
                quoted.gross_out_cents, quoted.fee_cents,
                quoted.net_out_cents),
            f"{where} swap amounts differ from quote")
    in_cur, out_cur = applied.input_currency, applied.output_currency
    # Per-leg reserve moves: input reserves rise by the leg input,
    # output reserves fall by the leg gross output.
    r.check("swap_reserve_accounting",
            pool.cl_reserves[in_cur] - before[0][in_cur]
            == applied.cl_in_cents
            and pool.ss_reserves[in_cur] - before[1][in_cur]
            == applied.ss_in_cents
            and before[0][out_cur] - pool.cl_reserves[out_cur]
            == applied.cl_out_cents
            and before[1][out_cur] - pool.ss_reserves[out_cur]
            == applied.ss_out_cents,
            f"{where} reserve moves differ from leg amounts")
    # Fee credited to the fee balance in the output currency,
    # not left in reserves; input-side fee balance untouched.
    r.check("swap_fee_accounting",
            pool.fee_balances[out_cur] - before[2][out_cur]
            == applied.fee_cents
            and pool.fee_balances[in_cur] == before[2][in_cur]
            and pool.swap_fee_balances[out_cur]
            - before[3][out_cur] == applied.fee_cents,
            f"{where} fee balance move differs from fee")
    # Whole-pool identity: reserves+fees rise by amount_in on the
    # input side and fall by net_out on the output side.
    def total(snap, cur):
        return snap[0][cur] + snap[1][cur] + snap[2][cur]
    after = snapshot(pool)
    r.check("swap_pool_accounting",
            total(after, in_cur) - total(before, in_cur) == amount
            and total(before, out_cur) - total(after, out_cur)
            == applied.net_out_cents,
            f"{where} pool totals move by "
            f"{total(after, in_cur) - total(before, in_cur)} / "
            f"{total(before, out_cur) - total(after, out_cur)}")
    # Reserves never negative; stableswap reserves stay positive
    # (a drained side would have no invariant to quote from).
    r.check("reserves_nonnegative_after_swap",
            all(v >= 0 for v in pool.cl_reserves.values())
            and all(v > 0 for v in pool.ss_reserves.values())
            and all(v >= 0 for v in pool.fee_balances.values()),
            f"{where} cl={pool.cl_reserves} ss={pool.ss_reserves}")
    r.check("journal_grows_by_one",
            len(pool.journal) == before[5] + 1,
            f"{where} journal {before[5]} -> {len(pool.journal)}")
    check_fee_split(r, pool, where)


def check_monotonicity(r, cfg, direction, successes):
    """successes: [(amount, net_out)] ascending. Net output
    non-decreasing in amount (all pools).

    Average price does NOT always worsen with size in the hybrid
    design, and this script does not assert that it does: when a
    growing trade exhausts the CL leg at its range edge and the
    remainder routes to a stableswap leg still quoting near the
    peg, the marginal price jumps back up and the average can
    improve (measured below; a few bps at wide-range / high-A
    parameters, under 1 bp at the genesis defaults on this
    grid). The bound asserted for balanced pools is the spec
    bound on that effect: the average value ratio cannot exceed
    the oracle rate (no free money) and the CL leg cannot price
    below centre/(1+r), so the increase is at most about the
    range width, plus cent-flooring noise of ~2 output cents on
    the smaller trade (dominant only when the output itself is
    dust, e.g. a 160.00-rate pair)."""
    name, range_bps, balanced = cfg[0], cfg[6], cfg[7]
    prev = None
    for amount, net in successes:
        if prev is not None:
            r.check("monotonicity_net_out", net >= prev[1],
                    f"{name} {direction} amount {prev[0]}->{amount} "
                    f"net {prev[1]}->{net}")
            if balanced and prev[0] >= 10_000 and prev[1] > 0:
                avg_prev = Fraction(prev[1], prev[0])
                avg = Fraction(net, amount)
                increase_bps = (avg - avg_prev) / avg_prev * 10_000
                bound_bps = range_bps + Fraction(20_000, prev[1]) + 5
                r.check("average_price_increase_bounded_balanced",
                        increase_bps <= bound_bps,
                        f"{name} {direction} amount {prev[0]}->{amount} "
                        f"avg price increase {increase_bps} bps "
                        f"bound {bound_bps} bps")
                r.measure_max("average_price_increase_bps_balanced",
                              increase_bps,
                              f"{name} {direction} {prev[0]}->{amount}")
                if prev[1] >= 100_000:
                    # Flooring noise negligible: this isolates the
                    # CL-to-stableswap routing effect.
                    r.measure_max(
                        "average_price_increase_bps_balanced_large_out",
                        increase_bps,
                        f"{name} {direction} {prev[0]}->{amount}")
        prev = (amount, net)


def check_round_trip_and_splitting(r, cfg, amounts_by_direction):
    """Round trip A->B->A and one swap vs two halves, on fresh
    pools. Round-trip profit asserted impossible only from
    balanced pools; measured on imbalanced ones (docstring).
    Splitting may beat a single swap by at most 2 cents: the
    exact gross is the same either way (the same total input
    reaches each leg), so leg-output flooring can favour the
    split by under 2 cents of gross and fee flooring by under
    1 cent more, and the integer net gain is at most 2
    (measured; the bound is attained on this grid). A single
    swap refusing while the
    split succeeds would be a finding and is asserted absent."""
    name, balanced = cfg[0], cfg[7]
    for direction in DIRECTIONS:
        for amount in amounts_by_direction[direction]:
            where = f"{name} {direction} amount={amount}"
            # Round trip.
            pool = make_pool(cfg)
            try:
                first = pool.swap(direction, amount)
                back = pool.swap(REVERSE[direction], first.net_out_cents)
            except amm.AmmError:
                r.refuse("round_trip")
            else:
                gain = back.net_out_cents - amount
                if balanced:
                    r.check("round_trip_never_profits_balanced",
                            gain <= 0,
                            f"{where} round trip returned "
                            f"{back.net_out_cents} > {amount}")
                    r.measure_max("round_trip_gain_balanced", gain, where)
                else:
                    r.measure_max("round_trip_gain_imbalanced", gain,
                                  where)
            # Splitting.
            single_pool, split_pool = make_pool(cfg), make_pool(cfg)
            half = amount // 2
            try:
                single = single_pool.swap(direction, amount).net_out_cents
            except amm.AmmError:
                r.refuse("split_single")
                try:
                    split_pool.swap(direction, half)
                    split_pool.swap(direction, amount - half)
                except amm.AmmError:
                    r.refuse("split_halves")
                    r.check("split_never_succeeds_where_single_refuses",
                            True)
                else:
                    r.check("split_never_succeeds_where_single_refuses",
                            False,
                            f"{where} single refused, split succeeded")
                continue
            try:
                split = (split_pool.swap(direction, half).net_out_cents
                         + split_pool.swap(direction,
                                           amount - half).net_out_cents)
            except amm.AmmError:
                # Dust halves refusing where the single succeeds is
                # the dust rule working; counted, not a failure.
                r.refuse("split_halves")
                continue
            r.check("splitting_gain_at_most_two_cents",
                    split - single <= 2,
                    f"{where} split={split} single={single}")
            r.measure_max("splitting_gain_cents", split - single, where)


def check_reachable_round_trips(r):
    """Round trips from reachable non-genesis states of the
    balanced major pool: after a whale one-sided swap (CL at its
    edge, stableswap imbalanced by flow) and after a re-centring
    to a moved rate (stableswap off the new peg). Neither may
    profit -- the extraction, if any, was paid by the flow that
    created the state."""
    cfg = CONFIGS_FULL[0]
    scenarios = []
    for whale_direction, whale_amount in (
            (BASE_TO_QUOTE, 30_000_000), (QUOTE_TO_BASE, 30_000_000),
            (BASE_TO_QUOTE, 45_000_000)):
        pool = make_pool(cfg)
        pool.swap(whale_direction, whale_amount)
        scenarios.append((f"after whale {whale_direction} "
                          f"{whale_amount}", pool.to_dict()))
    for new_rate in ((120, 100), (95, 100)):
        pool = make_pool(cfg)
        pool.recentre(*new_rate)
        scenarios.append((f"after recentre to {new_rate}", pool.to_dict()))
    for label, state in scenarios:
        for direction in DIRECTIONS:
            for amount in (1_000, 100_000, 1_000_000, 10_000_000,
                           30_000_000):
                pool = amm.HybridAmm.from_dict(copy.deepcopy(state))
                try:
                    first = pool.swap(direction, amount)
                    back = pool.swap(REVERSE[direction],
                                     first.net_out_cents)
                except amm.AmmError:
                    r.refuse("reachable_round_trip")
                    continue
                r.check("round_trip_never_profits_reachable",
                        back.net_out_cents <= amount,
                        f"{label} {direction} amount={amount} "
                        f"returned {back.net_out_cents}")
                r.measure_max("round_trip_gain_reachable",
                              back.net_out_cents - amount,
                              f"{label} {direction} amount={amount}")


def check_sequences(r, cfg, reduced):
    """Deterministic swap sequences on balanced pools: cumulative
    fee accounting, fee-split conservation after every swap, and
    pool oracle value (reserves+fees at the oracle rate) never
    falling below its genesis value by more than one cent of
    flooring -- cumulative extraction by all swappers together
    is bounded by the slippage and fees they paid in."""
    name, num, den = cfg[0], cfg[1], cfg[2]
    rate = Fraction(num, den)

    def pool_value(pool):
        base = (pool.cl_reserves["EUR"] + pool.ss_reserves["EUR"]
                + pool.fee_balances["EUR"])
        quote = (pool.cl_reserves["USD"] + pool.ss_reserves["USD"]
                 + pool.fee_balances["USD"])
        return base * rate + quote

    sequences = 5 if reduced else 30
    steps = 15 if reduced else 30
    state = 0x5FD  # deterministic LCG, no reliance on random
    for seq in range(sequences):
        pool = make_pool(cfg)
        genesis_value = pool_value(pool)
        fees_paid = {"EUR": 0, "USD": 0}
        for step in range(steps):
            state = (state * 6364136223846793005
                     + 1442695040888963407) % (1 << 64)
            direction = DIRECTIONS[(state >> 33) % 2]
            amount = (1, 10, 100, 1_000, 10_000, 100_000, 1_000_000,
                      5_000_000, 20_000_000)[(state >> 40) % 9]
            where = f"{name} seq={seq} step={step}"
            try:
                applied = pool.swap(direction, amount)
            except amm.AmmError:
                r.refuse("sequence")
                continue
            fees_paid[applied.output_currency] += applied.fee_cents
            r.check("sequence_cumulative_fees",
                    pool.swap_fee_balances == fees_paid,
                    f"{where} swap_fee_balances="
                    f"{pool.swap_fee_balances} tracked={fees_paid}")
            r.check("reserves_nonnegative_after_swap",
                    all(v >= 0 for v in pool.cl_reserves.values())
                    and all(v > 0 for v in pool.ss_reserves.values()),
                    f"{where} cl={pool.cl_reserves} "
                    f"ss={pool.ss_reserves}")
            delta = pool_value(pool) - genesis_value
            r.check("pool_value_never_below_genesis_balanced",
                    delta >= -1,
                    f"{where} pool value delta={delta} cents")
            r.measure_min("pool_value_delta_cents_balanced", delta, where)
            check_fee_split(r, pool, where)


def check_invalid_inputs(r):
    pool = make_pool(CONFIGS_FULL[0])
    before = snapshot(pool)
    for direction, amount in ((BASE_TO_QUOTE, 0), (BASE_TO_QUOTE, -5),
                              (BASE_TO_QUOTE, True),
                              ("sideways", 100), (None, 100)):
        for call in (pool.quote, pool.swap):
            try:
                call(direction, amount)
                r.check("invalid_input_refused", False,
                        f"{call.__name__}({direction!r}, {amount!r}) "
                        "did not refuse")
            except amm.AmmError:
                r.refuse("invalid_input")
                r.check("invalid_input_refused",
                        snapshot(pool) == before,
                        f"{call.__name__}({direction!r}, {amount!r}) "
                        "refusal mutated state")


def run_all(reduced=False):
    r = Results()
    configs = CONFIGS_REDUCED if reduced else CONFIGS_FULL
    check_constants(r)
    check_invalid_inputs(r)
    for cfg in configs:
        for direction in DIRECTIONS:
            successes = []
            for amount in amounts_for(cfg, direction, reduced):
                quoted = check_quote(r, cfg, direction, amount)
                check_swap_applied(r, cfg, direction, amount, quoted)
                if quoted is not None:
                    successes.append((amount, quoted.net_out_cents))
            check_monotonicity(r, cfg, direction, successes)
        # Round trip / splitting on a subset of amounts.
        subset = {direction: [a for a in amounts_for(cfg, direction,
                                                     reduced)
                              if a >= 2 and (a < 100 or a % 10 == 0)]
                  for direction in DIRECTIONS}
        check_round_trip_and_splitting(r, cfg, subset)
        if cfg[7]:  # balanced at the oracle rate
            check_sequences(r, cfg, reduced)
    check_reachable_round_trips(r)
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    r = run_all()
    total = sum(r.counts.values())
    print("SFD hybrid AMM property verification "
          "(oracle: WHITEPAPER.md sections 4.2/4.5 and DECISIONS.md "
          "sections 8-10, exact Fraction arithmetic; no amm.py "
          "formula reimplemented)")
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
    print("All properties hold on the grid. Honest limit: property "
          "verification over a grid is not a formal proof and not "
          "an independent audit (Phase 3).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
