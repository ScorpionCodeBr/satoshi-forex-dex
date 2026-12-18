#!/usr/bin/env python3
"""
Satoshi Forex DEX (SFD) — multi-currency DLC vault + Forex DEX simulation v0.1
Verifies the numbers in WHITEPAPER.md. No real funds, no network calls.

Model (generalizes Satoshi Dollar):
  Mint M SATX at P0 = BTC/X. User locks C=M/P0 BTC, HP locks C BTC, total T=2C.
  At P1: user gets M/P1 BTC, HP gets T - M/P1 BTC.
  HP return = 2*(P1/P0 - 1). Roll at +-30%, range [0.5x, 2.0x] P0.

Illustrative FX rates (NOT live quotes):
  BTC/USD 90,000 | EUR/USD 1.08 | USD/BRL 5.40
  => BTC/EUR 83,333.33 | BTC/BRL 486,000 | EUR/BRL 5.832

Swap conventions:
  AMM path: net = gross * (1 - 0.0005)
  Mint/redeem path: redeem fee 0.10% taken on the BTC leg, mint fee 0.10%
  taken on the SATY leg => net = gross * 0.999 * 0.999
"""
# Illustrative rates
BTC_USD = 90_000.0
EUR_USD = 1.08
USD_BRL = 5.40
BTC_EUR = BTC_USD / EUR_USD          # 83,333.33
BTC_BRL = BTC_USD * USD_BRL          # 486,000
EUR_BRL = BTC_BRL / BTC_EUR          # 5.832

MINT_EUR = 10_000.0
AMM_FEE = 0.0005
MINT_FEE = 0.001
REDEEM_FEE = 0.001


def settle(mint, p0, p1):
    c = mint / p0
    total = 2 * c
    user_btc = mint / p1
    hp_btc = total - user_btc
    return {
        "user_btc": user_btc, "user_ccy": user_btc * p1,
        "hp_btc": hp_btc, "hp_ccy": hp_btc * p1,
        "hp_return": hp_btc * p1 / mint - 1,
        "total_btc": total,
    }


def show(label, mint, p0, p1, ccy="EUR"):
    r = settle(mint, p0, p1)
    print(f"{label}: P {p0:,.2f} -> {p1:,.2f} ({(p1/p0-1)*100:+.0f}%) | "
          f"user {r['user_btc']:.6f} BTC ({r['user_ccy']:,.0f} {ccy}) | "
          f"HP {r['hp_btc']:.6f} BTC ({r['hp_ccy']:,.0f} {ccy}, {r['hp_return']*100:+.1f}%)")
    return r


def amm_swap(amount, rate):
    gross = amount * rate
    return gross, gross * (1 - AMM_FEE)


def vault_swap(amount, rate):
    gross = amount * rate
    return gross, gross * (1 - REDEEM_FEE) * (1 - MINT_FEE)


def _independent_checks():
    """P7: fixed vectors in exact Fraction arithmetic, computed
    by hand, not via settle()/amm_swap() above."""
    from fractions import Fraction as F
    # Mint 10000 at 80000, settle 100000: C=1/8, T=1/4,
    # user=1/10 BTC, HP=3/20, HP return +50%.
    r = settle(10000.0, 80000.0, 100000.0)
    assert abs(r["user_btc"] - float(F(1,10))) < 1e-12
    assert abs(r["hp_btc"] - float(F(3,20))) < 1e-12
    assert abs(r["hp_return"] - float(F(1,2))) < 1e-12
    # Floor: P1=P0/2 user gets all 1/4, HP 0.
    r = settle(10000.0, 80000.0, 40000.0)
    assert abs(r["hp_btc"]) < 1e-12 and abs(r["user_btc"]-.25) < 1e-12
    # AMM 10000*108/100=10800 gross, fee 5bps=27/5, net 10794.6
    g, n = amm_swap(10000.0, 1.08)
    assert abs(g-10800) < 1e-9 and abs(n-float(F(53973,5))) < 1e-9


# ----------------------------------------------------------------
# AMM primitives (WHITEPAPER.md section 6.1) and the composed
# hybrid pool (DECISIONS.md section 8), lifted to module level
# 2026-12-17 (audit P7) so tests/test_simulate_independent.py can
# check them against hand-derived values. Previously these were
# nested inside __main__, importable by nothing and validated
# only by the script's own assertions. Bodies unchanged; the
# script's printed output is byte-identical before and after.
# ORACLE is the shoot-out's illustrative EUR/USD centre, the same
# 1.08 the __main__ sections re-state before use.
ORACLE = 1.08


def ss_get_d(xp, A):
    n = len(xp)
    Ann = A * n ** n
    S = sum(xp)
    D = S
    for _ in range(255):
        D_P = D
        for v in xp:
            D_P = D_P * D / (v * n)
        D_prev = D
        D = (Ann * S + D_P * n) * D / ((Ann - 1) * D + (n + 1) * D_P)
        if abs(D - D_prev) <= 1e-9:
            return D
    raise RuntimeError("ss_get_d did not converge")


def ss_get_y(xp, D, A, i, j):
    n = len(xp)
    Ann = A * n ** n
    c = D
    S_ = 0.0
    for k in range(n):
        if k == j:
            continue
        S_ += xp[k]
        c = c * D / (xp[k] * n)
    c = c * D / (n * Ann)
    b = S_ + D / Ann
    y = D
    for _ in range(255):
        y_prev = y
        y = (y * y + c) / (2 * y + b - D)
        if abs(y - y_prev) <= 1e-9:
            return y
    raise RuntimeError("ss_get_y did not converge")


def ss_swap(x, y, dx, A):
    # Sell dx EUR for USD. Returns (dy_usd, x2, y2).
    xp = [x * ORACLE, y]
    D = ss_get_d(xp, A)
    xp2 = [(x + dx) * ORACLE, y]
    y2 = ss_get_y(xp2, D, A, 0, 1)
    return y - y2, x + dx, y2


def cl_liquidity(x, p, pa, pb):
    import math
    return x / (1 / math.sqrt(p) - 1 / math.sqrt(pb))


def cl_swap(x, y, dx, L, pa, pb):
    # Sell dx EUR for USD. Returns (dy, x2, y2) or None if the
    # range is exhausted (no USD left in range).
    import math
    x_max = L * (1 / math.sqrt(pa) - 1 / math.sqrt(pb))
    if x + dx > x_max:
        return None
    sqrt_p2 = 1 / ((x + dx) / L + 1 / math.sqrt(pb))
    y2 = L * (sqrt_p2 - math.sqrt(pa))
    return y - y2, x + dx, y2


def cl_max_fill(x, L, pa, pb):
    import math
    return L * (1 / math.sqrt(pa) - 1 / math.sqrt(pb)) - x


def cpmm_swap(x, y, dx):
    k = x * y
    y2 = k / (x + dx)
    return y - y2, x + dx, y2


def slip(dy, dx):
    return (ORACLE - dy / dx) / ORACLE * 10_000  # basis points


def hybrid_net(dx, A, range_bps, tvl=1_000_000.0, cl_share=0.5):
    # Net USD out for selling dx EUR, composed pool, centre
    # at ORACLE. Each sub-pool balanced at the centre.
    x_cl = tvl * cl_share / 2 / ORACLE
    y_cl = tvl * cl_share / 2
    x_ss = tvl * (1 - cl_share) / 2 / ORACLE
    y_ss = tvl * (1 - cl_share) / 2
    r = range_bps / 10_000
    pa, pb = ORACLE / (1 + r), ORACLE * (1 + r)
    L = cl_liquidity(x_cl, ORACLE, pa, pb)
    capacity = max(cl_max_fill(x_cl, L, pa, pb), 0.0)
    fill = min(dx, capacity)
    gross = 0.0
    if fill > 0:
        gross += cl_swap(x_cl, y_cl, fill, L, pa, pb)[0]
    if dx > fill:
        gross += ss_swap(x_ss, y_ss, dx - fill, A)[0]
    return gross * (1 - AMM_FEE)


# ----------------------------------------------------------------
# Stale-centre attacker profit and the re-centring cadence run,
# lifted to module level 2026-12-17 (audit P7, slice 3) so
# tests/test_simulate_independent.py can check them against
# closed forms and hand-counted regimes. Previously both were
# nested inside __main__ (expected_profit twice: the reserve-
# split sweep carried a private copy, rs_expected, now the same
# function). Bodies unchanged, script output byte-identical;
# the only changes are that expected_profit takes the
# {size: net USD out} mapping it used to close over, and
# recentre_run imports math/random itself instead of reading
# the __main__ globals.
#
# The quadrature grid is ABSOLUTE normal quantiles: every
# stale-centre event is counted in the attacker's favor at
# that magnitude. Only the sell leg is priced, so reading the
# opposite direction (centre below the true rate, attacker
# buys) as the same magnitude is a symmetry assumption of the
# upper bound, not a signed sell-only expectation -- a
# sell-only reading would be roughly half these numbers and
# would understate a pool that can be arbitraged both ways.
from statistics import NormalDist as _NormalDist
_STALE_CENTRE_Z = [abs(_NormalDist().inv_cdf((i + 0.5) / 200))
                   for i in range(200)]


def expected_profit(nets, sigma_bps):
    total = 0.0
    for z in _STALE_CENTRE_Z:
        true = ORACLE * (1 - z * sigma_bps / 10_000)
        total += max([0.0] + [net - dx * true
                               for dx, net in nets.items()])
    return total / len(_STALE_CENTRE_Z)


def recentre_run(vol, trigger_bps, max_age_hours,
                 hard_bps=None, min_interval_minutes=0):
    import math
    import random
    rng = random.Random(20261216)
    steps = 30 * 24 * 12          # 30 days of 5 minutes
    step_sd = vol * math.sqrt(5 / (365 * 24 * 60))
    log_price = 0.0
    log_centre = 0.0
    age_steps = 0
    since_steps = steps           # interval starts open
    recentres = 0
    deviation_sum = 0.0
    over_25 = 0
    for _ in range(steps):
        log_price += rng.gauss(0.0, step_sd)
        age_steps += 1
        since_steps += 1
        deviation = abs(math.exp(log_price - log_centre)
                        - 1.0) * 10000.0
        due = False
        if hard_bps is not None and deviation >= hard_bps:
            due = True
        elif (deviation >= trigger_bps
              or age_steps * 5 >= max_age_hours * 60) \
                and since_steps * 5 >= min_interval_minutes:
            due = True
        if due:
            log_centre = log_price
            age_steps = 0
            since_steps = 0
            recentres += 1
            deviation = 0.0
        deviation_sum += deviation
        if deviation > 25.0:
            over_25 += 1
    return (recentres / 30.0, deviation_sum / steps,
            over_25 / steps * 100.0)


if __name__ == "__main__":
    import argparse
    _parser = argparse.ArgumentParser(
        description="SFD whitepaper arithmetic, offline. "
                    "Laboratory emulation: no token, no live AMM or "
                    "liquidity, no funds, nothing guaranteed. "
                    "v1.0 ruler is USD/EUR/BRL; other currencies are "
                    "later-currency design sections.")
    _parser.add_argument(
        "--short", action="store_true",
        help="run every section and assertion, print only the banner, "
             "the vault example, the section count and the verdict")
    _args = _parser.parse_args()  # --help prints help; unknown exits 2
    if _args.short:
        # The body below is one long __main__ by history; rather than
        # reindent thousands of lines, capture its output and print a
        # summary extracted from it. Every assertion still runs, and
        # if the OK verdict never arrives the full output is printed
        # instead, so a failure is never summarised away.
        import atexit as _atexit
        import io as _io
        import sys as _sys
        _real_stdout, _buffer = _sys.stdout, _io.StringIO()
        _sys.stdout = _buffer

        def _print_short():
            _sys.stdout = _real_stdout
            _lines = _buffer.getvalue().splitlines()
            _verdict = [ln for ln in _lines if ln.strip()][-1:] or [""]
            if not _verdict[0].startswith("OK:"):
                print(_buffer.getvalue(), end="")
                return
            _sections = [ln for ln in _lines if ln.startswith("== ")]
            _settles = [ln for ln in _lines
                        if ln.startswith("settle:")][:4]
            print("\n".join(_lines[:2]))
            print()
            print("Vault example (10,000 EUR, illustrative rates):")
            print("\n".join("  " + ln for ln in _settles))
            print()
            print(f"{len(_sections)} sections and every assertion ran; "
                  f"{len(_lines)} lines suppressed. Run without "
                  "--short for the full tables (later currencies, AMM "
                  "shoot-out, council arithmetic).")
            print(_verdict[0])

        _atexit.register(_print_short)
    _independent_checks()
    print("SFD LABORATORY EMULATION -- arithmetic on illustrative rates.")
    print("No token, no live AMM, no live liquidity, no funds, nothing "
          "guaranteed. v1.0 ruler: USD/EUR/BRL; every other currency "
          "below is a later-currency design section, not v1.0 scope.")
    print()
    print("== SFD rates (illustrative, not live quotes) ==")
    print(f"BTC/USD {BTC_USD:,.0f} | EUR/USD {EUR_USD} | USD/BRL {USD_BRL}")
    print(f"BTC/EUR {BTC_EUR:,.2f} | BTC/BRL {BTC_BRL:,.0f} | EUR/BRL {EUR_BRL:.3f}\n")

    print("== SATEUR vault: mint 10,000 EUR at BTC/EUR 83,333.33 ==")
    print(f"Each side locks {MINT_EUR/BTC_EUR:.6f} BTC, "
          f"total {2*MINT_EUR/BTC_EUR:.6f} BTC (20,000 EUR)\n")
    print("-- Single settlement (vault arithmetic, WHITEPAPER.md "
          "sections 3.1/3.3; EUR illustration, the paper table is USD) --")
    for p1 in [75_000.00, 91_666.67, 41_666.67, 166_666.67]:
        show("settle", MINT_EUR, BTC_EUR, p1)
    # Asserts: user always whole, HP is 2x the move
    for p1, hp_ret in [(75_000.00, -0.20), (91_666.67, 0.20),
                       (41_666.67, -1.00), (166_666.67, 2.00)]:
        r = settle(MINT_EUR, BTC_EUR, p1)
        assert abs(r["user_ccy"] - MINT_EUR) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n== Forex DEX swaps (WHITEPAPER.md section 6.1) ==")
    for label, amount, rate, unit in [
        ("10,000 SATEUR -> SATUSD", 10_000, EUR_USD, "USD"),
        ("10,000 SATUSD -> SATBRL", 10_000, USD_BRL, "BRL"),
        ("10,000 SATEUR -> SATBRL (direct)", 10_000, EUR_BRL, "BRL"),
    ]:
        gross, net = amm_swap(amount, rate)
        print(f"AMM  {label}: gross {gross:,.2f} {unit} | "
              f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} {unit}")
    gross, net = vault_swap(10_000, EUR_USD)
    print(f"Vault 10,000 SATEUR -> SATUSD: gross {gross:,.2f} USD | "
          f"fees {gross-net:,.2f} | net {net:,.2f} USD")
    print(f"  AMM beats vault path by "
          f"{amm_swap(10_000, EUR_USD)[1] - net:,.2f} USD on this swap")
    assert abs(amm_swap(10_000, EUR_USD)[1] - 10_794.60) < 0.01
    assert abs(amm_swap(10_000, USD_BRL)[1] - 53_973.00) < 0.01
    assert abs(amm_swap(10_000, EUR_BRL)[1] - 58_290.84) < 0.01
    assert abs(vault_swap(10_000, EUR_USD)[1] - 10_778.41) < 0.01

    print("\n== Cost comparison: US$ 10,000 USD -> BRL (WHITEPAPER.md sections 2.1/6.1) ==")
    bank_net = 10_000 * (1 - 0.02 - 0.035) * USD_BRL
    amm_net = amm_swap(10_000, USD_BRL)[1]
    vault_net = vault_swap(10_000, USD_BRL)[1]
    print(f"  Bank (2% spread + 3.5% IOF): cost US$ 550.00 | net R$ {bank_net:,.2f}")
    print(f"  SFD AMM (0.05%):            cost US$ 5.00   | net R$ {amm_net:,.2f}")
    print(f"  SFD vault (0.20%):          cost US$ 20.00  | net R$ {vault_net:,.2f}")
    bank_pretax = 10_000 * (1 - 0.02) * USD_BRL
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): US$ 195.00 | +R$ {amm_net-bank_pretax:,.2f}")
    print("  The 3.5% IOF (US$ 350.00) in the bank line is NOT a saving: "
          "swapping on-chain would not remove tax or reporting duties "
          "(WHITEPAPER.md section 2.1); no SFD tax is modelled here, so "
          "the net lines are not like-for-like and only the before-tax "
          "difference above compares spread with fee.")
    assert abs(bank_net - 51_030.00) < 0.01
    assert abs(amm_net - bank_pretax - 1_053.00) < 0.01

    print("\n== Forward hedge (WHITEPAPER.md section 6.2) ==")
    print(f"  Exporter locks EUR 100,000 at EUR/BRL {EUR_BRL:.3f} for 90 days")
    print(f"  Strike value inside the collateral band (capped forward, "
          f"NOT guaranteed; beyond the band the payoff caps): "
          f"R$ {100_000*EUR_BRL:,.2f}")
    print(f"  If spot at settlement is 6.20: unhedged R$ 620,000.00, "
          f"hedged R$ {100_000*EUR_BRL:,.2f} (cost of the capped hedge, inside the band)")
    print(f"  If spot at settlement is 5.40: unhedged R$ 540,000.00, "
          f"hedged R$ {100_000*EUR_BRL:,.2f} (hedge paid)")
    assert abs(100_000 * EUR_BRL - 583_200.00) < 0.01

    print("\n== Fees, 10,000 EUR / 30 days (WHITEPAPER.md sections 7/8) ==")
    print(f"  Mint 0.10%: {MINT_EUR*0.001:.2f} EUR")
    print(f"  Stability 3% APY: {MINT_EUR*0.03*30/365:.2f} EUR")
    print(f"  Redeem 0.10%: {MINT_EUR*0.001:.2f} EUR")
    print(f"  Total: {MINT_EUR*0.001 + MINT_EUR*0.03*30/365 + MINT_EUR*0.001:.2f} EUR")
    assert abs(MINT_EUR*0.001 + MINT_EUR*0.03*30/365 + MINT_EUR*0.001 - 44.66) < 0.01

    print("\nRows above: WHITEPAPER.md sections 3.1/3.3 (vault), 6.1 "
          "(swaps, costs), 2.1 (IOF), 6.2 (forward), 7/8 (fees).")

    # ================================================================
    # AMM design shoot-out (WHITEPAPER.md section 6.1)
    # Pool: SATEUR/SATUSD, oracle rate 1.08 USD/EUR, TVL $1,000,000,
    # balanced ($500k each side). Slippage is gross of the 0.05%
    # protocol fee, which is identical for every design.
    # Designs:
    #   SS100  stableswap-style StableSwap, A = 100  (Egorov 2019 reference)
    #   SS1000 stableswap-style StableSwap, A = 1000 (3pool-style)
    #   CL     Oracle-re-centred concentrated liquidity, range +-0.1%
    #   CPMM   Constant product (constant-product AMM v2 style), baseline
    # StableSwap uses price-scaled balances: EUR x 1.08, USD x 1.0.
    # ================================================================
    print("\n== AMM shoot-out: SATEUR/SATUSD, $1M pool, oracle 1.08 ==")


    import math
    ORACLE = 1.08
    X0 = 500_000.0 / ORACLE   # 462,962.96 EUR
    Y0 = 500_000.0            # USD
    PA = ORACLE / 1.001
    PB = ORACLE * 1.001
    L_CL = cl_liquidity(X0, ORACLE, PA, PB)
    # CL reserves must be consistent: y implied by L must equal Y0.
    assert abs(L_CL * (math.sqrt(ORACLE) - math.sqrt(PA)) - Y0) < 0.01

    print("Slippage in basis points (1 bp = 0.01%), vs oracle rate 1.08:")
    print(f"{'Sell EUR':>10} | {'SS A=100':>8} | {'SS A=1000':>9} | "
          f"{'CL +-0.1%':>9} | {'CPMM':>8}")
    results = {}
    for dx in [1_000.0, 10_000.0, 100_000.0, 250_000.0, 500_000.0]:
        dy100, _, _ = ss_swap(X0, Y0, dx, 100)
        dy1000, _, _ = ss_swap(X0, Y0, dx, 1000)
        dy_cp, _, _ = cpmm_swap(X0, Y0, dx)
        r_cl = cl_swap(X0, Y0, dx, L_CL, PA, PB)
        s100, s1000, s_cp = slip(dy100, dx), slip(dy1000, dx), slip(dy_cp, dx)
        s_cl = slip(r_cl[0], dx) if r_cl else None
        results[dx] = (s100, s1000, s_cl, s_cp)
        cl_txt = f"{s_cl:8.2f}" if s_cl is not None else "EXHAUSTED"
        print(f"{dx:10,.0f} | {s100:8.2f} | {s1000:9.2f} | {cl_txt} | {s_cp:8.2f}")
    # Sanity: near-zero slippage for a tiny trade in every design.
    for dx in [1_000.0, 10_000.0, 100_000.0]:
        s100, s1000, s_cl, s_cp = results[dx]
        assert s1000 < s100, (dx, s1000, s100)
        assert s100 < s_cp, (dx, s100, s_cp)
        assert s_cl is not None and s_cl < s1000, (dx, s_cl, s1000)
    assert abs(results[1_000.0][0]) < 0.5  # ~zero slippage at 1k
    # CL absorbs a 400k one-sided flow but not 500k.
    assert cl_swap(X0, Y0, 400_000.0, L_CL, PA, PB) is not None
    assert cl_swap(X0, Y0, 500_000.0, L_CL, PA, PB) is None
    max_fill = cl_max_fill(X0, L_CL, PA, PB)
    print(f"CL range max absorbable EUR->USD flow: {max_fill:,.0f} EUR "
          f"(about the full EUR side of the pool)")

    print("\n-- Stress: EUR 400,000 one-sided flow, then EUR 100,000 more --")
    print("First swap drains the pool toward one side; the second swap")
    print("shows what is left. Marginal price = price of a 1 EUR probe.")
    for label, fn in [("SS A=100", lambda x, y, dx: ss_swap(x, y, dx, 100)),
                      ("SS A=1000", lambda x, y, dx: ss_swap(x, y, dx, 1000)),
                      ("CPMM", cpmm_swap)]:
        dy1, x1, y1 = fn(X0, Y0, 400_000.0)
        dy2, _, _ = fn(x1, y1, 100_000.0)
        dy_probe, _, _ = fn(x1, y1, 1.0)
        print(f"  {label:>9}: first slippage {slip(dy1, 400_000.0):7.2f} bp "
              f"| second slippage {slip(dy2, 100_000.0):7.2f} bp "
              f"| marginal price after flow {dy_probe:.4f} USD/EUR "
              f"| USD left {y1:,.0f}")
        if label == "SS A=100":
            ss100_first = slip(dy1, 400_000.0)
            ss100_second = slip(dy2, 100_000.0)
        if label == "SS A=1000":
            ss1000_first = slip(dy1, 400_000.0)
            ss1000_second = slip(dy2, 100_000.0)
    _, x1, y1 = cl_swap(X0, Y0, 400_000.0, L_CL, PA, PB)
    r2 = cl_swap(x1, y1, 100_000.0, L_CL, PA, PB)
    print(f"  {'CL +-0.1%':>9}: first slippage "
          f"{slip(cl_swap(X0, Y0, 400_000.0, L_CL, PA, PB)[0], 400_000.0):7.2f} bp "
          f"| second swap "
          f"{'EXHAUSTED — only ' + format(cl_max_fill(x1, L_CL, PA, PB), ',.0f') + ' EUR fits in range' if r2 is None else format(slip(r2[0], 100_000.0), '.2f') + ' bp'}")
    assert r2 is None
    # The shoot-out's key asymmetry: stableswap lets a one-sided flow
    # drain the pool at a near-peg price (cheap first swap, ruined
    # second swap); CL hard-stops instead (cheap first swap, then
    # exhaustion). Neither is free.
    assert ss100_first < 300 and ss100_second > 1000
    assert ss1000_first < ss100_first and ss1000_second > 1000
    print("\nShoot-out complete: no design dominates — see WHITEPAPER.md 6.1.")

    # ================================================================
    # Decision grid for the open Phase 2 parameters
    # (DECISIONS_PENDING.md). This section quantifies the owner's
    # open choices -- stableswap amplification A, CL range, and
    # the fee split -- it does not adopt any of them. Same pool
    # as the shoot-out: SATEUR/SATUSD, $1,000,000 TVL, balanced,
    # oracle 1.08. Each design is priced standalone on the full
    # $1M; the hybrid pool's reserve split between sub-pools is
    # part of the same open decision, so these are comparison
    # numbers, not a genesis allocation. Slippage is gross of
    # the 5 bp swap fee unless a line says otherwise.
    # ================================================================
    print("\n== Decision grid: open Phase 2 parameters (not adopted) ==")
    print("Standalone designs on the same $1M pool, oracle 1.08;")
    print("slippage gross of the 5 bp swap fee unless stated.")

    # -- (a) StableSwap amplification A --
    print("\n-- (a) StableSwap A: normal slippage vs toxic drain --")
    print("Toxic flow: one EUR 400,000 sell into the balanced pool.")
    print("'Extracted' is the USD paid out; 'shortfall' is the gap")
    print("to the EUR 400,000 oracle value. The closer extracted")
    print("sits to oracle value, the more a seller dumping EUR the")
    print("pool should not want takes out -- the drain subsidy.")
    print(f"{'A':>6} | {'slip 10k':>8} | {'slip 100k':>9} | "
          f"{'slip 250k':>9} | {'extracted $':>11} | {'shortfall $':>11} | "
          f"{'% oracle':>8} | {'USD left':>9}")
    a_rows = []
    for A in [25, 50, 100, 250, 500, 1000]:
        slips = [slip(ss_swap(X0, Y0, dx, A)[0], dx)
                 for dx in [10_000.0, 100_000.0, 250_000.0]]
        dy_toxic, _, y_left = ss_swap(X0, Y0, 400_000.0, A)
        oracle_value = 400_000.0 * ORACLE
        shortfall = oracle_value - dy_toxic
        a_rows.append((A, slips, dy_toxic, shortfall, y_left))
        print(f"{A:6d} | {slips[0]:8.2f} | {slips[1]:9.2f} | "
              f"{slips[2]:9.2f} | {dy_toxic:11,.0f} | {shortfall:11,.0f} | "
              f"{dy_toxic / oracle_value * 100:8.2f} | {y_left:9,.0f}")
    # Higher A: cheaper normal trades, richer toxic extraction,
    # less USD left behind. Both directions asserted, not assumed.
    for prev, cur in zip(a_rows, a_rows[1:]):
        for s_prev, s_cur in zip(prev[1], cur[1]):
            assert s_cur < s_prev, (prev, cur)
        assert cur[2] > prev[2], (prev, cur)      # extracted rises
        assert cur[3] < prev[3], (prev, cur)      # shortfall falls
        assert cur[4] < prev[4], (prev, cur)      # USD left falls
        assert abs(cur[2] + cur[4] - Y0) < 0.01   # conservation
    fee_bps = AMM_FEE * 10_000
    backstop_bps = (MINT_FEE + REDEEM_FEE) * 10_000
    first_under = next(A for A, slips, *_ in a_rows
                       if slips[1] + fee_bps < backstop_bps)
    print(f"Reading: A={first_under} is the first grid value whose "
          f"EUR 100,000 slippage plus the {fee_bps:.0f} bp fee beats "
          f"the {backstop_bps:.0f} bp mint/redeem backstop.")
    a100 = next(r for r in a_rows if r[0] == 100)
    a1000 = next(r for r in a_rows if r[0] == 1000)
    print(f"Reading: A=100 -> A=1000 saves "
          f"{a100[1][0] - a1000[1][0]:.2f} bp at EUR 10,000 and "
          f"{a100[1][1] - a1000[1][1]:.2f} bp at EUR 100,000, and "
          f"pays a toxic EUR 400,000 seller "
          f"${a1000[2] - a100[2]:,.0f} more.")

    # -- (b) Concentrated-liquidity range --
    print("\n-- (b) CL range: slippage, capacity, oracle tolerance --")
    print("Range is the half-width in bps: [centre/(1+r), centre*(1+r)]")
    print("with r = bps/10000, as in prototype/amm.py. An oracle")
    print("error equal to the half-width puts the true price at the")
    print("range edge (pool one-sided, exhausted in that direction);")
    print("half that error already mis-centres the pool by half its")
    print("range. The cross-divergence halt is 0.5% = 50 bp.")
    halt_bps = 0.005 * 10_000
    print(f"{'range bp':>8} | {'slip 10k':>8} | {'slip 100k':>9} | "
          f"{'max fill EUR':>12} | {'max fill $':>10} | "
          f"{'lower edge':>10} | {'upper edge':>10} | "
          f"{'edge % halt':>11} | {'halt margin':>11}")
    cl_rows = []
    for range_bps in [5, 10, 25, 50, 100]:
        r = range_bps / 10_000
        pa, pb = ORACLE / (1 + r), ORACLE * (1 + r)
        L = cl_liquidity(X0, ORACLE, pa, pb)
        assert abs(L * (math.sqrt(ORACLE) - math.sqrt(pa)) - Y0) < 0.01
        slips = []
        for dx in [10_000.0, 100_000.0]:
            filled = cl_swap(X0, Y0, dx, L, pa, pb)
            assert filled is not None, (range_bps, dx)
            slips.append(slip(filled[0], dx))
        max_fill_eur = cl_max_fill(X0, L, pa, pb)
        lower_edge_bps = (1 - pa / ORACLE) * 10_000
        upper_edge_bps = (pb / ORACLE - 1) * 10_000
        halt_margin_bps = halt_bps - range_bps
        cl_rows.append((range_bps, slips, max_fill_eur,
                        lower_edge_bps, upper_edge_bps, halt_margin_bps))
        print(f"{range_bps:8d} | {slips[0]:8.2f} | {slips[1]:9.2f} | "
              f"{max_fill_eur:12,.0f} | {max_fill_eur * ORACLE:10,.0f} | "
              f"{lower_edge_bps:10.2f} | {upper_edge_bps:10.2f} | "
              f"{range_bps / halt_bps * 100:11.0f} | {halt_margin_bps:11.0f}")
    print("Oracle error that mis-centres by half the range, by range: "
          + ", ".join(f"{r_[0]} bp range -> {r_[0] / 2:.2f} bp"
                      for r_ in cl_rows))
    print("Halt margin is 50 bp minus the range: positive means the")
    print("range edge is reached that many bp before the halt can")
    print("fire; negative means the halt fires first, inside the range.")
    # Wider range: worse slippage, marginally larger max fill
    # (the pool holds the same $500k a side either way, so
    # capacity barely moves -- concentration buys price, not size).
    for prev, cur in zip(cl_rows, cl_rows[1:]):
        assert cur[1][0] > prev[1][0] and cur[1][1] > prev[1][1], (prev, cur)
        assert cur[2] > prev[2], (prev, cur)
        assert cur[5] < prev[5], (prev, cur)
    cl10 = next(r_ for r_ in cl_rows if r_[0] == 10)
    cl25 = next(r_ for r_ in cl_rows if r_[0] == 25)
    cl100 = next(r_ for r_ in cl_rows if r_[0] == 100)
    print(f"Reading: 10 bp -> 25 bp costs "
          f"{cl25[1][1] - cl10[1][1]:.2f} bp more slippage at "
          f"EUR 100,000 and multiplies the oracle-error tolerance "
          f"by {25 / 10:.1f}x; at 100 bp the EUR 100,000 slippage "
          f"({cl100[1][1]:.2f} bp) alone exceeds the {fee_bps:.0f} bp "
          f"swap fee.")

    # -- (c) Fee split --
    print("\n-- (c) Fee split: LP / insurance / protocol --")
    pool_tvl = 1_000_000.0
    supply = 1_000_000.0
    insurance_target = 0.05 * supply
    print(f"Assumptions: pool TVL ${pool_tvl:,.0f}, supply "
          f"${supply:,.0f}, insurance target 5% of supply = "
          f"${insurance_target:,.0f}. Years-to-target counts the")
    print("swap-fee insurance share alone -- it excludes the already")
    print("decided insurance income (50% of mint/redeem fees, 20% of")
    print("the stability fee, half the roll fee), so it is an upper")
    print("bound on the time, not a forecast.")
    splits = [(100, 0, 0), (70, 20, 10), (50, 30, 20), (50, 50, 0)]
    for lp_pct, ins_pct, prot_pct in splits:
        assert lp_pct + ins_pct + prot_pct == 100, (lp_pct, ins_pct, prot_pct)
    for volume_multiple in [10, 50, 200]:
        annual_volume = volume_multiple * pool_tvl
        fee_pool = annual_volume * AMM_FEE
        print(f"\nAnnual swap volume {volume_multiple}x TVL = "
              f"${annual_volume:,.0f}; 5 bp fee pool = ${fee_pool:,.0f}/yr")
        print(f"{'LP/ins/prot':>11} | {'LP $/yr':>9} | {'LP APR':>7} | "
              f"{'ins $/yr':>9} | {'yrs to target':>13} | {'prot $/yr':>9}")
        rows = []
        for lp_pct, ins_pct, prot_pct in splits:
            lp_usd = fee_pool * lp_pct / 100
            ins_usd = fee_pool * ins_pct / 100
            prot_usd = fee_pool * prot_pct / 100
            assert abs(lp_usd + ins_usd + prot_usd - fee_pool) < 0.01
            lp_apr = lp_usd / pool_tvl * 100
            years = insurance_target / ins_usd if ins_usd > 0 else None
            rows.append((lp_apr, years))
            years_txt = f"{years:13.2f}" if years is not None else "        never"
            print(f"{lp_pct:3d}/{ins_pct:2d}/{prot_pct:<3d} | "
                  f"{lp_usd:9,.0f} | {lp_apr:6.2f}% | {ins_usd:9,.0f} | "
                  f"{years_txt} | {prot_usd:9,.0f}")
        # Sanity: the 100%-LP split pays LPs most and never funds
        # insurance from swaps; more insurance share, fewer years.
        assert rows[0][0] == max(r_[0] for r_ in rows)
        assert rows[0][1] is None
        finite_years = [r_[1] for r_ in rows if r_[1] is not None]
        assert finite_years == sorted(finite_years, reverse=True)
    # The unallocated half of mint/redeem fees, same split question:
    # mint and redeem each charge 10 bp, insurance already takes
    # 50% of both, so 5 bp of each mint and 5 bp of each redeem
    # is unallocated.
    assert MINT_FEE == REDEEM_FEE
    unallocated_rate = MINT_FEE / 2
    churn_example = 10 * supply
    unallocated_pool = churn_example * (MINT_FEE + REDEEM_FEE) / 2
    print(f"\nUnallocated mint/redeem half: {unallocated_rate * 10_000:.0f} bp "
          f"of each mint and each redeem. At an illustrative "
          f"${churn_example:,.0f} of mints plus ${churn_example:,.0f} "
          f"of redeems per year (10x supply each way) that is "
          f"${unallocated_pool:,.0f}/yr to split the same way:")
    for lp_pct, ins_pct, prot_pct in splits:
        print(f"  {lp_pct}/{ins_pct}/{prot_pct}: LP "
              f"${unallocated_pool * lp_pct / 100:,.0f} | insurance "
              f"${unallocated_pool * ins_pct / 100:,.0f} | protocol "
              f"${unallocated_pool * prot_pct / 100:,.0f}")
    print("\nDecision grid complete: options quantified, none adopted — "
          "see DECISIONS_PENDING.md.")

    # ================================================================
    # Pool parameter re-examination (DECISIONS.md section 8).
    # The grid above priced each leg alone on the full $1M with a
    # correct oracle. This section prices the COMPOSED hybrid
    # pool (CL first to its hard stop, remainder stableswap, 5 bp
    # fee on gross) with the sub-pool reserve split at 50/50 of
    # TVL -- itself still undecided, so 20/80 and 80/20 are shown
    # as sensitivity -- under a stale centre: the true rate sits
    # below the centre and a fast seller chooses the size that
    # maximises profit (net USD out minus EUR in at the true
    # rate). That profit is the LP's adverse-selection loss
    # (LVR). Annualised rows are an upper bound, not a forecast:
    # the attacker exploits every lag opportunity against a
    # freshly re-centred pool, with unlimited capital and no gas.
    # Their use is relative -- which design bleeds less, and by
    # what factor -- not absolute.
    # ================================================================
    print("\n== Pool re-examination: composed hybrid, stale centre ==")
    print("Sub-pools 50/50 of $1M TVL unless stated; attacker sells")
    print("EUR at a centre above the true rate, size chosen to")
    print("maximise profit. Annualised LVR is an upper bound.")


    designs = [("A50/r25", 50, 25), ("A100/r25", 100, 25),
               ("A25/r25", 25, 25), ("A50/r50", 50, 50),
               ("A25/r50", 25, 50), ("A50/r100", 50, 100),
               ("A25/r100", 25, 100), ("A25/r200", 25, 200)]
    attack_sizes = [1_000, 2_000, 3_500, 5_000, 7_500, 10_000,
                    15_000, 20_000, 30_000, 45_000, 65_000, 90_000,
                    120_000, 160_000, 210_000, 270_000, 340_000,
                    420_000]
    nets = {name: {dx: hybrid_net(dx, A, rng)
                   for dx in attack_sizes}
            for name, A, rng in designs}

    print("\n-- Normal cost, correct centre, all-in bp vs oracle --")
    print(f"{'sell EUR':>9} | " + " | ".join(f"{n:>8}" for n, _, _ in designs))
    normal_cost = {}
    for dx in [1_000.0, 10_000.0, 50_000.0, 100_000.0, 200_000.0]:
        row = []
        for name, A, rng in designs:
            cost = (1 - hybrid_net(dx, A, rng) / (dx * ORACLE)) * 10_000
            normal_cost[(name, dx)] = cost
            row.append(cost)
        print(f"{dx:9,.0f} | " + " | ".join(f"{c:8.1f}" for c in row))
    # A is invisible in normal composed flow (the CL leg absorbs
    # it); the range is the normal-cost dial. At EUR 100k the
    # 50 bp range still beats the 20 bp backstop, 100 bp does not.
    assert abs(normal_cost[("A25/r25", 100_000.0)]
               - normal_cost[("A100/r25", 100_000.0)]) < 0.1
    assert normal_cost[("A50/r50", 100_000.0)] < backstop_bps
    assert normal_cost[("A50/r100", 100_000.0)] > backstop_bps

    print("\n-- Expected toxic profit per stale-centre event, $ --")
    print("Centre error ~ Normal(0, sigma), deterministic")
    print("200-point quantile quadrature; attacker optimal size.")
    exp_profit = {}
    for sigma in [5.0, 10.0, 25.0, 50.0]:
        row = []
        for name, _, _ in designs:
            e = expected_profit(nets[name], sigma)
            exp_profit[(name, sigma)] = e
            row.append(e)
        print(f"sigma {sigma:4.0f}bp | "
              + " | ".join(f"{n} ${e:,.0f}"
                           for (n, _, _), e in zip(designs, row)))
    # LVR roughly halves per doubling of the range and barely
    # moves with A at small sigma: the range, not A, is the
    # adverse-selection dial in composed flow.
    assert exp_profit[("A50/r50", 10.0)] < 0.6 * exp_profit[("A50/r25", 10.0)]
    assert exp_profit[("A50/r100", 10.0)] < 0.6 * exp_profit[("A50/r50", 10.0)]
    assert abs(exp_profit[("A25/r25", 10.0)]
               - exp_profit[("A100/r25", 10.0)]) \
        < 0.1 * exp_profit[("A50/r25", 10.0)]

    print("\n-- Annualised LVR upper bound, % of TVL/yr --")
    print("Centre lags spot by the stated interval; sigma is the")
    print("annual vol scaled to that interval. Gross swap fees at")
    print("50x annual volume are 2.50% of TVL (LP 70% = 1.75%).")
    for label, vol, lag_h in [("EUR/USD vol8% lag15m", 0.08, 0.25),
                              ("EUR/USD vol8% lag1h", 0.08, 1.0),
                              ("weak pair vol16% lag15m", 0.16, 0.25)]:
        sigma = vol * math.sqrt(lag_h / 8760) * 10_000
        opps = 8760 / lag_h
        row = []
        for name, _, _ in designs:
            annual = expected_profit(nets[name], sigma) * opps / 10_000
            row.append(annual)  # $/yr on $1M -> % of TVL
        print(f"{label} (sigma {sigma:.1f}bp) | "
              + " | ".join(f"{n} {a:.2f}%"
                           for (n, _, _), a in zip(designs, row)))
        if lag_h == 0.25 and vol == 0.08:
            lvr15 = {n: a for (n, _, _), a in zip(designs, row)}
    # At 50x volume the 25 bp range bleeds more than the whole
    # gross fee pool in this bound; 50 bp roughly breaks even at
    # a 70% LP share; 100 bp leaves the LP ahead.
    assert lvr15["A50/r25"] > 2.50
    assert lvr15["A50/r50"] < 2.50
    assert lvr15["A50/r100"] < 1.75

    print("\n-- Reserve-split sensitivity, centre error 100 bp --")
    true100 = ORACLE * 0.99
    for cl_share in [0.2, 0.5, 0.8]:
        cells = []
        for name, A, rng in designs[:5]:
            best = max([0.0] + [
                hybrid_net(dx, A, rng, cl_share=cl_share) - dx * true100
                for dx in attack_sizes])
            cells.append(f"{name} ${best:,.0f}")
        print(f"CL share {cl_share:.0%} | " + " | ".join(cells))

    print("\n-- A tail: EUR 400k composed sale --")
    print("Legit cost at a correct centre (the mint-paused exit")
    print("price) vs attacker profit at a 500 bp centre error.")
    for A in [10, 25, 50, 100]:
        net = hybrid_net(400_000.0, A, 50)
        cost = (1 - net / (400_000.0 * ORACLE)) * 10_000
        profit500 = net - 400_000.0 * ORACLE * 0.95
        print(f"A={A:3d} r50 | legit cost {cost:6.0f} bp | "
              f"attacker profit @500bp ${profit500:,.0f}")

    print("\n-- Small-pool launch: normal cost all-in bp --")
    for tvl in [10_000.0, 50_000.0, 100_000.0]:
        for dx in [100.0, 1_000.0, 5_000.0]:
            if dx * ORACLE > tvl * 0.9:
                continue
            cells = []
            for name, A, rng in [designs[0], designs[3], designs[5]]:
                cost = (1 - hybrid_net(dx, A, rng, tvl=tvl)
                        / (dx * ORACLE)) * 10_000
                cells.append(f"{name} {cost:.1f}")
            print(f"TVL ${tvl:,.0f} sell EUR {dx:,.0f} | "
                  + " | ".join(cells))
    print("Reading: at launch size the backstop (20 bp) is the")
    print("product for anything but small trades, in every design.")
    print("\nRe-examination complete — see DECISIONS.md section 8.")

    # ================================================================
    # Reserve-split sweep (DECISIONS.md section 9). Section 8
    # decided A = 25, the 50 bp major-pair CL range and the
    # 80/20/0 fee split on a composed pool whose sub-pool
    # reserve split was assumed 50/50 and left undecided --
    # reopening gate 1 of that section. This sweep holds the
    # decided terms fixed ($1M TVL, oracle 1.08, 5 bp fee) and
    # varies only the CL share of genesis reserves. Criteria
    # were fixed before the vote: normal user cost at
    # EUR 10k/50k/100k/200k against the 20 bp mint/redeem
    # backstop, LP adverse selection (expected toxic profit
    # per stale-centre event and the annualised LVR upper
    # bound, same method as the re-examination above: vol 8%,
    # 15-minute centre lag, attacker optimal size, 200-point
    # quantile quadrature), the EUR 400k tail (legitimate exit
    # cost at a correct centre -- the mint-paused price -- and
    # attacker profit at a 500 bp centre error), CL capacity,
    # and simplicity. Same model limits as section 8: zero
    # external spread, unlimited attacker capital, free
    # re-centring, an unmeasured centre lag, and volume held
    # fixed while the price worsens.
    # ================================================================
    print("\n== Reserve-split sweep: CL share, decided terms ==")
    print("A = 25, range 50 bp, $1M TVL, oracle 1.08, fee 5 bp;")
    print("only the CL share of genesis reserves varies.")
    rs_shares = [0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.80]
    rs_rows = {}
    rs_sigma_15m = 0.08 * math.sqrt(0.25 / 8760) * 10_000
    for rs_share in rs_shares:
        rs_costs = {}
        for rs_dx in [10_000.0, 50_000.0, 100_000.0, 200_000.0]:
            rs_net = hybrid_net(rs_dx, 25, 50, cl_share=rs_share)
            rs_costs[rs_dx] = (1 - rs_net / (rs_dx * ORACLE)) * 10_000
        # CL capacity (max fill, EUR) at this share.
        rs_x_cl = 1_000_000.0 * rs_share / 2 / ORACLE
        rs_r = 50 / 10_000
        rs_pa, rs_pb = ORACLE / (1 + rs_r), ORACLE * (1 + rs_r)
        rs_L = cl_liquidity(rs_x_cl, ORACLE, rs_pa, rs_pb)
        rs_capacity = max(cl_max_fill(rs_x_cl, rs_L, rs_pa, rs_pb), 0.0)
        # Expected toxic profit per stale-centre event, sigma
        # 10 bp and the 15-minute-lag sigma; annualised bound
        # as in the re-examination (every lag opportunity
        # exploited against a freshly re-centred pool).
        rs_nets = {dx: hybrid_net(dx, 25, 50, cl_share=rs_share)
                   for dx in attack_sizes}
        rs_exp10 = expected_profit(rs_nets, 10.0)
        rs_exp15 = expected_profit(rs_nets, rs_sigma_15m)
        rs_lvr = rs_exp15 * (8760 / 0.25) / 10_000  # % of TVL/yr
        rs_net400 = hybrid_net(400_000.0, 25, 50, cl_share=rs_share)
        rs_tail_cost = (1 - rs_net400 / (400_000.0 * ORACLE)) * 10_000
        rs_profit500 = rs_net400 - 400_000.0 * ORACLE * 0.95
        rs_rows[rs_share] = (rs_costs, rs_capacity, rs_exp10,
                             rs_exp15, rs_lvr, rs_tail_cost,
                             rs_profit500)
        print(f"CL {rs_share:.0%} | cost bp 10k {rs_costs[10_000.0]:6.2f} "
              f"50k {rs_costs[50_000.0]:6.2f} "
              f"100k {rs_costs[100_000.0]:6.2f} "
              f"200k {rs_costs[200_000.0]:6.2f} | "
              f"CL max fill EUR {rs_capacity:9,.0f} | "
              f"toxic/event sigma10 ${rs_exp10:6.2f} "
              f"sigma15m ${rs_exp15:5.2f} | "
              f"LVR bound {rs_lvr:5.3f}% TVL/yr | "
              f"tail 400k legit {rs_tail_cost:6.1f} bp, "
              f"attacker @500bp ${rs_profit500:9,.0f}")
    # Monotone trade-off, asserted not assumed: more CL share
    # is cheaper for the normal user and the legitimate tail
    # exit, and bleeds more to the stale-centre attacker on
    # every toxic measure; capacity scales with the share.
    for rs_prev, rs_cur in zip(rs_shares, rs_shares[1:]):
        rs_a, rs_b = rs_rows[rs_prev], rs_rows[rs_cur]
        for rs_dx in rs_a[0]:
            assert rs_b[0][rs_dx] < rs_a[0][rs_dx], (rs_prev, rs_cur)
        assert rs_b[1] > rs_a[1]              # capacity rises
        assert rs_b[2] > rs_a[2]              # toxic/event rises
        assert rs_b[4] > rs_a[4]              # LVR bound rises
        assert rs_b[5] < rs_a[5]              # tail exit cheaper
        assert rs_b[6] > rs_a[6]              # tail extraction rises
    # The backstop crossing: at 30% CL the EUR 100k normal
    # cost already loses to the 20 bp mint/redeem backstop;
    # 40% is the first swept share that beats it there, and
    # even 60% still loses at EUR 200k.
    assert rs_rows[0.30][0][100_000.0] > backstop_bps
    assert rs_rows[0.40][0][100_000.0] < backstop_bps
    assert rs_rows[0.60][0][200_000.0] > backstop_bps
    assert rs_rows[0.80][0][200_000.0] < backstop_bps
    # LP fee cover at 50x annual volume: gross swap fees are
    # 2.50% of TVL, the LP's 80% share 2.00%. The LVR bound
    # stays under the LP share through 60% CL and exceeds it
    # at 80% -- there the bound eats the LP's whole fee share.
    assert rs_rows[0.60][4] < 2.00 < rs_rows[0.80][4]
    # The 50% row reproduces section 8's composed numbers
    # (EUR 100k 15.7 bp, LVR bound 1.56%, tail 132 bp /
    # $15,904), so the sweep and the re-examination agree.
    assert abs(rs_rows[0.50][0][100_000.0] - 15.7) < 0.1
    assert abs(rs_rows[0.50][4] - 1.56) < 0.01
    assert abs(rs_rows[0.50][5] - 132) < 1
    assert abs(rs_rows[0.50][6] - 15_904) < 5
    print("Reading: 40% is the first swept share beating the")
    print("20 bp backstop at EUR 100k; 80% breaks LP fee cover")
    print("in the LVR bound. Decision: DECISIONS.md section 9.")

    # ================================================================
    # SATBRL design (WHITEPAPER.md section 3.5, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 90,000 (same illustrative base as the rest of the paper)
    #   USD/BRL 5.68 (8 Dec 2026: 5.6828; Trading Economics
    #   5.7016 on 4 Dec 2026; 30-day range 5.5108-5.9490)
    #   => BTC/BRL = 90,000 * 5.68 = 511,200
    #   => EUR/BRL cross = 511,200 / 83,333.33 = 6.1344
    # PTAX fixing design: BCB Resolution 45/2020 — four 2-minute polls
    # at random starts inside 10:00-10:10, 11:00-11:10, 12:00-12:10 and
    # 13:00-13:10 Brasilia time; two highest and two lowest quotes
    # dropped on each side; day's PTAX = average of the four polls,
    # published about 13:05. DLC settlement uses PTAX (as BRL NDFs do);
    # PTAX fixes the amount owed, live spot moves the money.
    # IOF re-verified Dec 2026: 3.5% on general outbound FX (Decree
    # 12,499/2025, in force 11 Jun 2025, restored by STF injunction
    # 16 Jul 2025 in ADC 96, merits still pending); 1.10% for
    # investment-purpose remittances; 0.38% on inbound FX.
    # ================================================================
    print("\n== SATBRL design: mint R$ 10,000 at BTC/BRL 511,200 (Dec 2026) ==")
    USD_BRL_DEC2026 = 5.68
    BTC_BRL = BTC_USD * USD_BRL_DEC2026   # 511,200
    EUR_BRL_DEC2026 = BTC_BRL / BTC_EUR   # 6.1344
    MINT_BRL = 10_000.0
    print(f"BTC/USD {BTC_USD:,.0f} | USD/BRL {USD_BRL_DEC2026} (8 Dec 2026) | "
          f"BTC/BRL {BTC_BRL:,.0f} | EUR/BRL {EUR_BRL_DEC2026:.4f}")
    print(f"Each side locks {MINT_BRL/BTC_BRL:.6f} BTC, "
          f"total {2*MINT_BRL/BTC_BRL:.6f} BTC (R$ 20,000)\n")
    print("-- SATBRL vault settlement (WHITEPAPER.md section 3.5) --")
    for p1 in [460_080.00, 562_320.00, 255_600.00, 1_022_400.00]:
        show("settle", MINT_BRL, BTC_BRL, p1, ccy="BRL")
    for p1, hp_ret in [(460_080.00, -0.20), (562_320.00, 0.20),
                       (255_600.00, -1.00), (1_022_400.00, 2.00)]:
        r = settle(MINT_BRL, BTC_BRL, p1)
        assert abs(r["user_ccy"] - MINT_BRL) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (USD/BRL 5.68) --")
    bank_net_dec = 10_000 * (1 - 0.02 - 0.035) * USD_BRL_DEC2026
    amm_net_dec = amm_swap(10_000, USD_BRL_DEC2026)[1]
    vault_net_dec = vault_swap(10_000, USD_BRL_DEC2026)[1]
    print(f"  Bank (2% spread + 3.5% IOF): net R$ {bank_net_dec:,.2f}")
    print(f"  SFD AMM (0.05%):            net R$ {amm_net_dec:,.2f}")
    print(f"  SFD vault (0.20%):          net R$ {vault_net_dec:,.2f}")
    bank_pretax_dec = 10_000 * (1 - 0.02) * USD_BRL_DEC2026
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): US$ 195.00 | +R$ {amm_net_dec-bank_pretax_dec:,.2f}")
    print("  IOF is not a saving (section 2.1 note above): the bank net "
          "includes 3.5% IOF, the SFD nets model no tax.")
    assert abs(bank_net_dec - 53_676.00) < 0.01
    assert abs(amm_net_dec - 56_771.60) < 0.01
    assert abs(vault_net_dec - 56_686.46) < 0.01
    assert abs(amm_net_dec - bank_pretax_dec - 1_107.60) < 0.01

    print("\n-- EUR/BRL cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_BRL_DEC2026)
    print(f"  10,000 SATEUR -> SATBRL: gross R$ {gross:,.2f} | "
          f"fee R$ {gross*AMM_FEE:,.2f} | net R$ {net:,.2f}")
    assert abs(EUR_BRL_DEC2026 - 6.1344) < 0.0001
    assert abs(net - 61_313.33) < 0.01

    print("\n-- BRL volatility vs the +-30% roll band --")
    print(f"  30-day USD/BRL range 5.5108-5.9490 = "
          f"{(5.5108/USD_BRL_DEC2026-1)*100:+.2f}% to "
          f"{(5.9490/USD_BRL_DEC2026-1)*100:+.2f}% around 5.68")
    print("  The roll band is driven by BTC, not by BRL: a month of real")
    print("  moves fits inside +-5%, far inside the +-30% roll trigger.")
    assert abs(5.9490 / USD_BRL_DEC2026 - 1) < 0.30
    assert abs(5.5108 / USD_BRL_DEC2026 - 1) < 0.30

    print("\nSATBRL rows match WHITEPAPER.md section 3.5.")

    # ================================================================
    # SATJPY design (WHITEPAPER.md section 3.6, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 90,000 (same illustrative base as the rest of the paper)
    #   USD/JPY 160.65 (7 Dec 2026: 160.652; Dec 2026 range
    #   159.87-161.36; 30-day range 158.15-160.82 to 5 Dec 2026)
    #   => BTC/JPY = 90,000 * 160.65 = 14,458,500
    #   => EUR/JPY cross = 1.08 * 160.65 = 173.502
    # WMR 4pm London fix: FTSE Russell (Refinitiv Benchmark Services
    # (UK) Ltd), FCA-regulated, critical benchmark since 2024. 5-minute
    # window 15:57:30-16:02:30 London; trade currencies (incl. USD/JPY)
    # sampled every 1 second from EBS / LSEG Matching / Currenex;
    # median bid and offer; window widened from 60s to 300s in Feb 2015
    # after the FSB 2014 reforms. DLC settlement uses the WMR fix (as FX
    # derivatives do); the fix fixes the amount owed, live spot moves
    # the money. Japan has no central-bank daily reference table — the
    # BoJ publishes a Tokyo-market rate and Japanese accounting uses
    # each bank's TTM (MUFG's ~11:00 Tokyo board is the standard) — so
    # a single bank's TTM is not a fixing source.
    # Bank cost, Dec 2026: MUFG/SMBC board 8 Dec 2026 — TTB 159.40 /
    # 159.55 vs mid 160.40 / 160.55, i.e. JPY 1.00 below mid (~0.62%
    # one-way); receiving fee JPY 1,500 on a foreign-currency wire
    # converted to yen. JPY is ISO 4217 zero-decimal: SATJPY amounts
    # are whole yen.
    # ================================================================
    print("\n== SATJPY design: mint 1,000,000 JPY at BTC/JPY 14,458,500 (Dec 2026) ==")
    USD_JPY_DEC2026 = 160.65
    BTC_JPY = BTC_USD * USD_JPY_DEC2026   # 14,458,500
    EUR_JPY_DEC2026 = EUR_USD * USD_JPY_DEC2026   # 173.502
    MINT_JPY = 1_000_000.0
    print(f"BTC/USD {BTC_USD:,.0f} | USD/JPY {USD_JPY_DEC2026} (7 Dec 2026) | "
          f"BTC/JPY {BTC_JPY:,.0f} | EUR/JPY {EUR_JPY_DEC2026:.3f}")
    print(f"Each side locks {MINT_JPY/BTC_JPY:.6f} BTC, "
          f"total {2*MINT_JPY/BTC_JPY:.6f} BTC (2,000,000 JPY)\n")
    print("-- SATJPY vault settlement (WHITEPAPER.md section 3.6) --")
    for p1 in [13_012_650.00, 15_904_350.00, 7_229_250.00, 28_917_000.00]:
        show("settle", MINT_JPY, BTC_JPY, p1, ccy="JPY")
    for p1, hp_ret in [(13_012_650.00, -0.20), (15_904_350.00, 0.20),
                       (7_229_250.00, -1.00), (28_917_000.00, 2.00)]:
        r = settle(MINT_JPY, BTC_JPY, p1)
        assert abs(r["user_ccy"] - MINT_JPY) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (USD/JPY 160.65) --")
    # Quoted board TTB 159.40 (2026-12-17 audit D6), not design mid 160.65 - 1.00
    bank_net_jpy = 10_000 * 159.40 - 1_500
    amm_net_jpy = amm_swap(10_000, USD_JPY_DEC2026)[1]
    vault_net_jpy = vault_swap(10_000, USD_JPY_DEC2026)[1]
    print(f"  Bank (TTB 159.40 + JPY 1,500 receiving fee): net {bank_net_jpy:,.2f} JPY")
    print(f"  SFD AMM (0.05%):            net {amm_net_jpy:,.2f} JPY")
    print(f"  SFD vault (0.20%):          net {vault_net_jpy:,.2f} JPY")
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): +{amm_net_jpy-bank_net_jpy:,.2f} JPY "
          f"(about US$ {(amm_net_jpy-bank_net_jpy)/USD_JPY_DEC2026:,.2f})")
    assert abs(bank_net_jpy - 1_592_500.00) < 0.01
    assert abs(amm_net_jpy - 1_605_696.75) < 0.01
    assert abs(vault_net_jpy - 1_603_288.61) < 0.01
    assert abs(amm_net_jpy - bank_net_jpy - 13_196.75) < 0.01

    print("\n-- EUR/JPY cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_JPY_DEC2026)
    print(f"  10,000 SATEUR -> SATJPY: gross {gross:,.2f} JPY | "
          f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} JPY")
    assert abs(EUR_JPY_DEC2026 - 173.502) < 0.001
    assert abs(net - 1_734_152.49) < 0.01

    print("\n-- JPY volatility vs the +-30% roll band --")
    print(f"  30-day USD/JPY range 158.15-160.82 = "
          f"{(158.15/USD_JPY_DEC2026-1)*100:+.2f}% to "
          f"{(160.82/USD_JPY_DEC2026-1)*100:+.2f}% around 160.65")
    print("  A month of yen moves fits inside +-2%, far inside the")
    print("  +-30% roll trigger — the calmest of the four currencies")
    print("  designed so far.")
    assert abs(160.82 / USD_JPY_DEC2026 - 1) < 0.30
    assert abs(158.15 / USD_JPY_DEC2026 - 1) < 0.30

    print("\nSATJPY rows match WHITEPAPER.md section 3.6.")

    # ================================================================
    # SATGBP design (WHITEPAPER.md section 3.7, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 47,500 (8 Dec 2026: live price, day's range
    #   46,065-48,720 across sources; 46,893.93 at 17:58 UTC)
    #   GBP/USD 1.30 (8 Dec 2026: 1.2987-1.3012 across sources)
    #   => BTC/GBP = 47,500 / 1.30 = 36,538.46
    #   => EUR/GBP cross = 1.08 / 1.30 = 0.8308
    # NOTE: this is the first section priced at the LIVE BTC level.
    # Sections 3.3-3.6 use the BTC/USD 90,000 design base from the
    # original Satoshi Dollar paper; the live price on 8 Dec 2026 is
    # about half that. The vault ratios are identical at any price
    # level — only the BTC amounts scale — so the note changes
    # nothing about the design and corrects the record.
    # BoE daily spot rate: Bank of England, Statistical Interactive
    # Database, each London working day ~16:00 London, 23 currencies
    # vs sterling, quoted as foreign currency per GBP 1 (USD series
    # XUDLUSS). Fixed once published, never revised. The Bank states
    # these are spot rates, not official rates — a daily market
    # reading, not a regulated fixing with a published
    # anti-manipulation construction like PTAX or WMR. GBP/USD is
    # also a WMR trade currency, so the WMR 4pm fix is the natural
    # second source for the oracle diversity review.
    # Bank cost, Dec 2026: UK high-street FX margin 2.5-4%
    # (Barclays ~2.75-3.5%, HSBC ~2.9%, Lloyds ~3.25%, NatWest ~3%),
    # modelled at 3.0% + GBP 15 flat fee. a consumer FX transfer service ~0.41% + $1.70 on
    # USD->GBP (third-party checks of live quotes, Nov-Dec 2026).
    # BIS Triennial Apr 2025 (final tables, Jun 2026): GBP 10.2% of
    # turnover (down from 12.9% in 2022, turnover flat ~$967bn/day
    # while the market grew 27%); GBP/USD 7.6% of turnover,
    # ~$715bn/day, 4th most-traded pair.
    # 30-day GBP/USD range: 1.2918-1.3503 (30 daily candles to
    # 7 Dec 2026 = -0.63% to +3.87% around 1.30.
    # ================================================================
    print("\n== SATGBP design: mint 10,000 GBP at BTC/GBP 36,538.46 (Dec 2026) ==")
    BTC_USD_DEC2026 = 47_500.0
    GBP_USD_DEC2026 = 1.30
    BTC_GBP = BTC_USD_DEC2026 / GBP_USD_DEC2026   # 36,538.46
    EUR_GBP_DEC2026 = EUR_USD / GBP_USD_DEC2026   # 0.8308
    MINT_GBP = 10_000.0
    print(f"BTC/USD {BTC_USD_DEC2026:,.0f} (live, 8 Dec 2026) | "
          f"GBP/USD {GBP_USD_DEC2026} (8 Dec 2026) | "
          f"BTC/GBP {BTC_GBP:,.2f} | EUR/GBP {EUR_GBP_DEC2026:.4f}")
    print(f"Each side locks {MINT_GBP/BTC_GBP:.6f} BTC, "
          f"total {2*MINT_GBP/BTC_GBP:.6f} BTC (20,000 GBP)\n")
    print("-- SATGBP vault settlement (WHITEPAPER.md section 3.7) --")
    # Exact scenario prices, never cent-rounded prices fed
    # back in: rounding first made the -50% hedge balance a
    # negative dust amount printed as -0.000000 BTC (B9).
    for move in (0.9, 1.1, 0.5, 2.0):
        show("settle", MINT_GBP, BTC_GBP, BTC_GBP * move,
             ccy="GBP")
    for move, hp_ret in [(0.9, -0.20), (1.1, 0.20),
                         (0.5, -1.00), (2.0, 2.00)]:
        p1 = BTC_GBP * move
        r = settle(MINT_GBP, BTC_GBP, p1)
        assert abs(r["user_ccy"] - MINT_GBP) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (GBP/USD 1.30) --")
    bank_net_gbp = 10_000 / (GBP_USD_DEC2026 * 1.03) - 15
    amm_net_gbp = (10_000 / GBP_USD_DEC2026) * (1 - AMM_FEE)
    vault_net_gbp = (10_000 / GBP_USD_DEC2026) * (1 - REDEEM_FEE) * (1 - MINT_FEE)
    fxsvc_net_gbp = (10_000 - (10_000 * 0.0041 + 1.70)) / GBP_USD_DEC2026
    print(f"  Bank (3.0% margin + GBP 15 fee): net {bank_net_gbp:,.2f} GBP")
    print(f"  SFD AMM (0.05%):               net {amm_net_gbp:,.2f} GBP")
    print(f"  SFD vault (0.20%):             net {vault_net_gbp:,.2f} GBP")
    print(f"  FX service (~0.41% + $1.70):         net {fxsvc_net_gbp:,.2f} GBP")
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): +{amm_net_gbp-bank_net_gbp:,.2f} GBP "
          f"(about US$ {(amm_net_gbp-bank_net_gbp)*GBP_USD_DEC2026:,.2f})")
    assert abs(bank_net_gbp - 7_453.26) < 0.01
    assert abs(amm_net_gbp - 7_688.46) < 0.01
    assert abs(vault_net_gbp - 7_676.93) < 0.01
    assert abs(fxsvc_net_gbp - 7_659.46) < 0.01
    assert abs(amm_net_gbp - bank_net_gbp - 235.20) < 0.01

    print("\n-- EUR/GBP cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_GBP_DEC2026)
    print(f"  10,000 SATEUR -> SATGBP: gross {gross:,.2f} GBP | "
          f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} GBP")
    assert abs(EUR_GBP_DEC2026 - 0.8308) < 0.0001
    assert abs(net - 8_303.54) < 0.01

    print("\n-- GBP volatility vs the +-30% roll band --")
    print(f"  30-day GBP/USD range 1.2918-1.3503 = "
          f"{(1.2918/GBP_USD_DEC2026-1)*100:+.2f}% to "
          f"{(1.3503/GBP_USD_DEC2026-1)*100:+.2f}% around 1.30")
    print("  Sterling fell 3.38% over the month — the largest drift of")
    print("  the five currencies designed so far, still single digits")
    print("  and far inside the +-30% roll trigger.")
    assert abs(1.3503 / GBP_USD_DEC2026 - 1) < 0.30
    assert abs(1.2918 / GBP_USD_DEC2026 - 1) < 0.30

    print("\nSATGBP rows match WHITEPAPER.md section 3.7.")

    # ================================================================
    # SATCHF design (WHITEPAPER.md section 3.8, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 47,500 (8 Dec 2026: live price, same level as section
    #   3.7; BTC/USDT daily candle 8 Dec: open 47,427.88,
    #   high 48,168, low 46,550.50, close 47,709.61)
    #   USD/CHF 0.856 (8 Dec 2026: 0.856 as of 00:00 UTC;
    #   SNB's own table that day 0.8555; ECB reference 0.85543 —
    #   all three within 0.06%)
    #   => BTC/CHF = 47,500 * 0.856 = 40,660
    #   => EUR/CHF cross = 1.08 * 0.856 = 0.92448
    # BIS Triennial Apr 2025 (final tables, Jun 2026): CHF 6.3% of
    # turnover (~$601bn/day), up from 5.2% in 2022 (6.4% in the Sep
    # 2025 preliminary release); USD/CHF 4.8%, ~$455bn/day, up 60%
    # since 2022. Sixth most-traded currency, ahead of AUD and CAD.
    # SNB settlement fix: the SNB publishes 11am franc exchange
    # rates every business day for EUR, USD, GBP and JPY — SNB
    # computed rates based on a commercial FX fix (BFIX), published to four
    # decimal places, "for information purposes only" (SNB, Current
    # interest rates and exchange rates). SNB table 8 Dec 2026:
    # 1 USD = 0.8555 CHF, 1 EUR = 0.9281 CHF. SNB policy rate 0.00%
    # since 20 Jun 2025; next decision 10 Dec 2026, expected to hold
    # while the Fed hikes 25bp to 4.00-4.25% — policy divergence.
    # Bank cost, Dec 2026: UBS FX spot markup, official price list
    # (Dec 2025) — major currencies up to CHF 25,000: 1.70%
    # (1.60% to 50,000; 1.40% to 100,000; 0.40% above 1,000,000),
    # plus a CHF 5 outgoing-payment fee. US$ 10,000 is CHF 8,560,
    # inside the 1.70% tier.
    # a consumer FX transfer service USD->CHF ~0.45% + $1.70 (third-party checks of live
    # quotes, Dec 2026: moneytransfers $27.42 on $7,000 = 0.39%;
    # currencycalculator ~0.45% estimate).
    # 30-day USD/CHF range: 0.81276-0.85619 (daily candles,
    # 27 Oct-7 Dec 2026) = -5.05% to +0.02% around 0.856. The rate
    # sits at the 52-week high (0.85619, 7 Dec 2026): the franc at
    # its weakest vs the dollar in a year (52-week low 0.76038,
    # 26 Jan 2026 — USD/CHF up 12.6% across the year).
    # Stress-test note: on 15 Jan 2015 the SNB abandoned the
    # EUR/CHF 1.20 floor and EUR/CHF fell to about 0.85 intraday —
    # roughly 30% in a day. The franc itself once moved the size of
    # the whole +-30% roll band in one session; that is the honest
    # precedent for why the band exists.
    # ================================================================
    print("\n== SATCHF design: mint 10,000 CHF at BTC/CHF 40,660 (Dec 2026) ==")
    USD_CHF_DEC2026 = 0.856
    BTC_CHF = BTC_USD_DEC2026 * USD_CHF_DEC2026   # 40,660
    EUR_CHF_DEC2026 = EUR_USD * USD_CHF_DEC2026   # 0.92448
    MINT_CHF = 10_000.0
    print(f"BTC/USD {BTC_USD_DEC2026:,.0f} (live, 8 Dec 2026) | "
          f"USD/CHF {USD_CHF_DEC2026} (8 Dec 2026) | "
          f"BTC/CHF {BTC_CHF:,.0f} | EUR/CHF {EUR_CHF_DEC2026:.5f}")
    print(f"Each side locks {MINT_CHF/BTC_CHF:.6f} BTC, "
          f"total {2*MINT_CHF/BTC_CHF:.6f} BTC (20,000 CHF)\n")
    print("-- SATCHF vault settlement (WHITEPAPER.md section 3.8) --")
    for p1 in [36_594.00, 44_726.00, 20_330.00, 81_320.00]:
        show("settle", MINT_CHF, BTC_CHF, p1, ccy="CHF")
    for p1, hp_ret in [(36_594.00, -0.20), (44_726.00, 0.20),
                       (20_330.00, -1.00), (81_320.00, 2.00)]:
        r = settle(MINT_CHF, BTC_CHF, p1)
        assert abs(r["user_ccy"] - MINT_CHF) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (USD/CHF 0.856) --")
    bank_net_chf = 10_000 * USD_CHF_DEC2026 * (1 - 0.017) - 5
    amm_net_chf = amm_swap(10_000, USD_CHF_DEC2026)[1]
    vault_net_chf = vault_swap(10_000, USD_CHF_DEC2026)[1]
    fxsvc_net_chf = (10_000 * (1 - 0.0045) - 1.70) * USD_CHF_DEC2026
    print(f"  Bank (UBS 1.70% markup + CHF 5 fee): net {bank_net_chf:,.2f} CHF")
    print(f"  SFD AMM (0.05%):                   net {amm_net_chf:,.2f} CHF")
    print(f"  SFD vault (0.20%):                 net {vault_net_chf:,.2f} CHF")
    print(f"  FX service (~0.45% + $1.70):             net {fxsvc_net_chf:,.2f} CHF")
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): +{amm_net_chf-bank_net_chf:,.2f} CHF "
          f"(about US$ {(amm_net_chf-bank_net_chf)/USD_CHF_DEC2026:,.2f})")
    assert abs(bank_net_chf - 8_409.48) < 0.01
    assert abs(amm_net_chf - 8_555.72) < 0.01
    assert abs(vault_net_chf - 8_542.89) < 0.01
    assert abs(fxsvc_net_chf - 8_520.02) < 0.01
    assert abs(amm_net_chf - bank_net_chf - 146.24) < 0.01

    print("\n-- EUR/CHF cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_CHF_DEC2026)
    print(f"  10,000 SATEUR -> SATCHF: gross {gross:,.2f} CHF | "
          f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} CHF")
    assert abs(EUR_CHF_DEC2026 - 0.92448) < 0.00001
    assert abs(net - 9_240.18) < 0.01

    print("\n-- CHF volatility vs the +-30% roll band --")
    print(f"  30-day USD/CHF range 0.81276-0.85619 = "
          f"{(0.81276/USD_CHF_DEC2026-1)*100:+.2f}% to "
          f"{(0.85619/USD_CHF_DEC2026-1)*100:+.2f}% around 0.856")
    print("  The franc drifted 5% over the month — the largest drift")
    print("  of the six currencies designed so far — still single")
    print("  digits and far inside the +-30% roll trigger. But the")
    print("  2015 floor removal moved EUR/CHF ~30% in one day: the")
    print("  roll band is calibrated to a move this currency has")
    print("  actually made.")
    assert abs(0.85619 / USD_CHF_DEC2026 - 1) < 0.30
    assert abs(0.81276 / USD_CHF_DEC2026 - 1) < 0.30

    print("\nSATCHF rows match WHITEPAPER.md section 3.8.")

    # ================================================================
    # SATAUD design (WHITEPAPER.md section 3.9, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 47,500 (8 Dec 2026: live price, same level as
    #   sections 3.7 and 3.8; BTC/USDT daily candle 8 Dec:
    #   open 47,427.88, high 48,168, low 46,550.50, close 47,709.61)
    #   AUD/USD 0.6576 (8 Dec 2026 close; exchangerates.org.uk and
    #   currencynews; close 0.65719; RBA 4pm table 0.6561)
    #   => BTC/AUD = 47,500 / 0.6576 = 72,232.36
    #   => EUR/AUD cross = 1.08 / 0.6576 = 1.64234
    # BIS Triennial Apr 2025 (final tables, Jun 2026): AUD 6.1% of
    # turnover (~$582bn/day), down from 6.4% in 2022; seventh
    # most-traded currency, down from sixth — CHF (6.4%) overtook
    # it; AUD/USD 4.9%, ~$467bn/day, sixth most-traded pair.
    # RBA settlement fix: the RBA publishes daily exchange rates
    # each business day (excl. NSW public and bank holidays), based
    # on market rates around 4:00pm Sydney time, table F11.1, the
    # US dollar and ~18 other currencies plus the trade-weighted
    # index; "indications of market value", "should not be relied
    # upon for any regulatory or commercial purposes" (RBA). The
    # ATO has used RBA rates since 1 Jan 2020. RBA table 8 Dec 2026:
    # USD 0.6561, EUR 0.6040, GBP 0.5054, JPY 105.32, TWI 61.3.
    # RBA cash rate 4.85%, held 8 Dec 2026 after five hikes in 2026
    # (3.60% -> 4.85%), an 18-year high; unemployment and inflation
    # both 4.9%; next decision 9 Feb 2027.
    # Bank cost, Dec 2026: CommBank AUD/USD FX margin 2.5% (BER
    # benchmark of monitored rates, updated 9 Dec 2026: CommBank
    # 0.6421 vs mid-market 0.6585; 4.4% on average across the 35 AUD
    # corridors tracked); digital transfer fee waived for eligible
    # transfers. US$ 10,000 is AUD 15,206.81 gross.
    # a consumer FX transfer service USD->AUD 0.28% + $0.52 (a consumer FX transfer service business pricing, checked
    # Dec 2026); AUD->USD live quote 7 Dec 2026: 0.45% (FXSkipper).
    # 30-day AUD/USD range: 0.69234-0.65758 (exchange-rates.org
    # daily data, ~9 Nov-8 Dec 2026) = +5.28% to -0.00% around
    # 0.6576. The design rate sits at the 30-day low; AUD at its
    # 52-week low (0.65499 intraday, 7 Dec 2026; 52-week high
    # 0.72777, 5 May 2026); 1-month return -5.12%.
    # ================================================================
    print("\n== SATAUD design: mint 10,000 AUD at BTC/AUD 72,232.36 (Dec 2026) ==")
    AUD_USD_DEC2026 = 0.6576
    BTC_AUD = BTC_USD_DEC2026 / AUD_USD_DEC2026   # 72,232.36
    EUR_AUD_DEC2026 = EUR_USD / AUD_USD_DEC2026   # 1.64234
    USD_AUD_DEC2026 = 1 / AUD_USD_DEC2026         # 1.52068 AUD per USD
    MINT_AUD = 10_000.0
    print(f"BTC/USD {BTC_USD_DEC2026:,.0f} (live, 8 Dec 2026) | "
          f"AUD/USD {AUD_USD_DEC2026} (8 Dec 2026) | "
          f"BTC/AUD {BTC_AUD:,.2f} | EUR/AUD {EUR_AUD_DEC2026:.5f}")
    print(f"Each side locks {MINT_AUD/BTC_AUD:.6f} BTC, "
          f"total {2*MINT_AUD/BTC_AUD:.6f} BTC (20,000 AUD)\n")
    print("-- SATAUD vault settlement (WHITEPAPER.md section 3.9) --")
    # Exact scenario prices, never cent-rounded prices fed
    # back in: rounding first made the -50% hedge balance a
    # negative dust amount printed as -0.000000 BTC (B9).
    for move in (0.9, 1.1, 0.5, 2.0):
        show("settle", MINT_AUD, BTC_AUD, BTC_AUD * move,
             ccy="AUD")
    for move, hp_ret in [(0.9, -0.20), (1.1, 0.20),
                         (0.5, -1.00), (2.0, 2.00)]:
        p1 = BTC_AUD * move
        r = settle(MINT_AUD, BTC_AUD, p1)
        assert abs(r["user_ccy"] - MINT_AUD) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (AUD/USD 0.6576) --")
    bank_net_aud = 10_000 * USD_AUD_DEC2026 * (1 - 0.025)
    amm_net_aud = amm_swap(10_000, USD_AUD_DEC2026)[1]
    vault_net_aud = vault_swap(10_000, USD_AUD_DEC2026)[1]
    fxsvc_net_aud = (10_000 * (1 - 0.0028) - 0.52) * USD_AUD_DEC2026
    print(f"  Bank (CommBank 2.5% margin, fee waived): net {bank_net_aud:,.2f} AUD")
    print(f"  SFD AMM (0.05%):                        net {amm_net_aud:,.2f} AUD")
    print(f"  SFD vault (0.20%):                      net {vault_net_aud:,.2f} AUD")
    print(f"  a consumer FX transfer service (0.28% + $0.52):                   net {fxsvc_net_aud:,.2f} AUD")
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): +{amm_net_aud-bank_net_aud:,.2f} AUD "
          f"(about US$ {(amm_net_aud-bank_net_aud)*AUD_USD_DEC2026:,.2f})")
    assert abs(bank_net_aud - 14_826.64) < 0.01
    assert abs(amm_net_aud - 15_199.21) < 0.01
    assert abs(vault_net_aud - 15_176.41) < 0.01
    assert abs(fxsvc_net_aud - 15_163.44) < 0.01
    assert abs(amm_net_aud - bank_net_aud - 372.57) < 0.01

    print("\n-- EUR/AUD cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_AUD_DEC2026)
    print(f"  10,000 SATEUR -> SATAUD: gross {gross:,.2f} AUD | "
          f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} AUD")
    assert abs(EUR_AUD_DEC2026 - 1.64234) < 0.00001
    assert abs(net - 16_415.15) < 0.01

    print("\n-- AUD volatility vs the +-30% roll band --")
    print(f"  30-day AUD/USD range 0.65758-0.69234 = "
          f"{(0.65758/AUD_USD_DEC2026-1)*100:+.2f}% to "
          f"{(0.69234/AUD_USD_DEC2026-1)*100:+.2f}% around 0.6576")
    print("  The design rate sits at the 30-day low: the Aussie fell")
    print("  5% in a month — still single digits and far inside the")
    print("  +-30% roll trigger. The roll is driven by BTC, not by")
    print("  the Aussie. But note the context: the RBA held its cash")
    print("  rate at 4.85% on 8 Dec 2026, an 18-year high after five")
    print("  hikes in the year — and the currency still printed its")
    print("  low for the year. High rates did not hold it up.")
    assert abs(0.69234 / AUD_USD_DEC2026 - 1) < 0.30
    assert abs(0.65758 / AUD_USD_DEC2026 - 1) < 0.30

    print("\nSATAUD rows match WHITEPAPER.md section 3.9.")

    # ================================================================
    # SATCAD design (WHITEPAPER.md section 3.10, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 47,500 (8 Dec 2026: live price, same level as
    #   sections 3.7, 3.8 and 3.9)
    #   USD/CAD 1.4256 (8 Dec 2026: Bank of Canada daily exchange
    #   rate for that day; OANDA close 1.42528, day range
    #   1.42407-1.42809; Morningstar 5pm ET 1.4252)
    #   => BTC/CAD = 47,500 * 1.4256 = 67,716.00 (exact)
    #   => EUR/CAD cross = 1.08 * 1.4256 = 1.539648
    # BIS Triennial Apr 2025 (final tables, Jun 2026): CAD 5.8% of
    # turnover (~$552bn/day), down from 6.2% in 2022; eighth
    # most-traded currency, down from seventh — CHF (6.4%) overtook
    # it, the same demotion story as AUD in section 3.9; USD/CAD
    # 5.3%, ~$504bn/day, fifth most-traded pair.
    # BoC settlement fix: the Bank of Canada publishes a single
    # indicative daily exchange rate per currency each business day
    # by 16:30 ET — a daily average, the truncated mean of LSEG
    # indicative quotes collected every minute 8:00-16:00 ET
    # (noon and closing rates discontinued 1 May 2017; 26 currencies
    # at launch). The Bank states the rates are "indicative only
    # and are not meant as a benchmark for executing FX trades" —
    # stated plainly, same caveat pattern as BoE/RBA/SNB. A daily
    # average is a different animal from a point-in-time fix: it
    # cannot be pushed by a single print, but it is also not a
    # snapshot of any moment — the DLC fixes the amount owed on the
    # day's average, and a live quote moves the money. USD/CAD is
    # also a WMR trade currency, so the WMR 4pm London fix is the
    # natural second source for the oracle diversity review.
    # BoC policy rate 2.50% since the 25bp hike of 28 Oct 2026
    # (first hike since Jul 2023; prime 4.70%); next decision
    # 9 Dec 2026, a second hike to 2.75% widely expected (a commercial news-wire FX feed
    # poll 24 of 30 economists; OIS ~86%). BoC neutral range
    # 2.25-3.25%.
    # Bank cost, 8 Dec 2026: RBC published 1.3816 CAD per USD
    # (3.13% below the market rate that morning; five-bank
    # comparison: National Bank best 2.28%, Scotiabank worst 3.17%,
    # average 2.77%) + C$45 outgoing wire fee. US$ 10,000 is
    # C$ 14,256 gross.
    # a consumer FX transfer service USD->CAD 8 Dec 2026: C$ 1.4269 per US$ 1, fee US$ 35.28,
    # nets C$ 14,218.66 (0.29% all-in on the day's quote).
    # 30-day USD/CAD range: 1.41054-1.43848 (OANDA daily
    # candles, 9 Nov-8 Dec 2026) = -1.06% to +0.90% around 1.4256
    # — 1.96% of the design rate wide, the second-tightest
    # 30-day range width so far (the yen's 1.66% is tighter;
    # a range's width is not its largest one-sided distance). 52-week range 1.34818 (29 Jan 2026) to 1.43848
    # (22 Nov 2026): the design rate sits 0.90% below the year's
    # high — the loonie near its weakest in a year.
    # Oil note: crude is Canada's largest export; WTI closed near
    # US$ 81.28 on 8 Dec 2026 after four straight down days on
    # robust supply, and Western Canadian Select — what Canadian
    # producers actually receive — was US$ 59.09 on 7 Dec, a
    # US$ 22.50 discount to WTI.
    # ================================================================
    print("\n== SATCAD design: mint 10,000 CAD at BTC/CAD 67,716.00 (Dec 2026) ==")
    USD_CAD_DEC2026 = 1.4256
    BTC_CAD = BTC_USD_DEC2026 * USD_CAD_DEC2026   # 67,716.00
    EUR_CAD_DEC2026 = EUR_USD * USD_CAD_DEC2026   # 1.539648
    MINT_CAD = 10_000.0
    print(f"BTC/USD {BTC_USD_DEC2026:,.0f} (live, 8 Dec 2026) | "
          f"USD/CAD {USD_CAD_DEC2026} (BoC daily rate, 8 Dec 2026) | "
          f"BTC/CAD {BTC_CAD:,.2f} | EUR/CAD {EUR_CAD_DEC2026:.6f}")
    print(f"Each side locks {MINT_CAD/BTC_CAD:.6f} BTC, "
          f"total {2*MINT_CAD/BTC_CAD:.6f} BTC (20,000 CAD)\n")
    print("-- SATCAD vault settlement (WHITEPAPER.md section 3.10) --")
    for p1 in [60_944.40, 74_487.60, 33_858.00, 135_432.00]:
        show("settle", MINT_CAD, BTC_CAD, p1, ccy="CAD")
    for p1, hp_ret in [(60_944.40, -0.20), (74_487.60, 0.20),
                       (33_858.00, -1.00), (135_432.00, 2.00)]:
        r = settle(MINT_CAD, BTC_CAD, p1)
        assert abs(r["user_ccy"] - MINT_CAD) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (USD/CAD 1.4256) --")
    bank_net_cad = 10_000 * 1.3816 - 45
    amm_net_cad = amm_swap(10_000, USD_CAD_DEC2026)[1]
    vault_net_cad = vault_swap(10_000, USD_CAD_DEC2026)[1]
    fxsvc_net_cad = (10_000 - 35.28) * 1.4269
    print(f"  Bank (RBC 1.3816 + C$45 wire fee): net {bank_net_cad:,.2f} CAD")
    print(f"  SFD AMM (0.05%):                  net {amm_net_cad:,.2f} CAD")
    print(f"  SFD vault (0.20%):                net {vault_net_cad:,.2f} CAD")
    print(f"  a consumer FX transfer service (US$35.28 fee):              net {fxsvc_net_cad:,.2f} CAD")
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): +{amm_net_cad-bank_net_cad:,.2f} CAD "
          f"(about US$ {(amm_net_cad-bank_net_cad)/USD_CAD_DEC2026:,.2f})")
    assert abs(bank_net_cad - 13_771.00) < 0.01
    assert abs(amm_net_cad - 14_248.87) < 0.01
    assert abs(vault_net_cad - 14_227.50) < 0.01
    assert abs(fxsvc_net_cad - 14_218.66) < 0.01
    assert abs(amm_net_cad - bank_net_cad - 477.87) < 0.01

    print("\n-- EUR/CAD cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_CAD_DEC2026)
    print(f"  10,000 SATEUR -> SATCAD: gross {gross:,.2f} CAD | "
          f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} CAD")
    assert abs(EUR_CAD_DEC2026 - 1.539648) < 0.000001
    assert abs(net - 15_388.78) < 0.01

    print("\n-- CAD volatility vs the +-30% roll band --")
    print(f"  30-day USD/CAD range 1.41054-1.43848 = "
          f"{(1.41054/USD_CAD_DEC2026-1)*100:+.2f}% to "
          f"{(1.43848/USD_CAD_DEC2026-1)*100:+.2f}% around 1.4256")
    print("  The second-tightest 30-day range width so far (1.96%")
    print("  of the design rate, behind only the yen at 1.66%) — a")
    print("  month of loonie moves fits inside +-1.1%, far inside")
    print("  the +-30% roll trigger. The roll is")
    print("  driven by BTC, not by the loonie. But the rate sits")
    print("  0.90% below the 52-week high: the loonie is near its")
    print("  weakest in a year while its central bank is hiking.")
    assert abs(1.43848 / USD_CAD_DEC2026 - 1) < 0.30
    assert abs(1.41054 / USD_CAD_DEC2026 - 1) < 0.30

    print("\nSATCAD rows match WHITEPAPER.md section 3.10.")

    # ================================================================
    # SATNZD design (WHITEPAPER.md section 3.11, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 47,500 (8 Dec 2026: live price, same level as
    #   sections 3.7, 3.8, 3.9 and 3.10)
    #   NZD/USD 0.5401 (8 Dec 2026: Reserve Bank of New Zealand B1
    #   table — daily exchange rates and TWI, published each
    #   business day ~3pm NZ time; since 1 May 2015 the rates are
    #   the WM/LSEG 2:00pm fixes from NZFMA. The 9 Dec 2026 table
    #   (published after the design date) read 0.54205 — the kiwi
    #   rose 0.36% on the RBNZ hike.)
    #   => USD/NZD = 1 / 0.5401 = 1.851509
    #   => BTC/NZD = 47,500 / 0.5401 = 87,946.68
    #   => EUR/NZD cross = 1.08 / 0.5401 = 1.999630
    # BIS Triennial Apr 2025 (final tables, Jun 2026): NZD 1.5% of
    # turnover (~$147bn/day), down from 1.7% in 2022; fifteenth
    # most-traded currency — the smallest share of the nine
    # currencies designed so far, and the last of the G10 set in
    # this paper (only SEK and NOK remain undesigned). NZD/USD
    # 1.2%, ~$118.7bn/day, fourteenth most-traded pair (spot
    # $43.1bn/day).
    # RBNZ settlement fix: the B1 table is a central-bank reference
    # table with a published construction — the WM/LSEG 2pm fix —
    # but it is a daily market reading, not a regulated fixing with
    # a published manipulation-resistant construction like PTAX or
    # WMR; same caveat pattern as BoE/RBA/SNB. The fix is fixed
    # once published, which is what a DLC fixing needs. NZD/USD is
    # also a WMR trade currency, so the WMR 4pm London fix is the
    # natural second source for the oracle diversity review.
    # RBNZ OCR 2.75% on 8 Dec 2026; hiked 25bp to 3.00% on 9 Dec
    # (25 of 27 economists polled by a commercial news-wire FX feed expected it; consensus
    # decision after the 4-3 hold in October), with a projected peak
    # of ~3.50% in late 2027. CPI 3.7% in the Sep quarter, expected
    # 4.3% in the Dec quarter. TWI down ~5% since September;
    # NZD/USD down ~7.9% since the September MPS (RBNZ).
    # Bank cost, Dec 2026: ANZ Bank New Zealand — the country's
    # largest bank — IMT board. ANZ does not publish one standard
    # markup; its USD buying rate sat 1.67-1.71% below the RBNZ
    # official rate on the 9-10 Dec 2026 boards (buy 1.8139/1.8132
    # vs official 1.8448), modelled here at 1.7% below official,
    # digital IMT transfer fee NZ$0 (ANZ fees schedule effective
    # 1 Dec 2026). US$ 10,000 is NZ$ 18,515.09 gross.
    # a consumer FX transfer service USD->NZD 0.31% + US$ 7.34 (bank-account funding,
    # RemitFinder, checked Dec 2026), applied at the 8 Dec RBNZ
    # rate: fee US$ 38.34 on US$ 10,000.
    # 30-day NZD/USD range: 0.53611-0.56496 (OANDA daily
    # candles, 9 Nov-8 Dec 2026) = -0.74% to +4.60% around 0.5401.
    # 52-week range 0.53611 (3 Dec 2026) to 0.60927 (28 Jan 2026):
    # the design rate sits 0.74% above the year's low — the kiwi at
    # its weakest in a year. 1-month return -3.16%.
    # Dairy note: dairy is New Zealand's largest export — NZ$23.8bn
    # in 2024, 34% of merchandise exports, ~95% of milk production
    # exported (USDA FAS); Fonterra collects ~80% of the milk and
    # China takes ~35% of dairy export volume. The kiwi is the
    # classic dairy currency the way the loonie is a petrocurrency:
    # its terms of trade move with the milk price.
    # ================================================================
    print("\n== SATNZD design: mint 10,000 NZD at BTC/NZD 87,946.68 (Dec 2026) ==")
    NZD_USD_DEC2026 = 0.5401
    USD_NZD_DEC2026 = 1 / NZD_USD_DEC2026   # 1.851509
    BTC_NZD = BTC_USD_DEC2026 / NZD_USD_DEC2026   # 87,946.68
    EUR_NZD_DEC2026 = EUR_USD / NZD_USD_DEC2026   # 1.999630
    MINT_NZD = 10_000.0
    print(f"BTC/USD {BTC_USD_DEC2026:,.0f} (live, 8 Dec 2026) | "
          f"NZD/USD {NZD_USD_DEC2026} (RBNZ B1 table, 8 Dec 2026) | "
          f"BTC/NZD {BTC_NZD:,.2f} | EUR/NZD {EUR_NZD_DEC2026:.6f}")
    print(f"Each side locks {MINT_NZD/BTC_NZD:.6f} BTC, "
          f"total {2*MINT_NZD/BTC_NZD:.6f} BTC (20,000 NZD)\n")
    print("-- SATNZD vault settlement (WHITEPAPER.md section 3.11) --")
    for p1 in [79_152.01, 96_741.34, 43_973.34, 175_893.35]:
        show("settle", MINT_NZD, BTC_NZD, p1, ccy="NZD")
    for p1, hp_ret in [(79_152.01, -0.20), (96_741.34, 0.20),
                       (43_973.34, -1.00), (175_893.35, 2.00)]:
        r = settle(MINT_NZD, BTC_NZD, p1)
        assert abs(r["user_ccy"] - MINT_NZD) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (NZD/USD 0.5401) --")
    bank_net_nzd = 10_000 * USD_NZD_DEC2026 * (1 - 0.017)
    amm_net_nzd = amm_swap(10_000, USD_NZD_DEC2026)[1]
    vault_net_nzd = vault_swap(10_000, USD_NZD_DEC2026)[1]
    fxsvc_net_nzd = (10_000 - (10_000 * 0.0031 + 7.34)) * USD_NZD_DEC2026
    print(f"  Bank (ANZ 1.7% margin, NZ$0 digital fee): net {bank_net_nzd:,.2f} NZD")
    print(f"  SFD AMM (0.05%):                          net {amm_net_nzd:,.2f} NZD")
    print(f"  SFD vault (0.20%):                        net {vault_net_nzd:,.2f} NZD")
    print(f"  a consumer FX transfer service (0.31% + $7.34):                     net {fxsvc_net_nzd:,.2f} NZD")
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): +{amm_net_nzd-bank_net_nzd:,.2f} NZD "
          f"(about US$ {(amm_net_nzd-bank_net_nzd)/USD_NZD_DEC2026:,.2f})")
    assert abs(bank_net_nzd - 18_200.33) < 0.01
    assert abs(amm_net_nzd - 18_505.83) < 0.01
    assert abs(vault_net_nzd - 18_478.08) < 0.01
    assert abs(fxsvc_net_nzd - 18_444.10) < 0.01
    assert abs(amm_net_nzd - bank_net_nzd - 305.50) < 0.01

    print("\n-- EUR/NZD cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_NZD_DEC2026)
    print(f"  10,000 SATEUR -> SATNZD: gross {gross:,.2f} NZD | "
          f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} NZD")
    assert abs(EUR_NZD_DEC2026 - 1.999630) < 0.000001
    assert abs(net - 19_986.30) < 0.01

    print("\n-- NZD volatility vs the +-30% roll band --")
    print(f"  30-day NZD/USD range 0.53611-0.56496 = "
          f"{(0.53611/NZD_USD_DEC2026-1)*100:+.2f}% to "
          f"{(0.56496/NZD_USD_DEC2026-1)*100:+.2f}% around 0.5401")
    print("  The kiwi fell 3.16% in a month and sits 0.74% above its")
    print("  52-week low — near the weak end of its own year, though")
    print("  the franc and the Aussie sit nearer theirs. Still")
    print("  single digits and far")
    print("  inside the +-30% roll trigger. The roll is driven by")
    print("  BTC, not by the kiwi. But the kiwi carries its own")
    print("  honest note: it is the classic dairy currency — dairy")
    print("  is New Zealand's largest export, 34% of merchandise")
    print("  exports — and it is falling while its central bank")
    print("  hikes: the RBNZ held the OCR at 2.75% on 8 Dec 2026")
    print("  and hiked to 3.00% the next day, with more hikes")
    print("  signalled. High rates did not hold it up; the milk")
    print("  price and risk appetite did the moving.")
    assert abs(0.56496 / NZD_USD_DEC2026 - 1) < 0.30
    assert abs(0.53611 / NZD_USD_DEC2026 - 1) < 0.30

    print("\nSATNZD rows match WHITEPAPER.md section 3.11.")

    # ================================================================
    # SATSEK design (WHITEPAPER.md section 3.12, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 47,500 (8 Dec 2026: live price, same level as
    #   sections 3.7, 3.8, 3.9, 3.10 and 3.11)
    #   USD/SEK 10.3554 (8 Dec 2026: Sveriges Riksbank official
    #   rate — since 27 Nov 2023 the Riksbank publishes the ECB's
    #   rates, set in the daily concertation ~14:10 CET and
    #   converted to SEK, published every Swedish business day at
    #   16:15; mid-market, indicative only. USD/SEK is derived as
    #   EUR/SEK / EUR/USD, not quoted directly. OANDA
    #   close the same day 10.34646 — 0.09% from the fixing.)
    #   => BTC/SEK = 47,500 * 10.3554 = 491,881.50
    #   => EUR/SEK cross = 1.08 * 10.3554 = 11.183832
    # BIS Triennial Apr 2025 (final tables, Jun 2026): SEK 1.7% of
    # turnover (~$158bn/day), down from 2.2% in 2022 — the only
    # top-20 currency whose turnover FELL (-5.4%, $167bn -> $158bn)
    # while the market grew 27%; thirteenth most-traded currency.
    # USD/SEK 1.1%, ~$102bn/day. SEK completed nine of the ten
    # G10 currencies in this paper; section 3.13 (SATNOK) completes
    # the set.
    # Riksbank settlement fix: the Riksbank runs NO fixing of its
    # own — it republishes the ECB's 14:10 CET concertation,
    # converted to SEK. The honest nuance, stated plainly: the
    # rate is a mid-market reading set in Frankfurt, not a
    # transaction price and not a Riksbank-produced fixing; the
    # Riksbank itself says the rates are indicative only and
    # should not be used for transactional purposes. But it is
    # fixed once published at 16:15, which is what a DLC fixing
    # needs, and the construction is the most transparent of the
    # daily tables in this paper: a named time, a named procedure,
    # a named administrator. USD/SEK is also a WMR trade currency,
    # so the WMR 4pm London fix is the natural second source for
    # the oracle diversity review. Note the cross: the official
    # EUR/SEK on 8 Dec 2026 is 11.2315, implying EUR/USD 1.0846,
    # while this paper's design EUR/USD is 1.08 — so the paper's
    # EUR/SEK cross (11.183832) sits 0.42% below the official
    # table, the same convention as every previous cross (all
    # computed from the design EUR/USD 1.08).
    # Riksbank policy rate 2.00% on 8 Dec 2026; hiked 25bp on
    # 4 Nov 2026 (first hike in three years), next decision
    # 16 Dec 2026 — Governor Thedeen called a December hike
    # "quite unlikely"; CPIF 1.9% in November, near the 2% target.
    # Bank cost, Dec 2026: SEB (Skandinaviska Enskilda Banken) —
    # spot (avista) board for payments and transfers, captured
    # 8 Dec 2026 20:52 UTC: USD buy 10.2664, sell 10.4187, spread
    # 1.47%, official 10.35543. The customer sells USD, so the
    # bank buys at 10.2664 — 0.86% below official, the thinnest
    # bank margin in this paper (ANZ 1.7%, UBS 1.70%, CommBank
    # 2.5%, RBC 3.13%). No separate transfer fee is modelled:
    # the avista board rate carries the cost. US$ 10,000 is
    # kr 103,554.00 gross.
    # a consumer FX transfer service USD->SEK 0.30% + US$ 7.60 (bank-transfer funding;
    # two-point fit from Dec 2026 quotes via the a consumer FX transfer service Comparison
    # API: US$ 10.59 on US$ 1,000, US$ 15.07 on US$ 2,500,
    # US$ 22.55 on US$ 5,000 — the fit predicts US$ 15.10 at
    # US$ 2,500 and US$ 28.60 at US$ 7,000 vs quoted US$ 15.07
    # and US$ 28.54; rate at mid-market, 0.00% margin).
    # 30-day USD/SEK range: 9.76198-10.43792 (OANDA daily
    # candles, 9 Nov-8 Dec 2026) = -5.73% to +0.80% around
    # 10.3554 — 6.53% of the design rate wide, the second-widest
    # 30-day range width in the paper at the time (the real's
    # 7.71% is wider). 1-month return +4.73% for the pair
    # (USD/SEK up 4.73% = the krona itself down 4.52%, since a
    # currency is worth 1/(1+x) after its pair rises x); YTD +12.25%, 1-year +11.59%.
    # 52-week range 8.7385 (26 Jan 2026) to 10.43792 (3 Dec 2026):
    # the design rate sits 0.79% below the year's high — the
    # krona at its weakest in a year, +18.50% above its low.
    # History note: Sep 2023-Jan 2024 the Riksbank sold USD 8bn
    # + EUR 2bn against SEK (hedging ~a quarter of its SEK 430bn
    # FX reserves), maintained via FX swaps — officially risk
    # management, widely read as covert intervention; EUR/SEK had
    # peaked at 11.9872 on 18 Sep 2023, the krona's weakest level
    # on record, just short of 12. The krona is the classic industrial-
    # export currency (vehicles, machinery, telecom equipment),
    # and the Riksbank is the world's oldest central bank (1668).
    # ================================================================
    print("\n== SATSEK design: mint 10,000 SEK at BTC/SEK 491,881.50 (Dec 2026) ==")
    USD_SEK_DEC2026 = 10.3554
    BTC_SEK = BTC_USD_DEC2026 * USD_SEK_DEC2026   # 491,881.50
    EUR_SEK_DEC2026 = EUR_USD * USD_SEK_DEC2026   # 11.183832
    MINT_SEK = 10_000.0
    print(f"BTC/USD {BTC_USD_DEC2026:,.0f} (live, 8 Dec 2026) | "
          f"USD/SEK {USD_SEK_DEC2026} (Riksbank official, 8 Dec 2026) | "
          f"BTC/SEK {BTC_SEK:,.2f} | EUR/SEK {EUR_SEK_DEC2026:.6f}")
    print(f"Each side locks {MINT_SEK/BTC_SEK:.6f} BTC, "
          f"total {2*MINT_SEK/BTC_SEK:.6f} BTC (20,000 SEK)\n")
    print("-- SATSEK vault settlement (WHITEPAPER.md section 3.12) --")
    for p1 in [442_693.35, 541_069.65, 245_940.75, 983_763.00]:
        show("settle", MINT_SEK, BTC_SEK, p1, ccy="SEK")
    for p1, hp_ret in [(442_693.35, -0.20), (541_069.65, 0.20),
                       (245_940.75, -1.00), (983_763.00, 2.00)]:
        r = settle(MINT_SEK, BTC_SEK, p1)
        assert abs(r["user_ccy"] - MINT_SEK) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (USD/SEK 10.3554) --")
    bank_net_sek = 10_000 * 10.2664
    amm_net_sek = amm_swap(10_000, USD_SEK_DEC2026)[1]
    vault_net_sek = vault_swap(10_000, USD_SEK_DEC2026)[1]
    fxsvc_net_sek = (10_000 - (10_000 * 0.003 + 7.60)) * USD_SEK_DEC2026
    print(f"  Bank (SEB buy 10.2664, 0.86% below official): net {bank_net_sek:,.2f} SEK")
    print(f"  SFD AMM (0.05%):                          net {amm_net_sek:,.2f} SEK")
    print(f"  SFD vault (0.20%):                        net {vault_net_sek:,.2f} SEK")
    print(f"  a consumer FX transfer service (0.30% + $7.60):                     net {fxsvc_net_sek:,.2f} SEK")
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): +{amm_net_sek-bank_net_sek:,.2f} SEK "
          f"(about US$ {(amm_net_sek-bank_net_sek)/USD_SEK_DEC2026:,.2f})")
    assert abs(bank_net_sek - 102_664.00) < 0.01
    assert abs(amm_net_sek - 103_502.22) < 0.01
    assert abs(vault_net_sek - 103_347.00) < 0.01
    assert abs(fxsvc_net_sek - 103_164.64) < 0.01
    assert abs(amm_net_sek - bank_net_sek - 838.22) < 0.01

    print("\n-- EUR/SEK cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_SEK_DEC2026)
    print(f"  10,000 SATEUR -> SATSEK: gross {gross:,.2f} SEK | "
          f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} SEK")
    assert abs(EUR_SEK_DEC2026 - 11.183832) < 0.000001
    assert abs(net - 111_782.40) < 0.01

    print("\n-- SEK volatility vs the +-30% roll band --")
    print(f"  30-day USD/SEK range 9.76198-10.43792 = "
          f"{(9.76198/USD_SEK_DEC2026-1)*100:+.2f}% to "
          f"{(10.43792/USD_SEK_DEC2026-1)*100:+.2f}% around 10.3554")
    print("  The krona fell 4.52% in a month (USD/SEK up 4.73%) and")
    print("  sits 0.79% below its 52-week high — near its weakest")
    print("  level of the year, and the second-widest 30-day range")
    print("  width in the paper at the time (6.53% of the design")
    print("  rate, behind only the real at 7.71%). Still single")
    print("  digits and far inside the")
    print("  +-30% roll trigger. The roll is driven by BTC, not by")
    print("  the krona. But the krona carries its own honest note:")
    print("  it is the classic industrial-export currency — and it")
    print("  is falling while its central bank hikes: the Riksbank")
    print("  lifted its policy rate to 2.00% on 4 Nov 2026, its")
    print("  first hike in three years, and the krona still printed")
    print("  its weakest level of the year a month later. High rates")
    print("  did not hold it up; risk appetite and the dollar did")
    print("  the moving — the same story as the kiwi, the Aussie")
    print("  and the loonie, only with the third-thinnest bank margin in")
    print("  the paper: SEB's 0.86% is the third-cheapest bank in the")
    print("  paper, and the AMM still beats it by kr 838.22.")
    assert abs(10.43792 / USD_SEK_DEC2026 - 1) < 0.30
    assert abs(9.76198 / USD_SEK_DEC2026 - 1) < 0.30

    print("\nSATSEK rows match WHITEPAPER.md section 3.12.")

    # ================================================================
    # SATNOK design (WHITEPAPER.md section 3.13, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 47,500 (8 Dec 2026: live price, same level as
    #   sections 3.7, 3.8, 3.9, 3.10, 3.11 and 3.12)
    #   USD/NOK 9.8612 (8 Dec 2026: Norges Bank official table —
    #   daily middle rates for roughly 40 currencies, based on
    #   market rates observed around 14:15 CET, published each
    #   business day at approximately 16:00 CET; middle rates,
    #   indicative only, not binding on any bank. The table's USD
    #   figure equals the same day's ECB concertation EUR/NOK
    #   10.6955 divided by EUR/USD 1.0846 — the same derivation
    #   as SEK's USD rate. OANDA close the same day
    #   9.85134 — 0.10% from the fixing.)
    #   => BTC/NOK = 47,500 * 9.8612 = 468,407.00 (exact)
    #   => EUR/NOK cross = 1.08 * 9.8612 = 10.650096
    # BIS Triennial Apr 2025 (final tables, Jun 2026): NOK 1.3% of
    # turnover (~$127bn/day), down from 1.7% in 2022; sixteenth
    # most-traded currency — the smallest share of the ten G10
    # currencies, and the last of the G10 set designed. USD/NOK
    # 0.9%, ~$83bn/day, one of the twenty most-traded pairs.
    # Norges Bank's own BIS report: global NOK turnover ~USD 127bn
    # a day, roughly unchanged in dollars vs 2022 while the market
    # grew 27%; USD/NOK the most-traded pair (67% of NOK turnover),
    # EUR/NOK second (25%); spot USD 42bn/day (+17% vs 2022).
    # Norges Bank settlement fix: daily middle rates — the mid-point
    # between buying and selling rates in the interbank market at a
    # given time — published ~16:00 CET. The honest nuance, stated
    # plainly: the rates are "only intended to serve as an
    # indication, and are not binding on Norges Bank or other
    # banks"; the USD figure is arithmetically the ECB concertation
    # EUR/NOK / EUR/USD, the same derivation as SEK. But it is
    # fixed once published at ~16:00, which is what a DLC fixing
    # needs. USD/NOK is also a WMR trade currency, so the WMR 4pm
    # London fix is the natural second source for the oracle
    # diversity review. Note the cross: the official EUR/NOK on
    # 8 Dec 2026 is 10.6955, implying EUR/USD 1.0846, while this
    # paper's design EUR/USD is 1.08 — so the paper's EUR/NOK cross
    # (10.650096) sits 0.42% below the official table, the same
    # 0.42% gap as SEK, because both derive from the same implied
    # EUR/USD 1.0846; the same convention as every previous cross.
    # Norges Bank policy rate 4.50% on 8 Dec 2026; hiked 25bp on
    # 24 Sep 2026 (second hike of the cycle, after May 2026), held
    # 4 Nov 2026, next decision 17 Dec 2026. Headline CPI 3.5% in
    # October, core below 3%.
    # Bank cost, Dec 2026: DNB (Norway's largest bank) — transfer
    # (overførsel) rates, set once daily at 09:00; board 8 Dec 2026:
    # USD buy 9.8340, sell 9.9280, spread 0.95%, mid 9.8810
    # (+0.20% vs official). The customer sells USD, so the bank
    # buys at 9.8340 — 0.28% below official, the thinnest bank
    # margin in this paper (SEB 0.86% was thinnest). No separate
    # transfer fee is modelled: the board rate carries the cost
    # (same convention as SEK). US$ 10,000 is kr 98,612.00 gross.
    # a consumer FX transfer service USD->NOK 0.39% (single December 2026 quote: $27.10 on
    # $7,000 at the mid-market rate, bank-transfer funding,
    # moneytransfers.com 2 Dec 2026), applied at the 8 Dec Norges
    # Bank rate. The bank beats a consumer FX transfer service here — the first currency in
    # the paper where that happens — because DNB's 0.28% margin is
    # thinner than a consumer FX transfer service's 0.39% fee.
    # 30-day USD/NOK range: 9.38746-9.95737 (OANDA daily
    # candles, 9 Nov-8 Dec 2026) = -4.80% to +0.98% around 9.8612.
    # 1-month return +3.61% (USD/NOK up = krone down); YTD -2.33%,
    # 1-year -2.32%: down 3.6% in a month but still up
    # ~2.3% over the year. 52-week range 9.14688 (11 May 2026) to
    # 10.24306 (17 Dec 2025): the design rate sits 7.81% above the
    # year's low and 3.73% below its high — mid-range in its own
    # year, neither at a low like the kiwi nor at a high like the
    # krona.
    # Oil note: oil and gas were 22.7% of Norway's value added and
    # ~57% of its goods exports in 2025 (about NOK 1,000bn);
    # Norwegian gas supplied more than 30% of EU and UK gas
    # consumption in 2025, Europe's largest gas supplier. Brent
    # $98.28/bbl on 1 Dec 2026 (EIA daily spot, +53% year-on-year).
    # The Government Pension Fund Global was worth NOK 22,014bn at
    # 30 Sep 2026 (~$2.2 trillion), the world's largest sovereign
    # wealth fund, owning ~1.5% of all listed shares; the fiscal
    # rule lets the budget spend ~3% of it a year (2.8% in the 2026
    # budget).
    # ================================================================
    print("\n== SATNOK design: mint 10,000 NOK at BTC/NOK 468,407.00 (Dec 2026) ==")
    USD_NOK_DEC2026 = 9.8612
    BTC_NOK = BTC_USD_DEC2026 * USD_NOK_DEC2026   # 468,407.00
    EUR_NOK_DEC2026 = EUR_USD * USD_NOK_DEC2026   # 10.650096
    MINT_NOK = 10_000.0
    print(f"BTC/USD {BTC_USD_DEC2026:,.0f} (live, 8 Dec 2026) | "
          f"USD/NOK {USD_NOK_DEC2026} (Norges Bank official, 8 Dec 2026) | "
          f"BTC/NOK {BTC_NOK:,.2f} | EUR/NOK {EUR_NOK_DEC2026:.6f}")
    print(f"Each side locks {MINT_NOK/BTC_NOK:.6f} BTC, "
          f"total {2*MINT_NOK/BTC_NOK:.6f} BTC (20,000 NOK)\n")
    print("-- SATNOK vault settlement (WHITEPAPER.md section 3.13) --")
    for p1 in [421_566.30, 515_247.70, 234_203.50, 936_814.00]:
        show("settle", MINT_NOK, BTC_NOK, p1, ccy="NOK")
    for p1, hp_ret in [(421_566.30, -0.20), (515_247.70, 0.20),
                       (234_203.50, -1.00), (936_814.00, 2.00)]:
        r = settle(MINT_NOK, BTC_NOK, p1)
        assert abs(r["user_ccy"] - MINT_NOK) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (USD/NOK 9.8612) --")
    bank_net_nok = 10_000 * 9.8340
    amm_net_nok = amm_swap(10_000, USD_NOK_DEC2026)[1]
    vault_net_nok = vault_swap(10_000, USD_NOK_DEC2026)[1]
    fxsvc_net_nok = (10_000 * (1 - 27.10 / 7_000)) * USD_NOK_DEC2026
    print(f"  Bank (DNB buy 9.8340, 0.28% below official): net {bank_net_nok:,.2f} NOK")
    print(f"  SFD AMM (0.05%):                          net {amm_net_nok:,.2f} NOK")
    print(f"  SFD vault (0.20%):                        net {vault_net_nok:,.2f} NOK")
    print(f"  a consumer FX transfer service (0.39%):                             net {fxsvc_net_nok:,.2f} NOK")
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): +{amm_net_nok-bank_net_nok:,.2f} NOK "
          f"(about US$ {(amm_net_nok-bank_net_nok)/USD_NOK_DEC2026:,.2f})")
    assert abs(bank_net_nok - 98_340.00) < 0.01
    assert abs(amm_net_nok - 98_562.69) < 0.01
    assert abs(vault_net_nok - 98_414.87) < 0.01
    assert abs(fxsvc_net_nok - 98_230.23) < 0.01
    assert abs(amm_net_nok - bank_net_nok - 222.69) < 0.01

    print("\n-- EUR/NOK cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_NOK_DEC2026)
    print(f"  10,000 SATEUR -> SATNOK: gross {gross:,.2f} NOK | "
          f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} NOK")
    assert abs(EUR_NOK_DEC2026 - 10.650096) < 0.000001
    assert abs(net - 106_447.71) < 0.01

    print("\n-- NOK volatility vs the +-30% roll band --")
    print(f"  30-day USD/NOK range 9.38746-9.95737 = "
          f"{(9.38746/USD_NOK_DEC2026-1)*100:+.2f}% to "
          f"{(9.95737/USD_NOK_DEC2026-1)*100:+.2f}% around 9.8612")
    print("  The krone fell 3.48% in a month (USD/NOK up 3.61%) and")
    print("  sits mid-range in")
    print("  its own year — 7.81% above the 52-week low, 3.73% below")
    print("  the high — neither at a low like the kiwi nor at a high")
    print("  like the krona. Still single digits and far inside the")
    print("  +-30% roll trigger. The roll is driven by BTC, not by")
    print("  the krone. But the krone carries its own honest note:")
    print("  it is the classic petrocurrency — oil and gas were 57%")
    print("  of Norway's goods exports in 2025 — and it is falling")
    print("  while its central bank hikes and oil sits near $98 a")
    print("  barrel. High rates and high oil did not hold it up;")
    print("  risk appetite and the dollar did the moving — the same")
    print("  story as the kiwi, the Aussie, the loonie and the")
    print("  krona, only with the thinnest bank margin in the paper")
    print("  and the smallest saving: DNB's 0.28% is the cheapest")
    print("  bank in the paper, and the AMM still beats it by")
    print("  kr 222.69 — and beats a consumer FX transfer service by kr 332.46.")
    assert abs(9.95737 / USD_NOK_DEC2026 - 1) < 0.30
    assert abs(9.38746 / USD_NOK_DEC2026 - 1) < 0.30

    print("\nSATNOK rows match WHITEPAPER.md section 3.13.")

    # SATMXN design (WHITEPAPER.md section 3.14, December 2026)
    # Researched, dated rates — NOT live quotes:
    #   BTC/USD 49,342.13 (9 Dec 2026: venue A BTC/USDT
    #   daily close — the first section priced at the day's close
    #   rather than a round live level; BTC up 3.88% from the
    #   US$ 47,500 level used in sections 3.7-3.13, after a
    #   US$ 46,830.64-49,499.00 day. Live at writing ~US$ 50,200.)
    #   USD/MXN 19.7590 (9 Dec 2026: Banxico FIX determined 9 Dec
    #   2026 — average of wholesale market quotes for operations
    #   payable in 48 hours, announced from 12:00 Mexico City time,
    #   published in the Diario Oficial the next banking day,
    #   settles USD-denominated obligations payable in Mexico the
    #   day after that publication; Circular 3/2012, Title III,
    #   Chapter V; SIE series SF43718. The FIX that settled
    #   obligations on 9 Dec was 19.8195, determined 7 Dec; the FIX
    #   determined 9 Dec settles obligations on 11 Dec. Cross-checks
    #   the same day: OANDA close 19.8117 (+0.27% above the
    #   FIX), ECB reference 19.7963, Banxico closing rate 19.7740.)
    #   => BTC/MXN = 49,342.13 * 19.7590 = 974,951.15 (exact to the cent)
    #   => EUR/MXN cross = 1.08 * 19.7590 = 21.33972
    # BIS Triennial Apr 2025 (Banxico release, 30 Sep 2025): MXN
    # 1.6% of turnover (~$153bn/day, net-net table 1.55% / $147bn),
    # up from 16th / 1.5% / $114bn in 2022 (+35%); fourteenth
    # most-traded currency, most-traded Latin American currency,
    # third among emerging markets after CNY and INR. USD/MXN 1.5%,
    # ~$140bn/day; 82% of turnover outside Mexico; local turnover
    # ~$28bn/day.
    # Banxico FIX as settlement fix: the strongest legal fix in the
    # paper — it actually settles dollar obligations in Mexico by
    # law (Circular 3/2012), unlike the BoE/SNB/RBA tables, which
    # disclaim commercial reliance — but also the slowest: the FIX
    # that settles obligations on day T was determined on T-2, so a
    # vault settling "on the FIX" settles on a price determined two
    # days earlier. The oracle design must pick: accept the T-2 FIX,
    # or use the close-of-day rate (cierre de jornada, methodology
    # changed 1 Nov 2021, published ~14:10) as the same-day
    # complement. Noted for Phase 1, not decided here. USD/MXN is
    # also a WMR trade currency, so the WMR 4pm London fix is the
    # natural second source for the oracle diversity review.
    # Banxico policy rate 6.25% (cut 25bp on 5 Nov 2026; next
    # decision 17 Dec 2026); the Fed hiked 25bp on 9 Dec 2026, the
    # day of this design. Banxico's November survey median end-2026
    # forecast was 18.93, raised from 18.39 — forecasters were
    # already behind the move.
    # Bank cost, Dec 2026: BBVA Mexico (Mexico's largest bank) —
    # branch-counter (ventanilla) board, 9 Dec 2026, read 15:37:
    # USD buy 18.9100, sell 20.0600, spread 5.90%. The customer
    # sells USD, so the bank buys at 18.9100 — 4.30% below the FIX,
    # the widest bank margin in this paper (RBC's 3.13% was widest).
    # Other banks' buys on 7 Dec (El Imparcial): Banamex 19.22,
    # BBVA 18.86, Banorte 18.65, Banco Azteca 18.50 — BBVA's 18.91
    # sits mid-range, not cherry-picked; even the best buy (Banamex
    # 19.22) was 3.49% below the FIX determined that day (19.9158).
    # No separate transfer fee is modelled: the board rate carries
    # the cost (same convention as SEK/NOK). US$ 10,000 is
    # Mex$ 197,590.00 gross.
    # a consumer FX transfer service USD->MXN 0.68% (Glide True Cost index, live quote
    # 21 Nov 2026: $67.57 on $10,000 at the mid-market rate),
    # applied at the 9 Dec FIX. Unlike NOK, the bank does NOT beat
    # a consumer FX transfer service here — the fintech wins over the bank by a wide margin,
    # and SFD beats both.
    # 30-day USD/MXN range: daily closes 18.4197-19.8515 (daily candles
    # OANDA daily candles, 9 Nov-9 Dec 2026) = -6.78% to +0.47%
    # around 19.7590 — 7.25% of the design rate wide, the
    # second-widest 30-day range width in the paper (the real's
    # 7.71% is wider). 1-month return +6.4% for the pair
    # (USD/MXN up 6.4% = the peso itself down 6.0%); 6 months +13.71%, 1 year +9.07%, YTD +10.02%
    #. 52-week range 16.85701 (3 Sep 2026) to 19.9656
    # (7 Dec 2026): the design rate sits 17.22% above the year's
    # low and 1.03% below its high — priced near the top of its
    # own year, near but not at the weakest peso print of the year.
    # ================================================================
    print("\n== SATMXN design: mint 10,000 MXN at BTC/MXN 974,951.15 (Dec 2026) ==")
    BTC_USD_DEC09_2026 = 49_342.13
    USD_MXN_DEC2026 = 19.7590
    BTC_MXN = BTC_USD_DEC09_2026 * USD_MXN_DEC2026   # 974,951.15
    EUR_MXN_DEC2026 = EUR_USD * USD_MXN_DEC2026   # 21.33972
    MINT_MXN = 10_000.0
    print(f"BTC/USD {BTC_USD_DEC09_2026:,.2f} (close, 9 Dec 2026) | "
          f"USD/MXN {USD_MXN_DEC2026} (Banxico FIX determined 9 Dec 2026) | "
          f"BTC/MXN {BTC_MXN:,.2f} | EUR/MXN {EUR_MXN_DEC2026:.5f}")
    print(f"Each side locks {MINT_MXN/BTC_MXN:.6f} BTC, "
          f"total {2*MINT_MXN/BTC_MXN:.6f} BTC (20,000 MXN)\n")
    print("-- SATMXN vault settlement (WHITEPAPER.md section 3.14) --")
    # Exact scenario prices, never cent-rounded prices fed
    # back in (B9): the exact half of BTC/MXN is 487,475.573335,
    # which prints 487,475.57 and leaves the hedge provider
    # exactly zero; the old 487,475.58 was the half of the
    # already-rounded price and left a positive dust balance.
    for move in (0.9, 1.1, 0.5, 2.0):
        show("settle", MINT_MXN, BTC_MXN, BTC_MXN * move, ccy="MXN")
    for move, hp_ret in [(0.9, -0.20), (1.1, 0.20),
                         (0.5, -1.00), (2.0, 2.00)]:
        p1 = BTC_MXN * move
        r = settle(MINT_MXN, BTC_MXN, p1)
        assert abs(r["user_ccy"] - MINT_MXN) < 0.01, r
        assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Cost comparison at the December 2026 rate (USD/MXN 19.7590) --")
    bank_net_mxn = 10_000 * 18.9100
    amm_net_mxn = amm_swap(10_000, USD_MXN_DEC2026)[1]
    vault_net_mxn = vault_swap(10_000, USD_MXN_DEC2026)[1]
    fxsvc_net_mxn = (10_000 * (1 - 67.57 / 10_000)) * USD_MXN_DEC2026
    print(f"  Bank (BBVA buy 18.9100, 4.30% below FIX): net {bank_net_mxn:,.2f} MXN")
    print(f"  SFD AMM (0.05%):                          net {amm_net_mxn:,.2f} MXN")
    print(f"  SFD vault (0.20%):                        net {vault_net_mxn:,.2f} MXN")
    print(f"  a consumer FX transfer service (0.68%):                             net {fxsvc_net_mxn:,.2f} MXN")
    print(f"  Fee/spread difference, AMM vs bank, before tax (model, no live AMM/liquidity): +{amm_net_mxn-bank_net_mxn:,.2f} MXN "
          f"(about US$ {(amm_net_mxn-bank_net_mxn)/USD_MXN_DEC2026:,.2f})")
    assert abs(bank_net_mxn - 189_100.00) < 0.01
    assert abs(amm_net_mxn - 197_491.21) < 0.01
    assert abs(vault_net_mxn - 197_195.02) < 0.01
    assert abs(fxsvc_net_mxn - 196_254.88) < 0.01
    assert abs(amm_net_mxn - bank_net_mxn - 8_391.21) < 0.01

    print("\n-- EUR/MXN cross at December 2026 rates --")
    gross, net = amm_swap(10_000, EUR_MXN_DEC2026)
    print(f"  10,000 SATEUR -> SATMXN: gross {gross:,.2f} MXN | "
          f"fee {gross*AMM_FEE:,.2f} | net {net:,.2f} MXN")
    assert abs(EUR_MXN_DEC2026 - 21.33972) < 0.000001
    assert abs(net - 213_290.50) < 0.01

    print("\n-- MXN volatility vs the +-30% roll band --")
    print(f"  30-day USD/MXN range 18.4197-19.8515 = "
          f"{(18.4197/USD_MXN_DEC2026-1)*100:+.2f}% to "
          f"{(19.8515/USD_MXN_DEC2026-1)*100:+.2f}% around 19.7590")
    print("  The peso fell 6.0% in a month (USD/MXN up 6.4%) and")
    print("  sits near the top of its own year —")
    print("  17.22% above the 52-week low, 1.03% below")
    print("  the high — near the weakest peso print of the year,")
    print("  not the weakest itself, and the second-widest 30-day")
    print("  range width in the paper (7.25% of the design rate,")
    print("  behind only the real at 7.71%). Still single digits")
    print("  and far")
    print("  inside the +-30% roll trigger. The roll is driven by")
    print("  BTC, not by the peso. But the peso carries its own")
    print("  honest note: it is falling while its central bank cuts")
    print("  and the Fed hikes — Banxico cut to 6.25% on 5 November")
    print("  while the Fed hiked 25bp on 9 December, the day of this")
    print("  design — the mirror image of the krone and the krona,")
    print("  which fell while their central banks hiked. Cutting")
    print("  into a hiking Fed did not hold it up either; the dollar")
    print("  did the moving — the same story, only with the widest")
    print("  bank margin in the paper and the second-largest saving")
    print("  in dollars: BBVA's 4.30% is the widest bank margin in")
    print("  the paper, and the AMM still beats it by")
    # From the exact nets, not the difference of the rounded
    # ones: 1,236.32063 rounds to 1,236.32 (B9).
    print(f"  Mex$ {amm_net_mxn-bank_net_mxn:,.2f} — and beats a consumer FX transfer service "
          f"by Mex$ {amm_net_mxn-fxsvc_net_mxn:,.2f}.")
    assert abs(19.8515 / USD_MXN_DEC2026 - 1) < 0.30
    assert abs(18.4197 / USD_MXN_DEC2026 - 1) < 0.30

    print("\nSATMXN rows match WHITEPAPER.md section 3.14.")

    # ================================================================
    # Phase 1 prototype on Signet (PHASE1_PLAN.md WP2/WP5/WP6)
    # Prototype scale: mint US$ 100 SATUSD and EUR 100 SATEUR at the
    # design rates of WHITEPAPER.md section 3.3 (BTC/USD 90,000,
    # EUR/USD 1.08, BTC/EUR 83,333.33). The payout math is linear in
    # the mint size, so the prototype proves the same rows as the
    # canonical EUR 10,000 vault at a scale a Signet faucet can fund.
    # ================================================================
    import math

    MINT_PROTO_USD = 100.0
    MINT_PROTO_EUR = 100.0
    FEE_BUDGET_BTC = 0.0001  # 10,000 sats per wallet for all prototype txs

    print("\n== Phase 1 prototype vaults: US$ 100 SATUSD + EUR 100 SATEUR ==")
    usd_side = MINT_PROTO_USD / BTC_USD
    eur_side = MINT_PROTO_EUR / BTC_EUR
    print(f"  SATUSD: each side locks {usd_side:.8f} BTC, "
          f"total {2 * usd_side:.8f} BTC")
    print(f"  SATEUR: each side locks {eur_side:.8f} BTC, "
          f"total {2 * eur_side:.8f} BTC")
    assert abs(usd_side - 0.00111111) < 1e-8
    assert abs(2 * usd_side - 0.00222222) < 1e-8
    assert abs(eur_side - 0.0012) < 1e-8
    assert abs(2 * eur_side - 0.0024) < 1e-8

    print("-- Prototype settlement rows (same percentages as section 3.3) --")
    for label, mint, p0, ccy in [
        ("SATUSD", MINT_PROTO_USD, BTC_USD, "USD"),
        ("SATEUR", MINT_PROTO_EUR, BTC_EUR, "EUR"),
    ]:
        for move, hp_ret in [(-0.10, -0.20), (0.10, 0.20),
                             (-0.50, -1.00), (1.00, 2.00)]:
            r = show(label, mint, p0, p0 * (1 + move), ccy)
            assert abs(r["user_ccy"] - mint) < 0.01, r
            assert abs(r["hp_return"] - hp_ret) < 0.001, r

    print("\n-- Manual roll at -30% (SATEUR, early-roll trigger) --")
    p1_roll = BTC_EUR * 0.70
    r_roll = show("roll", MINT_PROTO_EUR, BTC_EUR, p1_roll)
    new_side = MINT_PROTO_EUR / p1_roll
    top_up = new_side - r_roll["hp_btc"]
    print(f"  New vault at P {p1_roll:,.2f}: each side locks "
          f"{new_side:.8f} BTC; HP tops up {top_up:.8f} BTC "
          f"(its {r_roll['hp_btc']:.8f} BTC from the old vault is not enough)")
    assert abs(r_roll["user_ccy"] - MINT_PROTO_EUR) < 0.01, r_roll
    assert abs(r_roll["hp_return"] - (-0.60)) < 0.001, r_roll
    assert abs(new_side - 0.00171429) < 1e-8
    assert abs(top_up - 0.00102857) < 1e-8

    print("\n-- Prototype funding (faucet math) --")
    per_wallet = usd_side + eur_side
    both_vaults = 2 * per_wallet
    per_wallet_fees = per_wallet + FEE_BUDGET_BTC
    req_10k = math.ceil(per_wallet_fees / 0.0001)
    req_1k = math.ceil(per_wallet_fees / 0.00001)
    req_staking_candidate = math.ceil(per_wallet_fees / 0.00102)
    print(f"  Per wallet: {per_wallet:.8f} BTC collateral "
          f"(+ {FEE_BUDGET_BTC:.8f} fee budget = {per_wallet_fees:.8f} BTC)")
    print(f"  Both vaults, both sides: {both_vaults:.8f} BTC")
    print(f"  Faucet requests per wallet: {req_10k} at 10,000 sats, "
          f"{req_1k} at 1,000 sats, {req_staking_candidate} at 0.00102 sBTC (a staking-protocol candidate)")
    assert abs(per_wallet - 0.00231111) < 1e-8
    assert abs(both_vaults - 0.00462222) < 1e-8
    assert abs(per_wallet_fees - 0.00241111) < 1e-8
    assert req_10k == 25
    assert req_1k == 242
    assert req_staking_candidate == 3

    print("\n-- Cross-rate check (SATEUR/SATUSD must equal EUR/USD) --")
    cross = BTC_USD / BTC_EUR
    print(f"  (BTC/USD) / (BTC/EUR) = {cross:.6f} vs oracle EUR/USD {EUR_USD}")
    assert abs(cross - EUR_USD) < 1e-9

    print("\n-- Scale invariance (US$ 10 / EUR 10 fallback scale) --")
    for move in (-0.10, 0.10, -0.50, 1.00):
        p1 = BTC_EUR * (1 + move)
        r_small = settle(10.0, BTC_EUR, p1)
        r_proto = settle(MINT_PROTO_EUR, BTC_EUR, p1)
        assert abs(r_small["hp_return"] - r_proto["hp_return"]) < 1e-9
        assert abs(r_small["user_ccy"] - 10.0) < 0.01
    small_wallet = 10.0 / BTC_USD + 10.0 / BTC_EUR
    print(f"  US$ 10 / EUR 10 per wallet: {small_wallet:.8f} BTC collateral, "
          f"{math.ceil((small_wallet + FEE_BUDGET_BTC) / 0.0001)} requests "
          f"at 10,000 sats")
    assert abs(small_wallet - 0.00023111) < 1e-8
    assert math.ceil((small_wallet + FEE_BUDGET_BTC) / 0.0001) == 4

    print("\nPrototype rows match PHASE1_PLAN.md WP2 (SATUSD + SATEUR, "
          "single oracle, manual roll).")

    # ================================================================
    # AMM re-centring cadence (DECISIONS.md section 11)
    # The council's measurement behind the decided cadence,
    # reproduced: the decided policy (soft trigger 25 bps at
    # the genesis 50 bps half-width, hard override 37.5 bps,
    # 24 h maximum centre age, 30 min minimum interval)
    # against two alternatives (trigger 15 or 50 bps, 4 h
    # maximum age, no hard override or minimum interval).
    # Assumptions, labelled: geometric Brownian motion, no
    # jumps, no weekend gaps, no booking latency, 5-minute
    # steps over 30 days, annualised volatility 5/8/15%,
    # one fixed seed shared by every run (common random
    # numbers, so policies face the same shocks; the vols
    # scale them). The fees-vs-cost guard and the breaker
    # rule are not simulated -- no fee/volume or breaker
    # model is invented here. Deviation is sampled each step
    # after the policy judges, so a step that re-centres
    # samples 0. GBM without jumps understates real FX gaps:
    # that is what the hard override and breaker rule are
    # for, and section 11 retests against testnet data.
    # ================================================================
    print("\n== AMM re-centring cadence (DECISIONS.md section 11) ==")
    print("  GBM, no jumps, 5-min steps, 30 days, seed 20261216; "
          "deviation sampled after judging")
    print(f"  {'vol':>5} {'policy':<22} {'recentres/day':>13} "
          f"{'mean dev bp':>11} {'% time >25bp':>12}")
    cadence = {}
    for vol in (0.05, 0.08, 0.15):
        for label, kwargs in (
                ("decided 25bp/24h",
                 dict(trigger_bps=25.0, max_age_hours=24,
                      hard_bps=37.5, min_interval_minutes=30)),
                ("alt 15bp/4h",
                 dict(trigger_bps=15.0, max_age_hours=4)),
                ("alt 50bp/4h",
                 dict(trigger_bps=50.0, max_age_hours=4))):
            per_day, mean_dev, pct_over = recentre_run(vol, **kwargs)
            cadence[(vol, label)] = (per_day, mean_dev, pct_over)
            print(f"  {vol * 100:4.0f}% {label:<22} {per_day:13.1f} "
                  f"{mean_dev:11.1f} {pct_over:11.2f}%")
    # The decided trigger keeps the centre inside 25 bps
    # essentially always (the 30 min minimum interval can
    # let a fast move sit past 25 bps for a step or two),
    # without the 6/day floor a 4 h maximum age imposes.
    for vol in (0.05, 0.08, 0.15):
        assert cadence[(vol, "decided 25bp/24h")][2] < 0.1
        assert cadence[(vol, "alt 50bp/4h")][0] >= 5.99
    assert cadence[(0.05, "decided 25bp/24h")][0] < 6.0
    assert cadence[(0.08, "decided 25bp/24h")][0] < 6.0
    # At 15% vol the 15 bp trigger pays the keeper far more
    # often for a small mean-deviation gain, and the 50 bp
    # trigger leaves the centre past 25 bps a large share
    # of the time despite re-centring at the 4 h floor.
    assert cadence[(0.15, "decided 25bp/24h")][0] \
        < cadence[(0.15, "alt 15bp/4h")][0]
    assert cadence[(0.15, "alt 50bp/4h")][2] > 10.0
    assert cadence[(0.15, "decided 25bp/24h")][1] \
        < cadence[(0.15, "alt 50bp/4h")][1]
    print("  Decided cadence: centre held at the 25 bp trigger "
          "without the 4 h max-age floor of 6 recentres/day.")

    # ================================================================
    # In-kind insurance balance: wrong-way arithmetic
    # (DECISIONS.md section 12)
    # The pool pays its insurance slice in kind -- cents of
    # the insured currency's own token. Measured scenario:
    # supply EUR 10,000,000 (1,000,000,000 cents), target
    # 500 bps, sats fund worth 300 bps, in-kind face
    # 200 bps. Counting face declares the target met;
    # under a depeg of the same currency the in-kind value
    # falls with the insured asset. All figures are exact
    # integer bps of supply; conversion rows price the
    # in-kind face at BTC EUR 100,000 (10,000,000 cents).
    # ================================================================
    print("\n== In-kind insurance balance (DECISIONS.md "
          "section 12) ==")
    ik_supply = 1_000_000_000
    ik_fund_bps = 300
    ik_face_bps = 200
    print(f"  supply {ik_supply:,} cents, sats fund "
          f"{ik_fund_bps} bps, in-kind face {ik_face_bps} "
          f"bps, face sum {ik_fund_bps + ik_face_bps} bps, "
          f"50% haircut sum "
          f"{ik_fund_bps + ik_face_bps // 2} bps, target "
          "500 bps")
    print(f"  {'depeg':>6} {'true cov':>9} "
          f"{'face over':>10} {'haircut over':>13} "
          f"{'assets/shortfall':>17}")
    ik_true = {}
    for depeg in (5, 10, 25, 50, 90):
        ik_real_bps = ik_face_bps * (100 - depeg) // 100
        ik_true[depeg] = ik_fund_bps + ik_real_bps
        ik_shortfall_bps = depeg * 100
        print(f"  {depeg:5d}% {ik_true[depeg]:8d}b "
              f"{ik_fund_bps + ik_face_bps - ik_true[depeg]:9d}b "
              f"{ik_fund_bps + ik_face_bps // 2 - ik_true[depeg]:12d}b "
              f"{100.0 * ik_true[depeg] / ik_shortfall_bps:16.1f}%")
    # Hand-computed: real in-kind 190/180/150/100/20 bps.
    assert ik_true == {5: 490, 10: 480, 25: 450, 50: 400,
                       90: 320}
    # Converting at face during a depeg extracts the
    # depegged part from collateral: excess bps of supply
    # is face_bps * depeg / 100.
    ik_excess = {d: ik_face_bps * d // 100
                 for d in (10, 25, 50)}
    print(f"  conversion-at-face excess extracted, bps of "
          f"supply: {ik_excess}")
    assert ik_excess == {10: 20, 25: 50, 50: 100}
    # A caller price understated by 10/25% credits
    # 1/0.9 - 1 and 1/0.75 - 1 more sats.
    ik_price_gain = [round((1.0 / (1.0 - e) - 1.0) * 100, 2)
                     for e in (0.10, 0.25)]
    print(f"  caller price -10%/-25%: sats credited "
          f"+{ik_price_gain[0]:.2f}%/+{ik_price_gain[1]:.2f}%")
    assert ik_price_gain == [11.11, 33.33]
    # Counting face toward the target can stop sats
    # accumulation 200 bps early: years skipped at
    # insurance inflows of 5/10/20/50 bps of supply/yr.
    ik_years = [ik_face_bps / inflow
                for inflow in (5, 10, 20, 50)]
    print(f"  years of sats accumulation skipped by "
          f"counting face at inflow 5/10/20/50 bps/yr: "
          f"{ik_years}")
    assert ik_years == [40.0, 20.0, 10.0, 4.0]
    print("  Decided (section 12): in-kind counts zero "
          "toward coverage/target, no conversion; spent "
          "only in kind in the same currency.")

    # ================================================================
    # Unallocated-half LP attribution: snapshot vs
    # accumulator (DECISIONS.md section 13)
    # The LP slice of the unallocated mint/redeem half
    # is 80% of 5 bp = 4 bp of mint/redeem notional.
    # Section 8 scenario: pool TVL US$ 1,000,000, mint
    # plus redeem flow US$ 20,000,000/yr (10x supply
    # each way), so the slice is US$ 8,000/yr = 0.80%
    # APR on TVL, on top of 2.00% swap-fee LP APR:
    # 2.80% total if attributed, 2.00% realized if it
    # stays collective until a rollup. All figures are
    # exact dollars/bps from those inputs; the asserts
    # are hand-computed literals, not the prototype
    # accumulator's formula.
    # ================================================================
    print("\n== Unallocated-half LP attribution "
          "(DECISIONS.md section 13) ==")
    ua_tvl = 1_000_000
    ua_flow = 20_000_000
    ua_slice_bps = 4
    ua_slice = ua_flow * ua_slice_bps // 10_000
    ua_apr_bps = ua_slice * 10_000 // ua_tvl
    print(f"  TVL ${ua_tvl:,}, mint+redeem flow "
          f"${ua_flow:,}/yr, LP slice {ua_slice_bps} bp "
          f"= ${ua_slice:,}/yr = {ua_apr_bps} bp APR; "
          f"swap LP APR 200 bp, total "
          f"{200 + ua_apr_bps} bp attributed vs 200 bp "
          "collective-until-rollup")
    assert (ua_slice, ua_apr_bps) == (8_000, 80)
    # Snapshot-at-claim: a flash deposit of 9x the pool
    # just before the claim snapshot holds 9/10 of the
    # shares and captures 90% of the accumulated slice;
    # the incumbents who carried the pool all year
    # split the remaining 10%, and an LP who exited
    # before the snapshot gets 0.
    ua_flash = 9 * ua_tvl
    ua_flash_capture = ua_slice * ua_flash // (ua_tvl
                                               + ua_flash)
    ua_incumbent = ua_slice - ua_flash_capture
    print(f"  snapshot claim: flash ${ua_flash:,} "
          f"(9x pool) captures ${ua_flash_capture:,} "
          f"(90%) of the ${ua_slice:,} accumulated; "
          f"incumbents ${ua_incumbent:,}, exited LP $0")
    assert (ua_flash_capture, ua_incumbent) == (7_200, 800)
    # Fee-per-share accumulator at the event (decided):
    # the same flash deposit after the flow accrued is
    # charged reward debt at the current index, so its
    # claimable from the past is exactly 0 and the
    # incumbents keep the whole accumulated slice; it
    # earns only flow while its capital is actually in.
    ua_flash_past = 0
    print(f"  accumulator: late/flash deposit claimable "
          f"from past flow ${ua_flash_past}, incumbents "
          f"keep ${ua_slice:,}; no snapshot to capture")
    assert ua_flash_past == 0
    # Wash mint/redeem cannot farm the slice: a round
    # trip pays 10 bp mint + 10 bp redeem = 20 bp of
    # notional, and recaptures at most the 4 bp LP
    # slice of each leg = 8 bp, and that only as the
    # sole LP (share s recaptures 8s bp). Net is
    # negative before stability and other costs.
    ua_wash_notional = 1_000_000
    ua_wash_fees = ua_wash_notional * 20 // 10_000
    ua_wash_recapture_max = ua_wash_notional * 8 // 10_000
    ua_wash_net = ua_wash_recapture_max - ua_wash_fees
    print(f"  wash round trip ${ua_wash_notional:,}: "
          f"fees 20 bp = ${ua_wash_fees:,}, max LP "
          f"recapture 8 bp = ${ua_wash_recapture_max:,} "
          f"(sole LP), net ${ua_wash_net:,}")
    assert (ua_wash_fees, ua_wash_recapture_max,
            ua_wash_net) == (2_000, 800, -1_200)
    print("  Decided (section 13): fee-per-share "
          "accumulator in sats at the mint/redeem event; "
          "snapshot-at-claim and collective-until-rollup "
          "rejected.")

    # ================================================================
    # Re-centring keeper pay: LP-funded bucket
    # (DECISIONS.md section 14)
    # Council base scenario, corrected 2026-12-17 (B9
    # independent validation; DECISIONS.md section 14
    # amendment): pool TVL US$ 1,000,000, gross SWAP fees
    # US$ 25,000/yr (2.50% of TVL at 50x volume, section 8),
    # so the 80/20 split of that stack gives LP US$ 20,000
    # (2.00% APR) and insurance US$ 5,000. The old
    # US$ 35,000 was both fee stacks -- swap plus the
    # US$ 10,000 unallocated mint/redeem half -- but the
    # decided carve is taken at swap accrual from the LP
    # slice of swap fees only, so it never had that base.
    # The carve stays 5% of the LP slice = 4% of swap fees
    # = US$ 1,000/yr into a pre-funded bucket; swap LP net
    # US$ 19,000 = 1.90% APR (2.70% with the 0.80%
    # unallocated-half LP slice of section 13, which the
    # carve does not touch), the fund's 2.17-year target
    # timeline (section 8, all income stacks) unchanged,
    # protocol slice still 0. The parameter was NOT raised
    # to restore the mistaken dollar figure: no measured
    # keeper cost exists, the US$ 1 scenario is still
    # covered, and section 14's reopening gate (bucket
    # empty in over 10% of hard/breaker events) is where a
    # measured cost would raise it. Re-centrings come from
    # the cadence run printed above, one run only: 888/yr
    # at 8% vol (73 events in 30 days, annualised; the old
    # 949 was the separate council run's 2.6/day), so the
    # bucket accrues about US$ 1.13 per re-centring against
    # a US$ 2.00 bounty cap, excess staying as breaker
    # reserve. Keeper cost scenarios US$ 0.10/1/5 per
    # re-centring cost US$ 88.80/888/4,440 a year: the first
    # two are covered by the bucket (the US$ 1 scenario by
    # US$ 112, a thinner margin than the old figures
    # claimed), the third is 17.8% of all swap fees and no
    # slice pays it (it would be 88.8% of the swap insurance
    # slice; even the US$ 1 scenario is 17.8% of that slice,
    # wrong-way money delaying the fund target). At 15% vol
    # the same cadence run re-centres 234 times in 30 days
    # = 2,847/yr and the bucket, fees held fixed, is about
    # US$ 0.35 per re-centring -- frequency is vol-driven,
    # not TVL-driven, so at US$ 10k TVL (fees scaling with
    # TVL: US$ 250/yr, bucket US$ 10/yr) no fee formula pays
    # and LP self-service is the fallback. All figures are
    # exact dollars from those inputs; the asserts are
    # hand-computed literals.
    # ================================================================
    print("\n== Re-centring keeper pay "
          "(DECISIONS.md section 14) ==")
    kp_tvl = 1_000_000
    kp_fees = kp_tvl * 250 // 10_000   # 2.50% of TVL, swap only
    kp_lp = kp_fees * 80 // 100
    kp_insurance = kp_fees - kp_lp
    kp_bucket = kp_lp * 5 // 100
    kp_lp_net = kp_lp - kp_bucket
    # One run only: annualise the cadence table printed
    # above (events per day x 365), never a count carried
    # in from the separate council run.
    kp_recentres = round(
        cadence[(0.08, "decided 25bp/24h")][0] * 365)
    kp_per_recentre = kp_bucket / kp_recentres
    print(f"  TVL ${kp_tvl:,}, swap fees ${kp_fees:,}/yr: "
          f"LP slice ${kp_lp:,} ({kp_lp * 100 / kp_tvl:.2f}% APR), "
          f"insurance ${kp_insurance:,}, protocol $0")
    print(f"  carve 5% of LP slice = 4% of fees = "
          f"bucket ${kp_bucket:,}/yr; LP net ${kp_lp_net:,} "
          f"= {kp_lp_net * 100 / kp_tvl:.2f}% APR; "
          f"insurance timeline unchanged 2.17y")
    print(f"  recentres {kp_recentres}/yr at 8% vol: "
          f"bucket ${kp_per_recentre:.2f}/recentre, "
          f"bounty cap $2.00, excess stays as breaker "
          f"reserve")
    assert (kp_lp, kp_insurance, kp_bucket, kp_lp_net) == \
        (20_000, 5_000, 1_000, 19_000)
    assert kp_recentres == 888
    assert round(kp_per_recentre, 2) == 1.13
    assert kp_bucket * 100 // kp_fees == 4
    kp_costs = {}
    for cost in (0.10, 1.00, 5.00):
        annual = cost * kp_recentres
        kp_costs[cost] = round(annual, 2)
        print(f"  keeper cost ${cost:.2f}/recentre = "
              f"${annual:,.2f}/yr: "
              f"{'covered' if annual <= kp_bucket else 'NOT covered'} "
              f"by bucket ${kp_bucket:,}; "
              f"{annual / kp_fees * 100:.1f}% of swap fees, "
              f"{annual / kp_insurance * 100:.1f}% of the "
              f"insurance slice")
    assert kp_costs == {0.10: 88.80, 1.00: 888.0,
                        5.00: 4_440.0}
    assert kp_bucket - kp_costs[1.00] == 112.0
    assert round(kp_costs[5.00] / kp_fees * 100, 1) == 17.8
    assert round(kp_costs[1.00] / kp_insurance * 100, 1) == 17.8
    assert round(kp_costs[5.00] / kp_insurance * 100, 1) == 88.8
    # 15% vol: the same run's own count, annualised the
    # same way (234 events in 30 days), never the 8% count
    # scaled by a ratio from another run.
    kp_recentres_15 = round(
        cadence[(0.15, "decided 25bp/24h")][0] * 365)
    kp_per_15 = kp_bucket / kp_recentres_15
    print(f"  15% vol: {kp_recentres_15:,}/yr recentres, "
          f"bucket ${kp_per_15:.2f}/recentre")
    assert kp_recentres_15 == 2_847
    assert round(kp_per_15, 2) == 0.35
    # Launch scale: fees scale with TVL, frequency does
    # not. US$ 10k TVL at the same fee rate is US$ 250
    # fees and a US$ 10 bucket against 888 re-centrings.
    kp_small_fees = kp_fees * 10_000 // kp_tvl
    kp_small_bucket = kp_small_fees * 4 // 100
    print(f"  US$ 10k TVL: fees ${kp_small_fees}/yr, "
          f"bucket ${kp_small_bucket}/yr for "
          f"{kp_recentres} recentres -- no fee formula "
          f"pays; LP self-service fallback")
    assert (kp_small_fees, kp_small_bucket) == (250, 10)
    print("  Decided (section 14): LP pays via the "
          "pre-funded bucket; insurance slice, protocol "
          "reopen and unpaid cross-subsidy rejected.")

    # ================================================================
    # Insurance-claim trigger: cadence and pay
    # (DECISIONS.md section 16)
    # The pool's insurance slice (20% of swap fees) is
    # claimed in kind, caller receiving nothing. Council
    # base scenario as section 14: TVL US$ 1,000,000,
    # swap fees US$ 25,000/yr scaling with TVL (swap stack
    # only, B9 correction), insurance slice US$ 5,000/yr. Accrual speed by TVL, days for
    # the slice to reach the decided 10,000 quote-cent
    # (US$ 100) claim threshold, claims/yr at that
    # threshold, and the 30-day age-backstop accrual.
    # Delay cost is zero in coverage terms: in-kind cents
    # count zero toward coverage/target and are never
    # converted (section 12), and the outstanding amount
    # is disclosed by insurance_claimable; the only cost
    # is draw_in_kind availability, covered by claiming
    # on demand (permissionless, never breaker-gated).
    # Pay scenarios price a dedicated trigger at
    # US$ 0.10/1.00 per claim under daily, per-recentring
    # (888/yr) and threshold (50/yr at base) cadences
    # against the insurance slice and the section 14
    # keeper bucket (US$ 1,000/yr at base). Spam: after
    # the first cent, each further cent of insurance
    # allocation needs 5 cents of cumulative swap fees
    # (allocation = fee - floor(80% of fee): 1 cent at
    # fee 1, 2 cents at fee 6), about US$ 100 of swap
    # notional at the 5 bp fee, and zero-outstanding
    # claims refuse whole journaling nothing. A composed
    # claim journals at most 5 entries (pool, bound
    # mirror, composed, up to 2 in-kind credits), so the
    # honest threshold cadence at base is 250 entries/yr.
    # All figures are exact from those inputs; the
    # asserts are hand-computed literals.
    # ================================================================
    print("\n== Insurance-claim trigger "
          "(DECISIONS.md section 16) ==")
    ic_rows = {}
    for ic_tvl in (10_000, 250_000, 1_000_000, 10_000_000):
        ic_fees = kp_fees * ic_tvl // kp_tvl
        ic_insurance = ic_fees * 20 // 100
        ic_per_day = ic_insurance / 365
        ic_days_to_threshold = 100 / ic_per_day
        ic_claims_per_year = ic_insurance / 100
        ic_30d = ic_insurance * 30 / 365
        ic_rows[ic_tvl] = (
            ic_fees, ic_insurance, round(ic_per_day, 2),
            round(ic_days_to_threshold, 2),
            ic_claims_per_year, round(ic_30d, 2))
        print(f"  TVL ${ic_tvl:,}: fees ${ic_fees:,}/yr, "
              f"insurance ${ic_insurance:,}/yr = "
              f"${ic_per_day:.2f}/day; US$100 threshold in "
              f"{ic_days_to_threshold:.2f} days "
              f"({ic_claims_per_year:.1f} claims/yr); "
              f"30-day accrual ${ic_30d:.2f}")
    assert ic_rows == {
        10_000: (250, 50, 0.14, 730.0, 0.5, 4.11),
        250_000: (6_250, 1_250, 3.42, 29.2, 12.5, 102.74),
        1_000_000: (25_000, 5_000, 13.7, 7.3, 50.0,
                    410.96),
        10_000_000: (250_000, 50_000, 136.99, 0.73, 500.0,
                     4_109.59)}
    ic_pay = {}
    for ic_cadence, ic_n in (("daily", 365),
                             ("per recentre", kp_recentres),
                             ("threshold", kp_insurance // 100)):
        for ic_cost in (0.10, 1.00):
            ic_annual = ic_n * ic_cost
            ic_pay[(ic_cadence, ic_cost)] = round(ic_annual, 2)
            print(f"  pay {ic_cadence} ({ic_n}/yr) at "
                  f"${ic_cost:.2f}/claim = "
                  f"${ic_annual:,.2f}/yr = "
                  f"{ic_annual / kp_insurance * 100:.2f}% of the "
                  f"insurance slice, "
                  f"{ic_annual / kp_bucket * 100:.2f}% of the "
                  "keeper bucket")
    assert ic_pay == {("daily", 0.10): 36.50,
                      ("daily", 1.00): 365.00,
                      ("per recentre", 0.10): 88.80,
                      ("per recentre", 1.00): 888.00,
                      ("threshold", 0.10): 5.00,
                      ("threshold", 1.00): 50.00}
    assert round(ic_pay[("threshold", 1.00)] / kp_insurance * 100,
                 2) == 1.00
    assert round(ic_pay[("threshold", 1.00)] / kp_bucket * 100,
                 2) == 5.00
    # Small pool: the 30-day age sweep is 12 claims/yr
    # against a US$ 50 slice and a US$ 10 bucket -- at
    # US$ 1 a claim the sweep alone would exceed the whole
    # bucket, which is why the cadence is policy, stretchable,
    # and the duty unpaid (delay costs no coverage).
    ic_small = {cost: round(12 * cost, 2)
                for cost in (0.10, 1.00)}
    print(f"  US$ 10k TVL monthly age sweep: "
          f"${ic_small[0.10]:.2f}/yr at $0.10/claim "
          f"({ic_small[0.10] / 50 * 100:.1f}% of slice, "
          f"{ic_small[0.10] / 10 * 100:.1f}% of bucket); "
          f"${ic_small[1.00]:.2f}/yr at $1.00 "
          f"({ic_small[1.00] / 50 * 100:.1f}% of slice, "
          f"{ic_small[1.00] / 10 * 100:.1f}% of bucket) "
          "-- policy cadence, stretchable, delay is free")
    assert ic_small == {0.10: 1.20, 1.00: 12.00}
    assert round(ic_small[1.00] / 10 * 100, 1) == 120.0
    # Spam cost and honest journal growth.
    ic_alloc = {fee: fee - fee * 80 // 100
                for fee in (1, 5, 6, 10, 11)}
    print(f"  insurance allocation at cumulative fee "
          f"1/5/6/10/11 cents: "
          f"{[ic_alloc[f] for f in (1, 5, 6, 10, 11)]} "
          "-- each cent after the first needs 5 cents of "
          "fees, about $100 notional at 5 bp; zero claims "
          "refuse journaling nothing")
    assert ic_alloc == {1: 1, 5: 1, 6: 2, 10: 2, 11: 3}
    ic_entries = (kp_insurance // 100) * 5
    print(f"  honest cadence journal growth at base: "
          f"{kp_insurance // 100} claims x at most 5 entries = {ic_entries} "
          "entries/yr")
    assert ic_entries == 250
    print("  Decided (section 16): permissionless, "
          "unpaid, duty piggybacks on the re-centring "
          "keeper; due at US$100 claimable value or "
          "30-day-old accrual; no enforcement gate, "
          "breaker never gates.")

    # ================================================================
    # Attributed-claim authorization/cadence/pay
    # (DECISIONS.md section 17)
    # Five whole-bucket claims whose caller receives
    # nothing: executing-keeper roll remainder,
    # hedge-provider stability remainder, unallocated-LP
    # per holder, re-centring keeper bounty, and
    # unallocated insurance into the fund. Section 8 base
    # scenario: US$ 1M TVL. Roll keeper: the keeper
    # remainder is 0.5 bp of rolled collateral (section
    # 5: 1 bp roll fee, floor half to the fund); weekly
    # rolls (52/yr) on US$ 1M accrue US$ 2,600/yr. Hedge
    # provider: 80% of the 3% stability fee on US$ 1M is
    # US$ 24,000/yr in total, lumpy at redeem; a 10%
    # share is US$ 2,400/yr. Re-centring keeper bucket:
    # US$ 1,000/yr (section 14, swap stack only). Unallocated half: mint
    # plus redeem flow US$ 20M/yr (section 13), LP slice
    # 4 bp = US$ 8,000/yr, insurance slice 1 bp =
    # US$ 2,000/yr. Days for each to reach the decided
    # US$ 50-scale threshold (100,000 sats = 0.001 BTC =
    # US$ 47.50 at the paper's US$ 47,500 level, US$ 90
    # at the US$ 90,000 design base; 5,000 quote cents
    # for the re-centring keeper), monthly amounts for
    # the professional claimants, and the small-holder
    # arithmetic behind the 365-day unallocated-LP
    # reminder. A US$ 0.10-1.00 claim cost is 0.2-2% of
    # US$ 50. All figures are exact from those inputs;
    # the asserts are hand-computed literals.
    # ================================================================
    print("\n== Attributed-claim authorization/cadence "
          "(DECISIONS.md section 17) ==")
    ac_tvl = 1_000_000
    # 0.5 bp = 5/100,000 of collateral, 52 rolls/yr.
    ac_roll_keeper = ac_tvl * 5 * 52 // 100_000
    # 80% of 3% stability on TVL, in total and a 10% share.
    ac_hp_total = ac_tvl * 3 * 80 // 10_000
    ac_hp_10 = ac_hp_total // 10
    ac_recentre_bucket = kp_bucket
    ac_unalloc_lp = 8_000
    ac_unalloc_insurance = 2_000
    assert (ac_roll_keeper, ac_hp_total, ac_hp_10) == \
        (2_600, 24_000, 2_400)
    from decimal import Decimal, ROUND_HALF_UP
    ac_rows = {}
    for ac_name, ac_annual in (
            ("roll keeper (weekly rolls)", ac_roll_keeper),
            ("hedge provider, 10% share", ac_hp_10),
            ("re-centring keeper bucket",
             ac_recentre_bucket),
            ("unallocated LP, 10% holder",
             ac_unalloc_lp // 10),
            ("unallocated LP, 1% holder",
             ac_unalloc_lp // 100),
            ("unallocated LP, 0.1% holder",
             ac_unalloc_lp // 1_000),
            ("unallocated insurance into fund",
             ac_unalloc_insurance)):
        ac_days_to_50 = 50 * 365 / ac_annual
        ac_monthly = ac_annual / 12
        # Half-up to cents/days-hundredths, as quoted in
        # DECISIONS.md section 17 (228.125 days is
        # 228.13, not banker's 228.12).
        ac_rows[ac_name] = (
            ac_annual,
            float(Decimal(ac_days_to_50).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)),
            float(Decimal(ac_monthly).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)))
        print(f"  {ac_name}: ${ac_annual:,}/yr, "
              f"US$50 in {ac_rows[ac_name][1]:.2f} days, "
              f"${ac_rows[ac_name][2]:,.2f}/month")
    assert ac_rows == {
        "roll keeper (weekly rolls)":
            (2_600, 7.02, 216.67),
        "hedge provider, 10% share":
            (2_400, 7.60, 200.00),
        "re-centring keeper bucket":
            (1_000, 18.25, 83.33),
        "unallocated LP, 10% holder":
            (800, 22.81, 66.67),
        "unallocated LP, 1% holder":
            (80, 228.13, 6.67),
        "unallocated LP, 0.1% holder":
            (8, 2_281.25, 0.67),
        "unallocated insurance into fund":
            (2_000, 9.13, 166.67)}
    # Threshold value: 100,000 sats = 0.001 BTC.
    ac_threshold_usd = {47_500: 47.50, 90_000: 90.00}
    for ac_btc, ac_usd in ac_threshold_usd.items():
        print(f"  100,000 sats at BTC ${ac_btc:,} = "
              f"${100_000 / 100_000_000 * ac_btc:,.2f}")
        assert 100_000 / 100_000_000 * ac_btc == ac_usd
    # Claim cost against the US$ 50 scale and against a
    # monthly professional claim.
    print("  claim cost $0.10-1.00 is "
          f"{0.10 / 50 * 100:.1f}-{1.00 / 50 * 100:.1f}% "
          "of $50; $1.00 monthly is "
          f"{12 / ac_roll_keeper * 100:.2f}% of the roll "
          "keeper's year, "
          f"{12 / ac_hp_10 * 100:.2f}% of the 10% hedge "
          "provider's, "
          f"{12 / ac_recentre_bucket * 100:.2f}% of the "
          "re-centring bucket")
    assert round(12 / ac_roll_keeper * 100, 2) == 0.46
    assert round(12 / ac_hp_10 * 100, 2) == 0.50
    assert round(12 / ac_recentre_bucket * 100, 2) == 1.20
    # Small holder: forcing the 0.1% holder (US$ 8/yr)
    # to claim monthly burns a US$ 1 claim against a
    # US$ 0.67 monthly accrual; even yearly it is 12.5%.
    ac_small_year = ac_unalloc_lp // 1_000
    print(f"  0.1% unallocated-LP holder: "
          f"${ac_small_year}/yr, a $1 claim is "
          f"{1 / ac_small_year * 100:.1f}% of a year's "
          "accrual -- 365-day reminder, not monthly")
    assert ac_small_year == 8
    assert 1 / ac_small_year * 100 == 12.5
    # Unallocated insurance: US$ 50 every 9.13 days is
    # 40 claims/yr; the 30-day accrual is US$ 164.38 and
    # the unpaid piggyback costs US$ 4-40/yr at
    # US$ 0.10-1.00 a claim, against the US$ 1,000
    # re-centring bucket the keeper already earns.
    ac_ins_claims = ac_unalloc_insurance // 50
    ac_ins_30d = ac_unalloc_insurance * 30 / 365
    print(f"  unallocated insurance: {ac_ins_claims} "
          f"claims/yr at $50, 30-day accrual "
          f"${ac_ins_30d:,.2f}; piggyback cost "
          f"${ac_ins_claims * 0.10:,.2f}-"
          f"${ac_ins_claims * 1.00:,.2f}/yr against the "
          f"${ac_recentre_bucket:,} bucket")
    assert ac_ins_claims == 40
    assert round(ac_ins_30d, 2) == 164.38
    assert (ac_ins_claims * 0.10,
            ac_ins_claims * 1.00) == (4.00, 40.00)
    print("  Decided (section 17): permissionless, "
          "unpaid, whole-bucket trigger; authentication "
          "binds identity to payout destination on the "
          "rollup, not the trigger; advisory cadence due "
          "at 100,000 sats / 5,000 quote cents or 30 days "
          "(365-day unallocated-LP reminder); no "
          "enforcement gate.")

    # ================================================================
    # Per-holder haircut allocation (DECISIONS.md section 18,
    # council 2026-12-16, 3-0; tie-break hash over
    # lexicographic 2-1). One draw's uncovered sats allocated
    # pro-rata over the event-time holder snapshot,
    # reporting only. Measured: floor leaves a residual of
    # up to holder_count - 1 sats unallocated and splitting
    # escapes it; ceiling over-allocates by up to
    # holder_count - 1, regressive on dust; largest-remainder
    # sums exactly with every holder within < 1 sat of exact.
    # All figures are exact from those inputs; the asserts
    # are hand-computed literals.
    # ================================================================
    print("\n== Per-holder haircut allocation "
          "(DECISIONS.md section 18) ==")
    # 100,000 holders of 1,000 cents, supply 100,000,000,
    # uncovered 500 sats: exact share 0.005 sats each.
    hc_holders = 100_000
    hc_balance = 1_000
    hc_supply = hc_holders * hc_balance
    hc_uncovered = 500
    hc_floor_total = sum(
        hc_uncovered * hc_balance // hc_supply
        for _ in range(hc_holders))
    hc_ceiling_total = sum(
        -(-hc_uncovered * hc_balance // hc_supply)
        for _ in range(hc_holders))
    # Largest-remainder: floors are all 0, residual is the
    # whole 500, so 500 holders get 1 sat and 99,500 get 0.
    hc_residual = hc_uncovered - hc_floor_total
    hc_lr_total = hc_floor_total + hc_residual
    print(f"  U=500 sats over {hc_holders:,} holders of "
          f"{hc_balance:,} cents (supply {hc_supply:,}): "
          f"floor allocates {hc_floor_total}, ceiling "
          f"allocates {hc_ceiling_total:,} "
          f"({hc_ceiling_total // hc_uncovered}x), "
          f"largest-remainder allocates {hc_lr_total} "
          f"exactly (residual {hc_residual} < "
          f"{hc_holders:,} holders)")
    assert hc_supply == 100_000_000
    assert (hc_floor_total, hc_ceiling_total,
            hc_lr_total) == (0, 100_000, 500)
    assert hc_ceiling_total // hc_uncovered == 200
    # Base vector: U = 100,003, supply 100,000,000. Exact
    # shares: whale 50,001.5, mid 30,000.9, small
    # 20,000.499997, tiny 0.100003. Floors sum to 100,001;
    # the 2 residual sats go to the largest remainders
    # (mid, then whale just ahead of small).
    hc_snapshot = {"whale": 50_000_000, "mid": 30_000_000,
                   "small": 19_999_900, "tiny": 100}
    hc_base_uncovered = 100_003
    hc_floors = {h: hc_base_uncovered * b // hc_supply
                 for h, b in hc_snapshot.items()}
    hc_remainders = {h: hc_base_uncovered * b % hc_supply
                     for h, b in hc_snapshot.items()}
    hc_base_residual = hc_base_uncovered - sum(
        hc_floors.values())
    print(f"  base vector U=100,003: floors {hc_floors} "
          f"sum {sum(hc_floors.values()):,}, residual "
          f"{hc_base_residual} to largest remainders "
          f"{hc_remainders} -> whale 50,002 / mid 30,001 / "
          f"small 20,000 / tiny 0")
    assert hc_floors == {"whale": 50_001, "mid": 30_000,
                         "small": 20_000, "tiny": 0}
    assert hc_remainders == {"whale": 50_000_000,
                             "mid": 90_000_000,
                             "small": 49_999_700,
                             "tiny": 10_000_300}
    assert hc_base_residual == 2
    assert 50_002 + 30_001 + 20_000 + 0 == hc_base_uncovered
    # Sybil floor escape at a haircut rate of 0.01 sat/cent
    # (1 sat per 100 cents): one 100,000-cent holder's exact
    # share is 1,000 sats; split into 10,000 holders of 10
    # cents, each exact share is 0.1 sat and floors to 0.
    hc_whole_exact = 100_000 // 100
    hc_split_floor_total = 10_000 * (10 // 100)
    print(f"  Sybil floor escape at 0.01 sat/cent: one "
          f"100,000-cent holder exact {hc_whole_exact:,} "
          f"sats; split 10,000 x 10 cents, each exact 0.1 "
          f"sat, floor total {hc_split_floor_total} -- "
          "floor-only allocation is escaped by splitting; "
          "largest-remainder keeps the exact sum in aggregate, "
          "but splitting can still shift sats between holders "
          "(each identity within one sat of exact, so the shift "
          "grows with the identities used) -- reporting only, "
          "never a debit, is what bounds the harm")
    assert (hc_whole_exact, hc_split_floor_total) == (1_000, 0)
    print("  Decided (section 18): largest-remainder "
          "exact-sum over the event-time snapshot, ties by "
          "larger balance then draw_seq-seeded hash, "
          "reporting only -- no debit, no journal entry; "
          "draw authorization decided in section 19.")

    # ================================================================
    # Draw / draw_in_kind authorization and proof (DECISIONS.md
    # section 19, council 2026-12-16): the journaled gap event
    # authorizes, never a person; caller supplies only the
    # obligation reference; stability_unpaid is not drawable;
    # 50 bps holder first-loss deductible; escrow destination;
    # in-kind only on the uncovered residual at attested p1.
    # Asserts are hand-computed literals.
    # ================================================================
    print("\n== Draw authorization and proof "
          "(DECISIONS.md section 19) ==")
    # Council vector: mint 1,000,000 cents, P0 10,000,000,
    # total collateral 20,000,000 sats, p1 4,000,000 (0.4x):
    # owed 25,000,000, deductible 125,000, shortfall
    # 4,875,000. A fund at the 5% target holds 5% of owed
    # = 1,250,000 sats at p1, so covered 1,250,000 and
    # uncovered 3,625,000; the in-kind residual obligation
    # is floor(3,625,000 * 4,000,000 / 10^8) = 145,000 cents.
    gd_owed = 25_000_000
    gd_deductible = 125_000
    gd_shortfall = gd_owed - 20_000_000 - gd_deductible
    gd_fund_at_target = 1_250_000
    gd_uncovered = gd_shortfall - gd_fund_at_target
    gd_in_kind_cents = gd_uncovered * 4_000_000 // 100_000_000
    print(f"  council vector: owed {gd_owed:,} deductible "
          f"{gd_deductible:,} shortfall {gd_shortfall:,}; "
          f"5%-target fund covers {gd_fund_at_target:,}, "
          f"uncovered {gd_uncovered:,}, in-kind residual "
          f"obligation {gd_in_kind_cents:,} cents")
    assert (gd_shortfall, gd_uncovered, gd_in_kind_cents) == \
        (4_875_000, 3_625_000, 145_000)
    # Why stability_unpaid is not drawable: at the 8% ceiling
    # on EUR 10M supply the stability fee is EUR 800,000/yr
    # and the hedge-provider 80% share EUR 640,000/yr, which
    # would drain a EUR 500,000 (5% target) fund in under a
    # year -- and 20% of it is due to the fund itself.
    gd_hp_share_eur = 10_000_000 * 8 // 100 * 80 // 100
    print(f"  stability_unpaid drain: HP share at 8% on "
          f"EUR 10M is EUR {gd_hp_share_eur:,}/yr vs a "
          f"EUR 500,000 target fund -- under one year")
    assert gd_hp_share_eur == 640_000
    assert gd_hp_share_eur > 500_000
    # Coverage measurement, EUR 10M supply, EUR 500,000 fund
    # (5% target), whole supply gap-settling at ratio r of
    # P0: collateral is worth 2r of face, so the
    # pre-deductible shortfall is (1 - 2r) of face. The
    # 50 bps deductible is 0.5% of face = EUR 50,000.
    # Pre-deductible: -52.5% shortfall 500,000 (fund exactly
    # covers), -55% 1,000,000 (haircut 500,000 = 5%),
    # -60% 2,000,000 (haircut 1,500,000 = 15%).
    # Post-deductible (the decided rule): shortfalls
    # 450,000 / 950,000 / 1,950,000, haircuts 0 / 450,000
    # (4.5%) / 1,450,000 (14.5%); the fund covers a gap
    # down to -52.75% (1 - 2r - 0.005 = 0.05 at r = 0.4725).
    gd_rows = []
    for gd_label, gd_pre in (("-52.5%", 500_000),
                             ("-55%", 1_000_000),
                             ("-60%", 2_000_000)):
        gd_post = gd_pre - 50_000
        gd_covered = min(500_000, gd_post)
        gd_haircut = gd_post - gd_covered
        gd_rows.append((gd_label, gd_pre, gd_post,
                        gd_covered, gd_haircut))
        print(f"  gap {gd_label}: shortfall pre-deductible "
              f"EUR {gd_pre:,}, post EUR {gd_post:,}, "
              f"covered EUR {gd_covered:,}, haircut "
              f"EUR {gd_haircut:,}")
    assert gd_rows == [("-52.5%", 500_000, 450_000,
                        450_000, 0),
                       ("-55%", 1_000_000, 950_000,
                        500_000, 450_000),
                       ("-60%", 2_000_000, 1_950_000,
                        500_000, 1_450_000)]
    print("  Decided (section 19): event-authorized, "
          "permissionless unpaid reference-only trigger, "
          "escrow destination, single-use, uncovered final; "
          "stability_unpaid not drawable; in-kind residual "
          "only, partial, single-shot.")

    # ================================================================
    # SATBRL oracle leg prototype (WHITEPAPER.md section 3.5,
    # ROADMAP.md Phase 2): PTAX fixes the amount owed, a live
    # quote moves the money. Measured through the pure module
    # prototype/oracle/brl_leg.py at the section 3.5 design
    # rates; asserts are hand-computed literals. Wired into
    # the attestation round (oracle.build_round's optional
    # brl_leg field, likewise on the v2 round) and consumed
    # by the emulated engine per transition purpose.
    # ================================================================
    print("\n== SATBRL oracle leg: PTAX settlement fix vs live "
          "spot (section 3.5) ==")
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent
                           / "prototype" / "oracle"))
    import brl_leg
    # 2026-12-08 16:00 UTC; BTC/USD US$ 90,000 = 9,000,000
    # cents, PTAX buy 5.679660 / sell 5.680340 (midpoint
    # 5.68 exactly, DECISIONS.md section 20).
    brl_now = 1_796_745_600
    brl_leg_clean, brl_halts = brl_leg.build_brl_leg(
        btc_usd_cents=9_000_000,
        ptax_buy_usd_brl_micro=5_679_660,
        ptax_sell_usd_brl_micro=5_680_340,
        ptax_date="2026-12-08",
        btc_brl_spot_prices={"venue_a": 511_900.0,
                             "venue_b": 512_000.0,
                             "venue_c": 512_100.0},
        now=brl_now)
    assert brl_leg_clean["ptax_buy_usd_brl_micro"] == 5_679_660
    assert brl_leg_clean["ptax_sell_usd_brl_micro"] == 5_680_340
    assert brl_leg_clean["ptax_midpoint_twice_micro"] == 11_360_000
    print(f"  PTAX-midpoint-derived settlement BTC/BRL: "
          f"R$ {brl_leg_clean['settlement_btc_brl_cents'] / 100:,.2f} "
          f"(90,000 x midpoint(5.679660, 5.680340) = 90,000 x "
          f"5.68); live spot median (mint/redeem): "
          f"R$ {brl_leg_clean['mint_redeem_btc_brl_cents'] / 100:,.2f}; "
          f"cross divergence "
          f"{brl_leg_clean['cross_divergence_bps']:.2f} bps")
    assert brl_halts == []
    assert brl_leg_clean["settlement_btc_brl_cents"] == 51_120_000
    assert brl_leg_clean["mint_redeem_btc_brl_cents"] == 51_200_000
    assert brl_leg_clean["cross_divergence_bps"] == 15.65
    assert brl_leg.select_price_cents(
        brl_leg_clean, "settlement") == 51_120_000
    assert brl_leg.select_price_cents(
        brl_leg_clean, "mint") == 51_200_000
    # Section 20 measurement, hand literals: either PTAX side
    # alone moves the fix by the half-spread (buy-only
    # R$ 511,169.40, sell-only R$ 511,230.60, midpoint
    # R$ 511,200.00); a missing side and an inverted pair
    # halt by name, never a silent one-sided fallback.
    assert brl_leg.derived_btc_brl_cents(
        9_000_000, 5_679_660, 5_679_660) == 51_116_940
    assert brl_leg.derived_btc_brl_cents(
        9_000_000, 5_680_340, 5_680_340) == 51_123_060
    for brl_bad_buy, brl_bad_sell, brl_needle in (
            (None, 5_680_340, "ptax_buy_usd_brl_micro missing"),
            (5_679_660, None, "ptax_sell_usd_brl_micro missing"),
            (5_680_340, 5_679_660, "inverted pair")):
        brl_bad_leg, brl_bad_halts = brl_leg.build_brl_leg(
            btc_usd_cents=9_000_000,
            ptax_buy_usd_brl_micro=brl_bad_buy,
            ptax_sell_usd_brl_micro=brl_bad_sell,
            ptax_date="2026-12-08",
            btc_brl_spot_prices={"venue_a": 511_200.0,
                                 "venue_b": 511_200.0,
                                 "venue_c": 511_200.0},
            now=brl_now)
        assert brl_bad_leg is None
        assert any(brl_needle in h for h in brl_bad_halts), \
            brl_bad_halts
    print("  PTAX side decided (DECISIONS.md section 20): "
          "exact midpoint of buy/sell; either side alone "
          "would move the fix R$ 30.60 (0.60 bps) toward one "
          "party at every settle/roll.")
    # Boundary: live median R$ 513,756 is exactly +0.5% over
    # the fix (50.00 bps, no halt); one centavo more halts.
    _, brl_edge_halts = brl_leg.build_brl_leg(
        btc_usd_cents=9_000_000,
        ptax_buy_usd_brl_micro=5_679_660,
        ptax_sell_usd_brl_micro=5_680_340,
        ptax_date="2026-12-08",
        btc_brl_spot_prices={"venue_a": 513_700.0,
                             "venue_b": 513_756.0,
                             "venue_c": 513_800.0},
        now=brl_now)
    _, brl_over_halts = brl_leg.build_brl_leg(
        btc_usd_cents=9_000_000,
        ptax_buy_usd_brl_micro=5_679_660,
        ptax_sell_usd_brl_micro=5_680_340,
        ptax_date="2026-12-08",
        btc_brl_spot_prices={"venue_a": 513_700.0,
                             "venue_b": 513_756.01,
                             "venue_c": 513_800.0},
        now=brl_now)
    print(f"  live median R$ 513,756.00 = fix +0.5% exactly: "
          f"halts {brl_edge_halts}; R$ 513,756.01: "
          f"{len(brl_over_halts)} halt (cross divergence)")
    assert brl_edge_halts == []
    assert len(brl_over_halts) == 1
    assert "cross divergence" in brl_over_halts[0]
    # A PTAX fix 8 days old is stale, not a settlement anchor.
    brl_stale_leg, brl_stale_halts = brl_leg.build_brl_leg(
        btc_usd_cents=9_000_000,
        ptax_buy_usd_brl_micro=5_679_660,
        ptax_sell_usd_brl_micro=5_680_340,
        ptax_date="2026-11-30",
        btc_brl_spot_prices={"venue_a": 511_200.0,
                             "venue_b": 511_200.0,
                             "venue_c": 511_200.0},
        now=brl_now)
    print(f"  PTAX dated 2026-11-30 at 2026-12-08: leg "
          f"{brl_stale_leg}, halts {brl_stale_halts}")
    assert brl_stale_leg is None
    assert len(brl_stale_halts) == 1
    print("  PTAX fixes the amount owed; a live quote moves "
          "the money. Wired into the attestation round as the "
          "optional brl_leg field and consumed by the engine "
          "and the lifecycle ledger (mint/redeem live, "
          "settlement/roll at the fix; lifecycle/Rust currency "
          "set widened to BRL 2026-12-17); PTAX + live "
          "BTC/BRL spot feeds wired into `attest --with-brl` "
          "2026-12-17 (contracts live-verified the same "
          "day; one venue's BTC/BRL book was gone, replaced "
          "by another venue's); a Signet SATBRL vault remains "
          "pending.")
    print("\nOK: arithmetic checks passed (emulation only; no peg, "
          "liquidity, solvency or payment proved).")
