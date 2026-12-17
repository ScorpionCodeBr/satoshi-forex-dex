# SFD SOL-01/02/06/13 candidate economics (formal-solutions audit,
# 2026-12-17), verified and reconciled by the economics council in
# docs/council-2026-12-17-sol-economics.md.
#
# STATUS: proposal code only. ENABLED_BY_DEFAULT is False and nothing
# in insurance.py / engine.py / amm.py imports this module. Live
# economics are unchanged: the decided stability fee, the 1 bp roll
# fee with its 7-day ceiling, and the decided fee splits
# (DECISIONS.md sections 5, 8, 13) plus the audit-economics council's
# capped kinked curve candidate (funding_curve.py, hard cap 12% APY,
# charged on notional, 1.5x class, M8 divergence fee). Adopting
# anything here is an integrator decision recorded in DECISIONS.md,
# not a side effect of this file.
#
# Everything is exact rational arithmetic (fractions.Fraction) or
# integer sats: no float enters a price, a rate or a split, so the
# property tests can reproduce or refute each audit proof exactly.
# Where an audit proof is wrong or under-specified, the function
# docstring says so and the tests pin the counterexample:
#
#   SOL-01  return algebra and floor are exact ABOVE the floor only
#           (limited liability truncates below it); the audit's
#           kappa1 compensates volatility drag only if the fee is
#           charged on the HP lock -- charged on notional, as the
#           council decided, it under-compensates by a factor k.
#           Full drag compensation does not fit the 12% cap at any
#           normal BTC volatility, which is why the audit needed
#           rmax >= 35% and why the council rejected both.
#   SOL-02  worst-of-spot-and-TWAP arbitrage profit <= -fee is exact
#           given an executable spot and a peg-valued token, but it
#           taxes every honest operation by the full divergence;
#           the commit-and-settle "expected value exactly zero"
#           claim is FALSE (Jensen / covariance; exact two-point
#           counterexample in the tests, EV = -1/15 of face).
#   SOL-06  Mmin formula is exact, its printed US$ 104,000 uses the
#           stale US$ 47,500 BTC price the audit itself criticises;
#           the 52-charge window is exact for semi-open windows and
#           admits 53 charges in a closed 365-day interval.
#   SOL-13  hysteresis reduces boundary chatter, it does not
#           eliminate oscillation (coverage is a BTC position and
#           gaps jump the whole band); splits conserve exactly in
#           integer sats under every scheme.

from fractions import Fraction

ENABLED_BY_DEFAULT = False

# Council hard cap on the funding rate (audit-economics council,
# 2026-12-17): above it, quantity (mint pause) adjusts, not price.
FUNDING_CAP = Fraction(12, 100)
# The audit's SOL-01 requirement, kept only as a labelled reference:
# rejected by the council on ABM evidence (bear breakeven 102.8%).
AUDIT_RMAX_MIN = Fraction(35, 100)
FUND_SHARE_OF_FUNDING = Fraction(20, 100)  # decided: floor 20% fund
HP_SHARE_OF_FUNDING = 1 - FUND_SHARE_OF_FUNDING

SECONDS_PER_DAY = 86_400
ROLL_FEE_MIN_INTERVAL_SECONDS = 7 * SECONDS_PER_DAY
ROLL_FEE_WINDOW_SECONDS = 365 * SECONDS_PER_DAY
ROLL_FEE_MAX_PER_WINDOW = 52


def _frac(value, name):
    """Strict exact input: int or Fraction, never bool or float."""
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise ValueError(f"{name} must be int or Fraction, got {type(value).__name__}")
    return Fraction(value)


def _positive(value, name):
    value = _frac(value, name)
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


# ---------------------------------------------------------------- SOL-01

def hp_position(k, p0, p1, notional=100):
    """Generalised k >= 1 vault at liquidation price p1 (SOL-01.1).

    User locks C = M/P0, HP locks kC, total (1+k)C. Returns exact
    Fractions in currency X. The audit's return identity
    R_HP = (1 + 1/k)(P1/P0 - 1) and value (1+k)M(P1/P0) - M are the
    UNTRUNCATED leg: exact for P1 >= P0/(1+k), negative below it,
    where limited liability pays the HP 0 and the holder takes the
    shortfall. Both legs are returned so no caller can quote the
    identity outside its domain by accident."""
    k = _frac(k, "k")
    if k < 1:
        raise ValueError("k must be >= 1")
    p0, notional = _positive(p0, "p0"), _positive(notional, "notional")
    p1 = _frac(p1, "p1")
    if p1 < 0:
        raise ValueError("p1 must be non-negative")
    ratio = p1 / p0
    collateral_value = (1 + k) * notional * ratio
    hp_untruncated = collateral_value - notional
    hp_value = max(Fraction(0), hp_untruncated)
    user_value = min(notional, collateral_value)
    return {
        "leverage": 1 + 1 / k,
        "floor_price": p0 / (1 + k),
        "floor_ratio": 1 / (1 + k),
        "hp_lock": k * notional,
        "collateral_value": collateral_value,
        "hp_value_untruncated": hp_untruncated,
        "hp_return_untruncated": (1 + 1 / k) * (ratio - 1),
        "hp_value": hp_value,
        "hp_return": (hp_value - k * notional) / (k * notional),
        "user_value": user_value,
        "holder_shortfall": notional - user_value,
    }


def volatility_drag(k, sigma):
    """Log-growth drag 1/2 L(L-1) sigma^2 of a CONTINUOUSLY
    rebalanced L = 1 + 1/k position, i.e. ((k+1)/(2k^2)) sigma^2,
    as a rate on the HP's own capital. Exact as stated; SFD rolls
    weekly / at +-30%, so this is a continuous-limit benchmark, not
    the vault's measured decay, and it is a median/log quantity --
    mean P&L under a martingale is untouched by volatility."""
    k = _frac(k, "k")
    if k < 1:
        raise ValueError("k must be >= 1")
    sigma = _frac(sigma, "sigma")
    if sigma < 0:
        raise ValueError("sigma must be non-negative")
    return (k + 1) / (2 * k * k) * sigma * sigma


def kappa1_audit(k):
    """The audit's kappa1 >= (k+1)/(2k^2 * 0.80). Correct ONLY if the
    funding rate is charged on the HP lock kM. SOL-01 never states
    the base; the council decided notional (charging the lock would
    double the holder's fee in the 1.5x class)."""
    k = _frac(k, "k")
    if k < 1:
        raise ValueError("k must be >= 1")
    return (k + 1) / (2 * k * k * HP_SHARE_OF_FUNDING)


def kappa1_on_notional(k):
    """Corrected kappa1 when the rate is charged on notional M: the
    HP receives 80% of kappa1 sigma^2 M on capital kM, so full drag
    compensation needs kappa1 = (k+1)/(2k * 0.80) -- exactly k times
    the audit's figure. At k=1 the two coincide, which is presumably
    how the error survived."""
    k = _frac(k, "k")
    if k < 1:
        raise ValueError("k must be >= 1")
    return (k + 1) / (2 * k * HP_SHARE_OF_FUNDING)


def funding_rate(utilisation, sigma, k=1, r_base=Fraction(3, 100),
                 kappa1=None, kappa2=Fraction(2, 100),
                 u_star=Fraction(80, 100), cap=FUNDING_CAP):
    """SOL-01.2 curve r_base + kappa1 sigma^2 + kappa2 max(0,
    (u-u*)/(1-u)), with the council's hard cap applied and the
    shortfall reported instead of hidden.

    kappa1 defaults to the corrected full-compensation value and
    kappa2 to 2% (the audit specifies neither kappa2 nor r_base; the
    utilisation term diverges as u -> 1, so a cap is not optional).
    Utilisation >= 1 is a mint-pause condition, never an infinite
    fee. Inputs must be authenticated (bonded capacity, oracle
    realised volatility), never caller-asserted -- this pure function
    cannot check that and the integrator must."""
    u = _frac(utilisation, "utilisation")
    sigma = _frac(sigma, "sigma")
    r_base, kappa2, u_star, cap = (_frac(r_base, "r_base"),
                                   _frac(kappa2, "kappa2"),
                                   _frac(u_star, "u_star"),
                                   _positive(cap, "cap"))
    if u < 0 or sigma < 0 or r_base < 0 or kappa2 < 0:
        raise ValueError("utilisation/sigma/r_base/kappa2 must be >= 0")
    if not 0 <= u_star < 1:
        raise ValueError("u_star must be in [0, 1)")
    if kappa1 is None:
        kappa1 = kappa1_on_notional(k)
    kappa1 = _frac(kappa1, "kappa1")
    if kappa1 < 0:
        raise ValueError("kappa1 must be >= 0")
    vol_term = kappa1 * sigma * sigma
    paused = u >= 1
    if paused:
        uncapped = None  # the audit's term diverges; do not fake a number
        utilisation_term = None
        rate = cap
    else:
        utilisation_term = kappa2 * max(Fraction(0), (u - u_star) / (1 - u))
        uncapped = r_base + vol_term + utilisation_term
        rate = min(cap, uncapped)
    return {
        "rate": rate,
        "uncapped_rate": uncapped,
        "vol_term": vol_term,
        "utilisation_term": utilisation_term,
        "cap": cap,
        "cap_shortfall": (None if uncapped is None
                          else max(Fraction(0), uncapped - cap)),
        "mint_paused": paused,
        "hp_share": HP_SHARE_OF_FUNDING * rate,
        "fund_share": FUND_SHARE_OF_FUNDING * rate,
    }


def issuance_discount(k, delta, notional=100):
    """SOL-01.3 issuance auction discount: issuer pays (1+delta)C,
    HP enters with (k-delta)C, total collateral (1+k)C unchanged.

    Exact conservation, with the economics stated: delta is an
    upfront fee of delta*M paid by the issuer for the same M claim,
    and at an unchanged price the HP's claim is worth kM against
    (k-delta)M posted -- an instant delta*M profit. The price floor
    is unchanged (collateral is unchanged) but the HP's percentage
    loss to the floor is larger. No auction mechanism (bids, reserve,
    anti-hold-up cap on delta) is specified by SOL-01; delta here is
    an explicit bounded input, 0 <= delta < k."""
    k, delta = _frac(k, "k"), _frac(delta, "delta")
    notional = _positive(notional, "notional")
    if k < 1:
        raise ValueError("k must be >= 1")
    if not 0 <= delta < k:
        raise ValueError("delta must satisfy 0 <= delta < k")
    return {
        "issuer_lock": (1 + delta) * notional,
        "hp_lock": (k - delta) * notional,
        "total_lock": (1 + k) * notional,
        "issuer_upfront_cost": delta * notional,
        "hp_instant_profit_at_p0": delta * notional,
        "floor_ratio": 1 / (1 + k),
    }


# ---------------------------------------------------------------- SOL-02

def worst_of_prices(spot, twap):
    """SOL-02.1: mint at min(TWAP, spot), redeem at max(TWAP, spot).
    Protocol-safe by construction and user-hostile by the same
    construction: the honest user always pays the full divergence,
    and a single manipulated or stale spot print is selected
    precisely when it is the extreme. The council keeps the decided
    M8 threshold fee as the default; this stays a candidate."""
    spot, twap = _positive(spot, "spot"), _positive(twap, "twap")
    return {"mint_price": min(spot, twap), "redeem_price": max(spot, twap)}


def mint_profit(spot, twap, fee=Fraction(10, 10_000), notional=100,
                price=None):
    """Attacker profit minting M of SATX valued at face: pays
    M/price BTC worth M*spot/price, receives M(1-fee). At the
    worst-of price this is <= -M*fee exactly (audit proof reproduced).
    The hidden premises: spot is executable at size, SATX is worth
    exactly face (a secondary-market premium reopens profitable
    minting -- which is the peg arbitrage the system wants), and the
    fee is taken out of the minted amount."""
    spot, twap = _positive(spot, "spot"), _positive(twap, "twap")
    fee, notional = _frac(fee, "fee"), _positive(notional, "notional")
    if not 0 <= fee < 1:
        raise ValueError("fee must be in [0, 1)")
    price = worst_of_prices(spot, twap)["mint_price"] if price is None \
        else _positive(price, "price")
    return notional * (1 - fee) - notional * spot / price


def redeem_profit(spot, twap, fee=Fraction(10, 10_000), notional=100,
                  price=None):
    """Mirror of mint_profit: burns M at face, receives
    (M/price)(1-fee) BTC. At max(TWAP, spot), profit <= -M*fee."""
    spot, twap = _positive(spot, "spot"), _positive(twap, "twap")
    fee, notional = _frac(fee, "fee"), _positive(notional, "notional")
    if not 0 <= fee < 1:
        raise ValueError("fee must be in [0, 1)")
    price = worst_of_prices(spot, twap)["redeem_price"] if price is None \
        else _positive(price, "price")
    return notional * (1 - fee) * spot / price - notional


def honest_worst_of_cost(spot, twap):
    """What worst-of charges an honest user beyond fees, as a
    fraction of notional, per operation: mint overpays
    spot/min - 1, redeem is underpaid 1 - spot/max. One of the two
    is the full divergence whenever spot != TWAP -- the cost the
    decided M8 100 bp threshold exists to avoid."""
    spot, twap = _positive(spot, "spot"), _positive(twap, "twap")
    return {"mint": spot / min(spot, twap) - 1,
            "redeem": 1 - spot / max(spot, twap)}


def commit_and_settle_expected_value(scenarios, notional=100):
    """Exact EV of burning M now for M/TWAP_future BTC, valued at the
    end price, over discrete (probability, twap, end_price)
    scenarios. Exists to refute SOL-02's 'exactly zero under a local
    martingale': E[P_end / TWAP] is not 1 in general (Jensen plus
    covariance), and the tests pin a martingale where the redeemer
    expects 14/15 of face. A commit path must also be irrevocable
    (burn at commit) or it is a free option; SOL-02 does not say."""
    notional = _positive(notional, "notional")
    total_p, ev = Fraction(0), Fraction(0)
    for prob, twap, end in scenarios:
        prob = _positive(prob, "probability")
        ev += prob * notional * _positive(end, "end_price") / _positive(twap, "twap")
        total_p += prob
    if total_p != 1:
        raise ValueError("probabilities must sum to exactly 1")
    return ev


def real_peg_band(spot, twap, mint_fee=Fraction(10, 10_000),
                  redeem_fee=Fraction(10, 10_000), l1_cost=0,
                  gas_cost=0, notional=100, capital_rate=Fraction(0),
                  settlement_years=Fraction(0)):
    """SOL-02.3 disclosure band: fees + divergence + fixed costs over
    size + capital cost over settlement time. A cost identity for
    documentation, not a guarantee: it says where arbitrage stops
    paying, not where the secondary price will trade."""
    spot, twap = _positive(spot, "spot"), _positive(twap, "twap")
    notional = _positive(notional, "notional")
    parts = {
        "fees": _frac(mint_fee, "mint_fee") + _frac(redeem_fee, "redeem_fee"),
        "divergence": abs(twap - spot) / spot,
        "fixed_costs": (_frac(l1_cost, "l1_cost")
                        + _frac(gas_cost, "gas_cost")) / notional,
        "capital": _frac(capital_rate, "capital_rate")
        * _frac(settlement_years, "settlement_years"),
    }
    if any(v < 0 for v in parts.values()):
        raise ValueError("band components must be non-negative")
    return {**parts, "band": sum(parts.values(), Fraction(0))}


# ---------------------------------------------------------------- SOL-06

def minimum_l1_vault(fee_sat_per_vb, btc_price, epsilon=Fraction(25, 10_000),
                     vb_per_roll=524, rolls_per_year=Fraction(5214, 100)):
    """SOL-06.1 Mmin = rolls * vB * f * P * 1e-8 / epsilon.

    Exact, with its inputs exposed because every one is a choice:
    524 vB is the audit's composite roll (the measured signed CET is
    154 vB; DECISIONS.md section 5 estimated ~370 vB for the roll);
    52.14 counts scheduled rolls only, not +-30% early rolls, funding
    or top-up transactions; epsilon 0.25%/yr is a policy dial; and
    the result moves linearly with the BTC price and the fee rate, so
    it can only bind at inception (with grandfathering), never as a
    continuing covenant a fee spike can breach."""
    fee = _positive(fee_sat_per_vb, "fee_sat_per_vb")
    price = _positive(btc_price, "btc_price")
    epsilon = _positive(epsilon, "epsilon")
    vb = _positive(vb_per_roll, "vb_per_roll")
    rolls = _positive(rolls_per_year, "rolls_per_year")
    annual_cost = rolls * vb * fee * price / 100_000_000
    return {"annual_l1_cost": annual_cost, "m_min": annual_cost / epsilon}


def roll_fee_allowed(charged_at, now):
    """SOL-06.2: charge 1 bp iff >= 7 days since the last charge AND
    fewer than 52 charges with t - t_i < 365 days.

    Exact for semi-open windows (t-365d, t]: at most 52. A CLOSED
    365-day interval admits 53 (days 0, 7, ..., 357, 365), and each
    charge is 1 bp of the then-current successor collateral, so
    '52 bps/year' is a count ceiling, not an exact share of any fixed
    notional. Blocking the fee must never block the roll itself."""
    if isinstance(now, bool) or not isinstance(now, int):
        raise ValueError("now must be int seconds")
    history = []
    for t in charged_at:
        if isinstance(t, bool) or not isinstance(t, int):
            raise ValueError("charged_at must be int seconds")
        if t > now:
            raise ValueError("charge history cannot be in the future")
        history.append(t)
    if history and now - max(history) < ROLL_FEE_MIN_INTERVAL_SECONDS:
        return False
    recent = sum(1 for t in history if now - t < ROLL_FEE_WINDOW_SECONDS)
    return recent < ROLL_FEE_MAX_PER_WINDOW


# ---------------------------------------------------------------- SOL-13

# Mint/redeem fee schemes, shares of the 10 bp fee. Decided today:
# 50% fund, the other half 80/20 LP/fund (DECISIONS.md sections 8,
# 13) = 60/40 fund/LP. SOL-13 as written: 50/30/20 fund/oracles/HP
# reserve, LP zero. Council modified (record section 5): 50/25/25
# fund/LP/oracles, no undefined HP reserve -- the HP already takes
# 80% of funding.
MINT_REDEEM_SCHEMES = {
    "decided": {"fund": Fraction(60, 100), "lp": Fraction(40, 100)},
    "sol13": {"fund": Fraction(50, 100), "oracles": Fraction(30, 100),
              "hp_reserve": Fraction(20, 100)},
    "council": {"fund": Fraction(50, 100), "lp": Fraction(25, 100),
                "oracles": Fraction(25, 100)},
}
# Swap fee by hysteresis regime. SOL-13 high regime 95/5 LP/oracles
# starves the fund exactly while coverage sits in the 400-500 bp
# band on the way down; the council keeps a 5% fund maintenance
# slice (the fund is BTC-held and decays in a bear market).
SWAP_SCHEMES = {
    "sol13": {"low": {"lp": Fraction(80, 100), "fund": Fraction(20, 100)},
              "high": {"lp": Fraction(95, 100), "oracles": Fraction(5, 100)}},
    "council": {"low": {"lp": Fraction(80, 100), "fund": Fraction(20, 100)},
                "high": {"lp": Fraction(90, 100), "oracles": Fraction(5, 100),
                         "fund": Fraction(5, 100)}},
}
HYSTERESIS_HIGH_BPS = 500
HYSTERESIS_LOW_BPS = 400


def _split_sats(amount_sats, shares, remainder_to):
    if isinstance(amount_sats, bool) or not isinstance(amount_sats, int):
        raise ValueError("amount_sats must be int")
    if amount_sats < 0:
        raise ValueError("amount_sats must be non-negative")
    if sum(shares.values(), Fraction(0)) != 1:
        raise ValueError("shares must sum to exactly 1")
    out = {name: amount_sats * share.numerator // share.denominator
           for name, share in shares.items()}
    out[remainder_to] += amount_sats - sum(out.values())
    return out


def split_mint_redeem_fee(amount_sats, scheme="council"):
    """Integer-sats mint/redeem fee routing; floor dust to the fund,
    conservation exact under every scheme. Oracle share is a pool:
    per-operator distribution by valid signatures needs a fixed round
    schedule and a cap per round, or it pays for signature spam and
    quorum races (record section 5)."""
    if scheme not in MINT_REDEEM_SCHEMES:
        raise ValueError(f"unknown scheme {scheme!r}")
    return _split_sats(amount_sats, MINT_REDEEM_SCHEMES[scheme], "fund")


def next_swap_regime(regime, decided_coverage_bps):
    """SOL-13 hysteresis: low -> high at >= 500 bp sats coverage,
    high -> low below 400 bp, otherwise unchanged. Reduces chatter;
    does not 'eliminate oscillation' -- coverage is proportional to
    the BTC price, so a 20% round trip crosses the whole band, and
    supply shrinkage moves the denominator without a sat arriving.
    Input must be decided_coverage_bps (sats only, DECISIONS.md
    section 12), computed on-chain, never caller-asserted."""
    if regime not in ("low", "high"):
        raise ValueError("regime must be 'low' or 'high'")
    if isinstance(decided_coverage_bps, bool) \
            or not isinstance(decided_coverage_bps, int) \
            or decided_coverage_bps < 0:
        raise ValueError("decided_coverage_bps must be a non-negative int")
    if regime == "low" and decided_coverage_bps >= HYSTERESIS_HIGH_BPS:
        return "high"
    if regime == "high" and decided_coverage_bps < HYSTERESIS_LOW_BPS:
        return "low"
    return regime


def split_swap_fee(amount_sats, regime, scheme="council"):
    """Integer-sats swap fee routing for a hysteresis regime; floor
    dust to the LP, conservation exact."""
    if scheme not in SWAP_SCHEMES:
        raise ValueError(f"unknown scheme {scheme!r}")
    if regime not in ("low", "high"):
        raise ValueError("regime must be 'low' or 'high'")
    return _split_sats(amount_sats, SWAP_SCHEMES[scheme][regime], "lp")
