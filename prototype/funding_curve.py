# SFD Phase 2 candidate economics: kinked HP funding curve (audit
# 2026-12-17, P0-2 / M1) and divergence-based anti-TWAP-arbitrage
# mint/redeem fee (audit G1 / M8).
#
# STATUS: decided (DECISIONS.md 21-22) and WIRED (section 34):
# economics_wiring.py accrues funding at this curve on bonded
# registry utilisation, in the insurance journal's own
# funding_accrual shape. The vestigial ENABLED_BY_DEFAULT flag
# and the duplicated "live" band constants were removed
# 2026-12-17 (nothing read the flag, and a second copy of a
# parameter is how three places came to disagree; record in
# docs/router-tail-quote-v2-and-funding-parameters-2026-12-17.md).
# One quantity each, exactly: this curve is the fee in the wired
# motor (300 bp to 80% utilisation, 1,200 bp hard cap at 100%,
# mint pausing past it; no 1% floor, 3% is the base knot); the
# [100, 800] bp explicit governance rate in insurance.py is the
# legacy accrual path and its replay forgery bound, never
# widened, zero-elapsed after a funding accrual in the wired
# motor and still charged, named as such, by the standalone
# composed keeper, which has no bonded registry. spec/params.json
# indexes both; tests pin params, this module and insurance.py
# to each other. Evidence: scripts/abm_stress_sim.py (TASK-16)
# and docs/council-2026-12-17-audit-economics.md.
#
# Both functions are pure, integer-bps in / integer-bps out, and
# piecewise linear between declared knots, so a rollup implementation
# can reproduce them exactly with no floating point.

FUND_PERCENT = 20               # floor 20% of funding to the fund

# Audit M1 as proposed: 3% base up to 80% HP-liquidity utilisation,
# 30% at 95%, 50% at 100%. Knots are (utilisation_bps, rate_bps).
AUDIT_M1_KNOTS = ((0, 300), (8_000, 300), (9_500, 3_000), (10_000, 5_000))

# Council-modified candidate (see the council record): same kink, but
# capped at 12% APY; above the cap the adjustment variable is mint
# quantity (pause), not a holder fee nobody will pay.
COUNCIL_CAPPED_KNOTS = ((0, 300), (8_000, 300), (10_000, 1_200))


def _validate_knots(knots):
    if not knots:
        raise ValueError("knots must be non-empty")
    prev_u = -1
    prev_r = None
    for u, r in knots:
        if not isinstance(u, int) or not isinstance(r, int):
            raise ValueError("knots must be (int, int) bps pairs")
        if u <= prev_u:
            raise ValueError("knot utilisation must strictly increase")
        if r < 0:
            raise ValueError("knot rate must be non-negative")
        if prev_r is not None and r < prev_r:
            raise ValueError("knot rate must be non-decreasing")
        prev_u, prev_r = u, r
    if knots[0][0] != 0:
        raise ValueError("first knot must be at utilisation 0")


def kinked_funding_rate_bps(utilisation_bps, knots=None):
    """Stability/funding rate (bps APY, charged on notional) for a
    given HP-liquidity utilisation (bps of capacity demanded).

    Utilisation above 100% returns the last knot's rate: excess demand
    is a mint-pause condition, not an unbounded fee. Linear
    interpolation floors toward the lower knot, matching the floor
    discipline used elsewhere in the prototype.
    """
    if knots is None:
        knots = COUNCIL_CAPPED_KNOTS  # DECISIONS 21-22, 12% hard cap
    _validate_knots(knots)
    if not isinstance(utilisation_bps, int) \
            or isinstance(utilisation_bps, bool):
        raise ValueError("utilisation_bps must be int")
    if utilisation_bps <= 0:
        return knots[0][1]
    if utilisation_bps >= knots[-1][0]:
        return knots[-1][1]
    for (u0, r0), (u1, r1) in zip(knots, knots[1:], strict=False):
        if u0 <= utilisation_bps <= u1:
            return r0 + (r1 - r0) * (utilisation_bps - u0) // (u1 - u0)
    raise AssertionError("unreachable: knots cover [0, last]")


def funding_split_bps(rate_bps, fund_percent=FUND_PERCENT):
    """Split a funding rate into (hp_bps, fund_bps) with the decided
    floor-percent-to-fund discipline: fund gets
    floor(rate * fund_percent / 100), HP keeps the remainder, so
    hp + fund == rate exactly."""
    if not isinstance(rate_bps, int) or rate_bps < 0:
        raise ValueError("rate_bps must be a non-negative int")
    if not isinstance(fund_percent, int) or not 0 <= fund_percent <= 100:
        raise ValueError("fund_percent must be an int in [0, 100]")
    fund = rate_bps * fund_percent // 100
    return rate_bps - fund, fund


def dynamic_divergence_fee_bps(divergence_bps, threshold_bps=100,
                               slope_percent=100, cap_bps=2_000):
    """Anti-TWAP-arbitrage fee (bps) on mint/redeem, audit M8.

    divergence_bps is the signed oracle-vs-spot divergence in bps,
    e.g. (1 - spot/TWAP) * 10_000 on the mint side in a crash. The fee
    is zero inside the threshold band (normal oracle lag is not taxed)
    and claws back slope_percent of the excess divergence beyond it,
    capped at cap_bps. Symmetric in sign: a stale TWAP in a rally is
    the mirror arbitrage on the redeem side.
    """
    for name, value in (("divergence_bps", divergence_bps),
                        ("threshold_bps", threshold_bps),
                        ("slope_percent", slope_percent),
                        ("cap_bps", cap_bps)):
        if not isinstance(value, int):
            raise ValueError(f"{name} must be int")
    if threshold_bps < 0 or slope_percent < 0 or cap_bps < 0:
        raise ValueError("threshold/slope/cap must be non-negative")
    excess = abs(divergence_bps) - threshold_bps
    if excess <= 0:
        return 0
    return min(cap_bps, excess * slope_percent // 100)


def mint_paused_at_funding_cap(utilisation_bps):
    """DECISIONS 21/25: above 100% authenticated utilisation the
    adjustment variable is quantity, not price -- mint pauses and
    supply shrinks by settlement, the fee never rises past 12%.
    Utilisation must be derived from bonded capacity by the
    caller; this predicate authenticates nothing."""
    if not isinstance(utilisation_bps, int) \
            or isinstance(utilisation_bps, bool):
        raise ValueError("utilisation_bps must be int")
    return utilisation_bps > 10_000


def signed_divergence_bps(twap_cents, spot_cents):
    """(1 - spot/TWAP) in bp, truncated toward zero, integers only.

    Positive when spot crashed below the TWAP (the mint-side
    arbitrage), negative in the mirror rally. Truncation toward
    zero, not floor, so the sign never inflates the fee by a bp
    the prices do not contain."""
    for name, value in (("twap_cents", twap_cents),
                        ("spot_cents", spot_cents)):
        if not isinstance(value, int) or isinstance(value, bool) \
                or value <= 0:
            raise ValueError(f"{name} must be a positive int")
    numerator = (twap_cents - spot_cents) * 10_000
    return numerator // twap_cents if numerator >= 0 \
        else -((-numerator) // twap_cents)


# DECISIONS.md 21: mint pauses while |divergence| exceeds 10%.
DIVERGENCE_MINT_PAUSE_BPS = 1_000
