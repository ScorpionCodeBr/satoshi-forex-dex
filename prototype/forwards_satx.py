# SFD SOL-05 candidate: SATX-collateralised collar forward with no
# re-strike (formal-solutions audit, 2026-12-17), verified by the
# economics council in docs/council-2026-12-17-sol-economics.md.
#
# STATUS: proposal code only, a NEW module. ENABLED_BY_DEFAULT is
# False, nothing imports it, and the live BTC-collateralised forward
# in forwards.py (DECISIONS.md / WHITEPAPER.md section 4.4) is
# untouched. Adopting this is an integrator decision.
#
# What the audit proof gets right, exactly: with each party posting
# Mcol = delta*N*K in SAT-quote and payoff N*clamp(K-S_T, -delta*K,
# +delta*K), |payoff| <= Mcol for every S_T > 0, so payouts are
# never negative, there are no margin calls and no intermediate
# rolls, and conservation is exact. The tests reproduce this over
# exhaustive rational grids including the kinks and the tails.
#
# What it overclaims, stated here so the code cannot be quoted
# without it:
#   * Solvency is in SATX units, not currency value. The collateral
#     is the protocol's own BTC-backed token: a BTC gap, a haircut or
#     a depeg of SAT-quote impairs both postings at once, and the
#     stability fee bleeds the collateral over the tenor. "No
#     dependence on the BTC price" is true of the arithmetic and
#     false of the economics.
#   * A collar is not the promised forward. Beyond +-delta the
#     hedger is unhedged; the live design's re-strike at +-30% at
#     least continues a hedge at a new strike for whoever can top
#     up. This trades margin calls for a hard cap and must be sold
#     as a capped forward, never as a guarantee.
#   * 30% per party is 60% of notional locked in total, in a token
#     the hedger must first acquire (mint fee, stability fee, peg
#     risk); the audit's "200% to 30%" compares one side of one
#     design with one side of the other.
#   * A symmetric collar is not zero-premium in general (strike off
#     the forward, skew, unequal funding). Premium is an explicit
#     input here, never assumed away.
#   * CIP with fiat policy rates ignores SATX carry: holding
#     SAT-quote costs the stability fee (3-12% under the council
#     curve), which dominates most fiat rate differentials. The
#     reference forward below takes effective SATX rates as explicit
#     inputs and labels the fiat-only number as what it is. Interest
#     rates are also a new oracle surface the design does not have.
#   * S_T must be an authenticated TWAP/fixing window, not a single
#     print; this pure module cannot check provenance.

from fractions import Fraction

ENABLED_BY_DEFAULT = False


def _frac(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise ValueError(f"{name} must be int or Fraction, got {type(value).__name__}")
    return Fraction(value)


def _positive(value, name):
    value = _frac(value, name)
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def cip_forward(spot, rate_quote, rate_base, days):
    """Reference forward S0*(1+r_q*T/365)/(1+r_b*T/365), exact.

    Rates are whatever the caller defends: fiat policy rates give
    the audit's number; effective SATX rates (fiat rate minus the
    stability-fee carry of holding each token) give the price at
    which collateralised parties actually break even. Denominators
    must stay positive -- a stability fee above 100%/yr is a design
    failure, not a forward price."""
    spot = _positive(spot, "spot")
    rate_quote, rate_base = _frac(rate_quote, "rate_quote"), _frac(rate_base, "rate_base")
    days = _frac(days, "days")
    if days < 0:
        raise ValueError("days must be non-negative")
    num = 1 + rate_quote * days / 365
    den = 1 + rate_base * days / 365
    if num <= 0 or den <= 0:
        raise ValueError("CIP accrual factors must be positive")
    return spot * num / den


def collar_terms(notional, strike, delta=Fraction(30, 100), premium=0):
    """Validated terms: notional N > 0 (base), strike K > 0 (quote
    per base), band 0 < delta <= 1, premium in SAT-quote paid by the
    hedger at inception (explicit, may be zero only if the parties
    agree the collar is fair at this strike). Mcol = delta*N*K per
    party; total locked 2*Mcol, returned so nobody quotes 30% for a
    60% lock."""
    notional, strike = _positive(notional, "notional"), _positive(strike, "strike")
    delta, premium = _frac(delta, "delta"), _frac(premium, "premium")
    if not 0 < delta <= 1:
        raise ValueError("delta must be in (0, 1]")
    if premium < 0:
        raise ValueError("premium must be non-negative")
    m_col = delta * notional * strike
    return {"notional": notional, "strike": strike, "delta": delta,
            "premium": premium, "collateral_per_party": m_col,
            "total_locked": 2 * m_col,
            "notional_quote": notional * strike}


def collar_settlement(terms, spot_at_maturity):
    """Payoff N*clamp(K-S_T, -delta*K, +delta*K) to the hedger and
    exact payouts from the 2*Mcol pool. capped names which tail was
    truncated, so a hedger beyond the band is told, not surprised."""
    s_t = _positive(spot_at_maturity, "spot_at_maturity")
    n, k, delta = terms["notional"], terms["strike"], terms["delta"]
    raw = k - s_t
    clamped = min(max(raw, -delta * k), delta * k)
    payoff = n * clamped
    m_col = terms["collateral_per_party"]
    return {
        "payoff_hedger": payoff,
        "hedger_payout": m_col + payoff,
        "writer_payout": m_col - payoff,
        "capped": ("high" if raw > clamped else
                   "low" if raw < clamped else None),
        "unhedged_beyond_band": n * abs(raw - clamped),
    }


def round_half_even(value):
    """Exact ROUND_HALF_EVEN of a Fraction to int (SOL-05.3), with no
    float detour."""
    value = _frac(value, "value")
    floor = value.numerator // value.denominator
    rest = value - floor
    if rest < Fraction(1, 2):
        return floor
    if rest > Fraction(1, 2):
        return floor + 1
    return floor if floor % 2 == 0 else floor + 1


def collar_settlement_cents(terms, spot_at_maturity):
    """Integer-cent settlement: collateral per party must be a whole
    number of cents (posted amounts are), the payoff is rounded
    half-even once, and the writer takes the exact remainder, so
    hedger + writer == 2*Mcol to the cent and neither payout can go
    negative (rounding a payoff bounded by Mcol stays bounded)."""
    m_col = terms["collateral_per_party"]
    if m_col.denominator != 1:
        raise ValueError("collateral_per_party must be whole cents")
    exact = collar_settlement(terms, spot_at_maturity)
    payoff = round_half_even(exact["payoff_hedger"])
    m_col = int(m_col)
    payoff = min(max(payoff, -m_col), m_col)
    return {"payoff_hedger_cents": payoff,
            "hedger_payout_cents": m_col + payoff,
            "writer_payout_cents": 2 * m_col - (m_col + payoff),
            "capped": exact["capped"]}
