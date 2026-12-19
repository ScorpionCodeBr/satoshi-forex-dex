#!/usr/bin/env python3
"""SFD agent-based stress simulator (audit 2026-12-17, TASK-16 / M10).

Stochastic jump-diffusion (Merton) price paths with reacting agents:
hedge providers (HP) that top up or are ruined at rolls, an insurance
fund held in BTC that earns decided fee income and pays gap
shortfalls, an AMM liquidity provider (LP) earning swap fees against
loss-versus-rebalancing (LVR), and a TWAP-lag arbitrageur (audit G1).

Offline, deterministic for a fixed seed, no real funds, no network.
All money amounts are normalised per 100 units of SATX supply
(notional N = 100) unless stated. Prices are model outputs from the
declared process below, never market data.

Decided parameters (WHITEPAPER.md sections 7-8, DECISIONS.md
sections 2, 3, 5, 8, 14; prototype/insurance.py):
  collateral 100% of notional per side at 2x (HP lock L = 100),
  DLC range [0.5x, 2.0x], roll every 7 days or at +-30%,
  stability fee 1-8% APY (default 3%) on notional, split floor-20%
  insurance fund / remainder HP, mint/redeem fee 0.10% each (50% of
  mint/redeem fees to the fund), AMM swap fee 0.05% split 80% LP /
  20% fund, keeper carve 5% of the LP slice, protocol roll fee 1 bp
  per roll (50% fund / 50% keeper), insurance target 5% of supply,
  holder first-loss deductible 50 bps on a gap settlement,
  AMM CL half-width 50 bps, LVR upper bound 1.56% of TVL/yr at
  8% FX vol and 15-minute centre lag (DECISIONS.md section 8 anchor).

Declared scenario parameters (invented for stress testing, not
measurements): BTC diffusion vol 55-70%/yr by scenario, Merton jumps
4-10/yr with mean -8% to -10% and 12-15% jump vol, mint+redeem churn
10x supply/yr, swap volume 50x TVL/yr with TVL = supply, HP capacity
elasticity 0.8 in the endogenous-utilisation illustration.

What this does NOT prove is printed at the end of every run and
recorded in docs/council-2026-12-17-audit-economics.md.
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prototype"))
import funding_curve as fc  # noqa: E402

NOTIONAL = 100.0          # SATX supply normalised to 100 currency units
DAYS = 365
ROLL_DAYS = 7
ROLL_TRIGGER = 0.30       # early roll at +-30% from strike
DEDUCTIBLE = 0.005 * NOTIONAL   # 50 bps holder first loss (insurance.py)
FUND_TARGET = 5.0         # 5% of supply
HP_SHARE = 0.80           # stability fee remainder to HP
# Fund income per year per 100 supply at decided defaults:
#   20% of 3% stability = 0.60; 50% of mint/redeem fees at 10x churn
#   (0.10% x 1000 volume x 50%) = 0.50; 20% of swap fees at 50x TVL
#   (0.05% x 5000 x 20%) = 0.50; 50% of 1 bp weekly roll fee = 0.26.
FUND_INCOME_COMPONENTS = {
    "stability_share": 0.60,
    "mint_redeem_share_churn10x": 0.50,
    "swap_share_volume50x": 0.50,
    "roll_fee_share": 0.26,
}
FUND_INCOME = sum(FUND_INCOME_COMPONENTS.values())  # 1.86 /yr

SCENARIOS = {
    # mu = arithmetic price drift E[dP/P]/yr before jump compensation.
    "base": dict(mu=0.00, sigma=0.60, lam=6.0, mu_j=-0.08, sigma_j=0.12),
    "bear": dict(mu=-0.40, sigma=0.70, lam=10.0, mu_j=-0.10, sigma_j=0.15),
    "bull": dict(mu=0.60, sigma=0.55, lam=4.0, mu_j=-0.08, sigma_j=0.12),
}
LEVERAGES = {"2x (L=100)": 100.0, "1.5x (L=200)": 200.0}


def kinked_rate(utilisation, knots=fc.AUDIT_M1_KNOTS):
    return fc.kinked_funding_rate_bps(int(round(utilisation * 10_000)),
                                      knots) / 10_000.0


# ---------------------------------------------------------------- paths
def gen_events(rng, scen):
    """Daily Merton jump-diffusion with roll extraction in one pass.
    Roll at +-30% from strike or every 7 days (daily checking, so a
    trigger can overshoot by one day's move). Returns (events,
    terminal_price, min_daily_logret); events are (dt_days, r_cycle,
    price_at_roll, is_final), P0 = 1."""
    dt = 1.0 / DAYS
    kappa = math.exp(scen["mu_j"] + 0.5 * scen["sigma_j"] ** 2) - 1.0
    drift = (scen["mu"] - 0.5 * scen["sigma"] ** 2
             - scen["lam"] * kappa) * dt
    vol = scen["sigma"] * math.sqrt(dt)
    exp_neg_lam = math.exp(-scen["lam"] * dt)
    gauss, rand = rng.gauss, rng.random
    mu_j, sigma_j = scen["mu_j"], scen["sigma_j"]
    log_down, log_up = math.log(1.0 - ROLL_TRIGGER), math.log(1.0 + ROLL_TRIGGER)
    events = []
    log_p = 0.0
    strike_log = 0.0
    since = 0
    min_ret = 0.0
    for day in range(1, DAYS + 1):
        ret = drift + vol * gauss(0.0, 1.0)
        # Poisson jump count (Knuth; lam*dt << 1 so 0 or 1 almost
        # always, but exact for any declared lambda).
        k, p = 0, rand()
        while p > exp_neg_lam:
            k += 1
            p *= rand()
        for _ in range(k):
            ret += gauss(mu_j, sigma_j)
        log_p += ret
        if ret < min_ret:
            min_ret = ret
        since += 1
        rel = log_p - strike_log
        if day == DAYS or since >= ROLL_DAYS or rel <= log_down \
                or rel >= log_up:
            events.append((since, math.exp(rel), math.exp(log_p),
                           day == DAYS))
            strike_log = log_p
            since = 0
    assert sum(e[0] for e in events) == DAYS
    return events, math.exp(log_p), min_ret


def roll_events(prices):
    """Roll extraction from a deterministic price list (crash paths)."""
    events = []
    strike = prices[0]
    since = 0
    for day in range(1, len(prices)):
        since += 1
        r = prices[day] / strike
        last = day == len(prices) - 1
        if last or since >= ROLL_DAYS or r <= 1.0 - ROLL_TRIGGER \
                or r >= 1.0 + ROLL_TRIGGER:
            events.append((since, r, prices[day], last))
            strike = prices[day]
            since = 0
    assert sum(e[0] for e in events) == DAYS
    return events


# ------------------------------------------------------------------- HP
def hp_payoffs(events, lock):
    """HP payoff per roll: max(0, (L+N) r - N). Conservation against
    the user leg min(N, (L+N) r) is asserted once per path here."""
    total = lock + NOTIONAL
    payoffs = []
    for _dt, r, _price, _final in events:
        payoff = total * r - NOTIONAL
        if payoff < 0.0:
            payoff = 0.0
        user_payoff = total * r
        if user_payoff > NOTIONAL:
            user_payoff = NOTIONAL
        assert abs(payoff + user_payoff - total * r) < 1e-9
        payoffs.append(payoff)
    return payoffs


def hp_eval(events, lock, payoffs=None, weekly_credit_per_day=0.0,
            end_credit=0.0):
    """One HP maintaining 100 notional across rolls. At each non-final
    roll the HP re-locks `lock`: excess over the lock is withdrawn,
    shortfall is a gross top-up. Ruin = a roll payoff of exactly 0
    (price at/below the DLC floor); the HP is assumed to re-enter with
    fresh capital afterwards (declared; exit is the endogenous-
    utilisation illustration's job). Funding credit is HP's 80% share.
    End-settled credit arrives only at the final roll, so it cannot
    reduce gross top-ups -- that timing difference is measured."""
    if payoffs is None:
        payoffs = hp_payoffs(events, lock)
    wallet = 0.0            # distributions - top-ups, external cash
    gross_topup = 0.0
    peak_committed = lock
    ruin = False
    payoff_sum = 0.0
    credit_sum = 0.0
    last = len(events) - 1
    for i, ((dt, _r, _price, _final), payoff) in enumerate(
            zip(events, payoffs, strict=True)):
        if payoff == 0.0:
            ruin = True
        credit = weekly_credit_per_day * dt
        if i == last:
            credit += end_credit
        payoff_sum += payoff
        credit_sum += credit
        cash = payoff + credit
        if i == last:
            wallet += cash
        elif cash >= lock:
            wallet += cash - lock
        else:
            topup = lock - cash
            gross_topup += topup
            wallet -= topup
        committed = lock - wallet
        if committed > peak_committed:
            peak_committed = committed
    net = wallet - lock
    # Conservation of HP cash: net == sum(payoff - lock) + funding.
    assert abs(net - (payoff_sum - lock * len(events) + credit_sum)) < 1e-6
    return dict(net=net, gross_topup=gross_topup,
                peak_committed=peak_committed, ruin=ruin,
                rolls=len(events))


def funding_total(rate):
    """HP funding income over a full year at a constant rate on
    notional (80% share), position maintained all year."""
    return HP_SHARE * rate * NOTIONAL


def _kinked_rate_fast(utilisation, knots):
    """Float twin of funding_curve.kinked_funding_rate_bps for the
    inner loop; run() asserts the two agree on a utilisation grid."""
    u = utilisation * 10_000.0
    if u <= knots[0][0]:
        return knots[0][1] / 10_000.0
    for (u0, r0), (u1, r1) in zip(knots, knots[1:], strict=False):
        if u <= u1:
            return (r0 + (r1 - r0) * (u - u0) / (u1 - u0)) / 10_000.0
    return knots[-1][1] / 10_000.0


# ------------------------------------------------- endogenous utilisation
def endogenous_utilisation(events, lock, knots, elasticity=0.8):
    """Aggregate HP capacity reacts to cycle P&L; demand fixed at 100.
    Capacity starts at 125 (80% utilisation). Each cycle capacity
    scales by 1 + elasticity * HP cycle return on lock, clipped to
    [0.55, 1.35] per cycle. Utilisation above 100% means mint pause
    for the excess demand. Elasticity is a declared illustration
    parameter, not a measurement."""
    capacity = 125.0
    rate_time = 0.0
    pause_time = 0.0
    high_time = 0.0
    credit_total = 0.0
    for dt, r, _price, _final in events:
        util = NOTIONAL / capacity
        rate = _kinked_rate_fast(min(util, 1.0), knots)
        credit = HP_SHARE * rate * NOTIONAL * dt / DAYS
        credit_total += credit
        payoff = max(0.0, (lock + NOTIONAL) * r - NOTIONAL)
        cycle_ret = (payoff + credit - lock) / lock
        rate_time += rate * dt
        if capacity < NOTIONAL:
            pause_time += dt
        if util >= 0.95:
            high_time += dt
        factor = min(1.35, max(0.55, 1.0 + elasticity * cycle_ret))
        capacity *= factor
    return dict(mean_rate=rate_time / DAYS, pause_frac=pause_time / DAYS,
                high_util_frac=high_time / DAYS,
                terminal_capacity=capacity, hp_credit=credit_total)


# ----------------------------------------------------------------- fund
def fund_eval(events, lock):
    """Insurance fund held in BTC (units tracked; P0 = 1), starting
    both empty and at the 5% target. Income is credited per roll
    cycle converted at the roll price (declared approximation of
    daily crediting). A draw occurs when a roll settles below the
    DLC floor: shortfall net of the 50 bp holder deductible, fund
    pays what it has, residual is holder haircut."""
    units = [0.0, FUND_TARGET]
    draws = 0
    residual = [0.0, 0.0]
    time_to_target = None
    day = 0
    floor_r = NOTIONAL / (lock + NOTIONAL)
    for dt, r, price, _final in events:
        day += dt
        income_units = FUND_INCOME * dt / DAYS / price
        units[0] += income_units
        units[1] += income_units
        if r < floor_r:
            shortfall = NOTIONAL - DEDUCTIBLE - (lock + NOTIONAL) * r
            if shortfall > 0.0:
                draws += 1
                for i in (0, 1):
                    pay = units[i] * price
                    if pay > shortfall:
                        pay = shortfall
                    units[i] -= pay / price
                    residual[i] += shortfall - pay
        if time_to_target is None and units[0] * price >= FUND_TARGET:
            time_to_target = day
    terminal_price = events[-1][2]
    return dict(draws=draws, residual_start0=residual[0],
                residual_start5=residual[1],
                coverage_start0=units[0] * terminal_price,
                coverage_start5=units[1] * terminal_price,
                time_to_target=time_to_target)


# ------------------------------------------------------------- gap table
def gap_table():
    rows = []
    for gap in (0.50, 0.55, 0.60, 0.65, 0.70):
        r = 1.0 - gap
        for lev_name, lock in LEVERAGES.items():
            total_value = (lock + NOTIONAL) * r
            shortfall = max(0.0, NOTIONAL - DEDUCTIBLE - total_value)
            fund_post = FUND_TARGET * r  # fund held in BTC
            residual = max(0.0, shortfall - fund_post)
            rows.append(dict(
                gap=gap, leverage=lev_name, total_value=total_value,
                shortfall=shortfall, fund_post_gap=fund_post,
                residual_haircut=residual,
                # Pre-gap BTC tranche that would cover the residual:
                # it too falls by the gap, so divide by r.
                tranche_btc_required=residual / r if r > 0 else math.inf,
                tranche_ccy_required=residual,
                fund_btc_required_alone=shortfall / r if r > 0 else math.inf,
            ))
    return rows


# -------------------------------------------------------- crash paths
def crash_path(total_drop, days):
    """Deterministic exponential decline, then flat to day 365."""
    prices = [1.0]
    daily = (1.0 - total_drop) ** (1.0 / days)
    p = 1.0
    for day in range(1, DAYS + 1):
        if day <= days:
            p *= daily
        prices.append(p)
    return prices


# ------------------------------------------------------------ TWAP arb
def twap_arb():
    """Mint-side TWAP-lag arbitrage (audit G1): BTC falls linearly by
    `crash` over one hour. Minting 100 SATX against a TWAP oracle
    locks BTC worth 100 * spot/TWAP at spot; the shortfall
    100 * (1 - spot/TWAP) is the arbitrageur's gross extraction
    (DECISIONS.md section 3: 17.65% for -30% / 1h TWAP, 5.08% for
    15-minute stress TWAP). M8 fee: claw back divergence beyond a
    100 bp threshold (funding_curve.dynamic_divergence_fee_bps)."""
    rows = []
    for crash in (0.20, 0.30, 0.50):
        spot = 1.0 - crash
        for window, twap in (("1h TWAP", 1.0 - crash / 2.0),
                             ("15m stress TWAP", 1.0 - 0.875 * crash)):
            divergence = 1.0 - spot / twap
            fee_m8 = fc.dynamic_divergence_fee_bps(
                int(round(divergence * 10_000))) / 10_000.0
            rows.append(dict(
                crash=crash, window=window, divergence=divergence,
                arb_gross_per_100=NOTIONAL * divergence,
                arb_net_no_m8=NOTIONAL * (divergence - 0.001),
                arb_net_m8=NOTIONAL * (divergence - 0.001 - fee_m8),
                m8_fee=fee_m8,
                drain_if_25pct_supply_minted=0.25 * NOTIONAL * divergence,
            ))
    return rows


def honest_divergence_cost(sigma_btc=0.60):
    """Normal-times cost of the M8 fee to an honest minter/redeemer.
    Var(log spot - log 1h TWAP) ~= sigma^2 * T / 3 for Brownian motion
    (T = 1 hour). Expected fee = E[max(0, |div| - 1%)]."""
    std = sigma_btc * math.sqrt((1.0 / (365 * 24)) / 3.0)
    threshold = 0.01
    a = threshold / std
    phi = math.exp(-0.5 * a * a) / math.sqrt(2.0 * math.pi)
    tail = 0.5 * math.erfc(a / math.sqrt(2.0))
    expected_fee = 2.0 * (std * phi - threshold * tail)
    return dict(sigma=sigma_btc, divergence_std=std,
                prob_above_threshold=2.0 * tail,
                expected_m8_fee=expected_fee)


# ------------------------------------------------------------------- LP
def lp_table():
    """LP margin vs the DECISIONS.md section 8 LVR upper-bound anchor
    (1.56% TVL/yr at 8% FX vol, 50 bp range, 15-min lag), scaled by
    vol^2 / range / lag as stated there. LP fee = 80% share x 95%
    after the 5% keeper carve (section 14) x 0.05% x volume multiple.
    Equilibrium TVL: with absolute volume fixed, LP exit raises the
    fee yield on remaining TVL until it covers LVR."""
    rows = []
    for vol, volume_mult, range_bps, lag_min in (
            (0.08, 50, 50, 15), (0.08, 10, 50, 15), (0.08, 100, 50, 15),
            (0.05, 50, 50, 15), (0.15, 50, 50, 15),
            (0.08, 50, 25, 15), (0.08, 50, 100, 15),
            (0.08, 50, 50, 5), (0.08, 50, 50, 60)):
        lvr = 0.0156 * (vol / 0.08) ** 2 * (50.0 / range_bps) \
            * (lag_min / 15.0)
        fee_yield = 0.80 * 0.95 * 0.0005 * volume_mult
        rows.append(dict(fx_vol=vol, volume_mult=volume_mult,
                         range_bps=range_bps, lag_min=lag_min,
                         lvr=lvr, lp_fee_yield=fee_yield,
                         net_margin=fee_yield - lvr,
                         equilibrium_tvl_frac=fee_yield / lvr if lvr else 0))
    return rows


# ---------------------------------------------------------------- stats
def quantile(sorted_vals, q):
    if not sorted_vals:
        return float("nan")
    idx = q * (len(sorted_vals) - 1)
    lo, hi = int(math.floor(idx)), int(math.ceil(idx))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def summarise(vals):
    s = sorted(vals)
    n = len(s)
    return dict(mean=sum(s) / n, p5=quantile(s, 0.05),
                p25=quantile(s, 0.25), median=quantile(s, 0.50),
                p75=quantile(s, 0.75), p95=quantile(s, 0.95))


def frac(vals, pred):
    return sum(1 for v in vals if pred(v)) / len(vals)


# ------------------------------------------------------------------ run
def run(seed, paths_per_seed):
    seeds = [seed, seed + 1]
    results = {"seed": seed, "seeds": seeds,
               "paths_per_seed": paths_per_seed, "scenarios": {}}
    # Determinism self-check: same seed, same first path; and the fast
    # kinked rate agrees with funding_curve on a utilisation grid.
    e1, t1, _ = gen_events(random.Random(seed), SCENARIOS["base"])
    e2, t2, _ = gen_events(random.Random(seed), SCENARIOS["base"])
    assert e1 == e2 and t1 == t2, "price generation is not deterministic"
    for knots in (fc.AUDIT_M1_KNOTS, fc.COUNCIL_CAPPED_KNOTS):
        for u_bps in range(0, 10_001, 250):
            assert abs(_kinked_rate_fast(u_bps / 10_000.0, knots)
                       - kinked_rate(u_bps / 10_000.0, knots)) < 0.0002

    funding_regimes = [
        ("live 1% end-settled", 0.01, False),
        ("live 3% end-settled", 0.03, False),
        ("live 8% end-settled", 0.08, False),
        ("live 3% weekly", 0.03, True),
        ("kinked u=85% weekly", kinked_rate(0.85), True),
        ("kinked u=95% weekly", kinked_rate(0.95), True),
        ("kinked u=100% weekly", kinked_rate(1.00), True),
        ("capped12 u=100% weekly",
         kinked_rate(1.00, fc.COUNCIL_CAPPED_KNOTS), True),
    ]
    results["funding_regimes"] = [
        dict(name=n, rate=r, weekly=w, holder_cost=r + 0.0052,
             hp_income=funding_total(r)) for n, r, w in funding_regimes]

    for scen_idx, (scen_name, scen) in enumerate(SCENARIOS.items()):
        per_lev = {lev: dict(base_net=[], ruin=[], gross_topup={},
                             peak_committed=[], fund_draws=[],
                             fund_residual=[], fund_coverage_start5=[],
                             fund_coverage_start0=[])
                   for lev in LEVERAGES}
        terminal, min_daily, rolls_count, down_roll = [], [], [], []
        endo = {"audit kinked": [], "capped 12%": []}
        time_to_target = []
        per_seed_ruin = {lev: [] for lev in LEVERAGES}
        for s in seeds:
            rng = random.Random(s * 1_000_003 + scen_idx * 10_007)
            seed_ruin = {lev: [] for lev in LEVERAGES}
            for _ in range(paths_per_seed):
                events, terminal_price, min_ret = gen_events(rng, scen)
                terminal.append(terminal_price)
                min_daily.append(math.exp(min_ret) - 1.0)
                rolls_count.append(len(events))
                down_roll.append(any(r <= 1.0 - ROLL_TRIGGER
                                     for _dt, r, _p, _f in events))
                for lev_name, lock in LEVERAGES.items():
                    acc = per_lev[lev_name]
                    payoffs = hp_payoffs(events, lock)
                    base = hp_eval(events, lock, payoffs)
                    acc["base_net"].append(base["net"])
                    acc["ruin"].append(1.0 if base["ruin"] else 0.0)
                    seed_ruin[lev_name].append(base["ruin"])
                    acc["peak_committed"].append(base["peak_committed"])
                    for reg_name, rate, weekly in funding_regimes:
                        # End-settled funding cannot reduce top-ups:
                        # its gross top-up equals the unfunded base.
                        if weekly:
                            ev = hp_eval(
                                events, lock, payoffs,
                                weekly_credit_per_day=HP_SHARE * rate
                                * NOTIONAL / DAYS)
                            topup = ev["gross_topup"]
                        else:
                            topup = base["gross_topup"]
                        acc["gross_topup"].setdefault(reg_name, []).append(
                            topup)
                    fund = fund_eval(events, lock)
                    acc["fund_draws"].append(fund["draws"])
                    acc["fund_residual"].append(fund["residual_start5"])
                    acc["fund_coverage_start5"].append(
                        fund["coverage_start5"])
                    acc["fund_coverage_start0"].append(
                        fund["coverage_start0"])
                    if lock == 100.0 and fund["time_to_target"] is not None:
                        time_to_target.append(fund["time_to_target"])
                endo["audit kinked"].append(endogenous_utilisation(
                    events, 100.0, fc.AUDIT_M1_KNOTS))
                endo["capped 12%"].append(endogenous_utilisation(
                    events, 100.0, fc.COUNCIL_CAPPED_KNOTS))
            for lev_name in LEVERAGES:
                per_seed_ruin[lev_name].append(
                    sum(seed_ruin[lev_name]) / len(seed_ruin[lev_name]))

        scen_out = dict(
            params=scen,
            terminal_price=summarise(terminal),
            min_daily_return=summarise(min_daily),
            prob_min_daily_below={str(x): frac(min_daily,
                                               lambda v, x=x: v <= -x)
                                  for x in (0.30, 0.40, 0.50)},
            mean_rolls=sum(rolls_count) / len(rolls_count),
            prob_down_roll_year=sum(down_roll) / len(down_roll),
            fund_time_to_target_days=dict(
                frac_reached_in_year=len(time_to_target)
                / (paths_per_seed * len(seeds)),
                median_days_if_reached=(summarise(time_to_target)["median"]
                                        if time_to_target else None)),
            leverages={}, endogenous={})
        for lev_name, lock in LEVERAGES.items():
            acc = per_lev[lev_name]
            lev_out = dict(
                lock=lock,
                ruin_prob=sum(acc["ruin"]) / len(acc["ruin"]),
                ruin_prob_per_seed=per_seed_ruin[lev_name],
                base_net=summarise(acc["base_net"]),
                # Funding rate (on notional) at which HP net P&L
                # breaks even in mean / median, before any risk premium.
                breakeven_rate_mean=-summarise(acc["base_net"])["mean"]
                / funding_total(1.0),
                breakeven_rate_median=-summarise(acc["base_net"])["median"]
                / funding_total(1.0),
                peak_committed=summarise(acc["peak_committed"]),
                regimes={},
                fund=dict(
                    prob_any_draw=frac(acc["fund_draws"], lambda v: v > 0),
                    mean_draws=sum(acc["fund_draws"]) / len(acc["fund_draws"]),
                    residual_haircut=summarise(acc["fund_residual"]),
                    coverage_start5=summarise(acc["fund_coverage_start5"]),
                    coverage_start0=summarise(acc["fund_coverage_start0"])),
            )
            for reg_name, rate, _weekly in funding_regimes:
                net = [b + funding_total(rate) for b in acc["base_net"]]
                lev_out["regimes"][reg_name] = dict(
                    rate=rate, net=summarise(net),
                    prob_net_negative=frac(net, lambda v: v < 0),
                    prob_loss_over_half_lock=frac(
                        net, lambda v, lock=lock: v < -0.5 * lock),
                    prob_loss_over_lock=frac(
                        net, lambda v, lock=lock: v < -lock),
                    gross_topup=summarise(acc["gross_topup"][reg_name]),
                    return_on_peak_committed_mean=(
                        summarise(net)["mean"]
                        / lev_out["peak_committed"]["mean"]),
                )
            scen_out["leverages"][lev_name] = lev_out
        for curve_name, rows in endo.items():
            scen_out["endogenous"][curve_name] = dict(
                mean_rate=summarise([r["mean_rate"] for r in rows]),
                pause_frac=summarise([r["pause_frac"] for r in rows]),
                high_util_frac=summarise([r["high_util_frac"] for r in rows]),
                terminal_capacity=summarise(
                    [r["terminal_capacity"] for r in rows]))
        results["scenarios"][scen_name] = scen_out

    results["gap_table"] = gap_table()
    results["crash_paths"] = []
    for label, drop, days in (("-50% over 7d", 0.50, 7),
                              ("-65% over 14d", 0.65, 14),
                              ("-70% over 30d", 0.70, 30)):
        events = roll_events(crash_path(drop, days))
        row = dict(label=label, rolls=len(events))
        for lev_name, lock in LEVERAGES.items():
            ev = hp_eval(events, lock,
                         weekly_credit_per_day=HP_SHARE * 0.03
                         * NOTIONAL / DAYS)
            fund = fund_eval(events, lock)
            row[lev_name] = dict(net=ev["net"],
                                 gross_topup=ev["gross_topup"],
                                 ruin=ev["ruin"],
                                 fund_residual=fund["residual_start5"],
                                 fund_draws=fund["draws"])
        results["crash_paths"].append(row)
    results["twap_arb"] = twap_arb()
    results["honest_divergence_cost"] = [
        honest_divergence_cost(0.60), honest_divergence_cost(1.20)]
    results["lp_table"] = lp_table()
    # Tranche remuneration: the unallocated 50% of mint/redeem fees
    # (DECISIONS.md section 5) is 0.05/yr per 100 supply at 2x churn,
    # 0.50/yr at 10x churn. Yield on the BTC tranche required to cover
    # a -60% gap residual at 2x.
    tranche_req = [r for r in results["gap_table"]
                   if r["gap"] == 0.60 and r["leverage"] == "2x (L=100)"][0]
    results["tranche_remuneration"] = dict(
        required_btc_tranche_minus60_2x=tranche_req["tranche_btc_required"],
        required_ccy_tranche_minus60_2x=tranche_req["tranche_ccy_required"],
        income_churn2x=0.10, income_churn10x=0.50,
        yield_btc_tranche_churn10x=0.50
        / tranche_req["tranche_btc_required"],
        yield_ccy_tranche_churn10x=0.50
        / tranche_req["tranche_ccy_required"])
    return results


# ---------------------------------------------------------------- print
def pct(x, digits=1):
    return f"{100.0 * x:.{digits}f}%"


def print_report(res):
    print("SFD ABM stress simulation (TASK-16/M10) — per 100 SATX supply")
    print(f"seeds {res['seeds']}, paths/seed/scenario "
          f"{res['paths_per_seed']} (pooled "
          f"{res['paths_per_seed'] * len(res['seeds'])}), daily steps, "
          f"roll 7d/+-30%, fund income {FUND_INCOME:.2f}/yr "
          f"{FUND_INCOME_COMPONENTS}")
    for name, scen in res["scenarios"].items():
        p = scen["params"]
        print(f"\n=== Scenario {name}: mu={p['mu']:.0%} sigma="
              f"{p['sigma']:.0%} jumps lam={p['lam']:.0f}/yr "
              f"muJ={p['mu_j']:.0%} sigmaJ={p['sigma_j']:.0%} | "
              f"terminal price median {scen['terminal_price']['median']:.2f}"
              f" p5 {scen['terminal_price']['p5']:.2f} | mean rolls/yr "
              f"{scen['mean_rolls']:.1f} | P(worst day <=-30/-40/-50%) "
              + "/".join(pct(scen["prob_min_daily_below"][str(x)], 2)
                         for x in (0.30, 0.40, 0.50)))
        print(f"   P(at least one -30% down-roll in year) "
              f"{pct(scen['prob_down_roll_year'])}")
        for lev_name, lev in scen["leverages"].items():
            print(f"-- HP {lev_name}: "
                  f"breakeven funding mean {pct(lev['breakeven_rate_mean'])}"
                  f" median {pct(lev['breakeven_rate_median'])}; ruin "
                  f"{pct(lev['ruin_prob'], 2)} per-seed "
                  f"{[round(x, 4) for x in lev['ruin_prob_per_seed']]} | "
                  f"peak committed mean {lev['peak_committed']['mean']:.0f} "
                  f"p95 {lev['peak_committed']['p95']:.0f} "
                  f"(lock {lev['lock']:.0f})")
            print(f"   {'funding regime':24s} {'rate':>6s} {'holder':>7s} "
                  f"{'net mean':>9s} {'net med':>8s} {'net p5':>8s} "
                  f"{'P(net<0)':>9s} {'P(loss>lock)':>12s} "
                  f"{'topup mean':>11s} {'topup p95':>10s}")
            for reg_name, reg in lev["regimes"].items():
                print(f"   {reg_name:24s} {pct(reg['rate']):>6s} "
                      f"{pct(reg['rate'] + 0.0052):>7s} "
                      f"{reg['net']['mean']:9.1f} {reg['net']['median']:8.1f} "
                      f"{reg['net']['p5']:8.1f} "
                      f"{pct(reg['prob_net_negative']):>9s} "
                      f"{pct(reg['prob_loss_over_lock']):>12s} "
                      f"{reg['gross_topup']['mean']:11.1f} "
                      f"{reg['gross_topup']['p95']:10.1f}")
            f = lev["fund"]
            print(f"   fund (start at 5% target, held in BTC): "
                  f"P(any draw) {pct(f['prob_any_draw'], 2)}, mean draws "
                  f"{f['mean_draws']:.3f}, residual haircut mean "
                  f"{f['residual_haircut']['mean']:.2f} p95 "
                  f"{f['residual_haircut']['p95']:.2f} per 100 supply; "
                  f"terminal coverage median "
                  f"{f['coverage_start5']['median']:.2f} p5 "
                  f"{f['coverage_start5']['p5']:.2f} (start 0: median "
                  f"{f['coverage_start0']['median']:.2f})")
        ttt = scen["fund_time_to_target_days"]
        print(f"   fund from empty: reaches 5% within 1y in "
              f"{pct(ttt['frac_reached_in_year'])} of paths"
              + (f", median {ttt['median_days_if_reached']:.0f} days"
                 if ttt["median_days_if_reached"] else ""))
        for curve, endo in scen["endogenous"].items():
            print(f"   endogenous utilisation ({curve}, 2x): mean rate "
                  f"median {pct(endo['mean_rate']['median'])} p95 "
                  f"{pct(endo['mean_rate']['p95'])}; mint-pause time median "
                  f"{pct(endo['pause_frac']['median'])} p95 "
                  f"{pct(endo['pause_frac']['p95'])}; terminal capacity "
                  f"median {endo['terminal_capacity']['median']:.0f} "
                  f"p5 {endo['terminal_capacity']['p5']:.0f} (demand 100)")

    print("\n=== Instant gap from a fresh vault (fund at 5% target, "
          "held in BTC; 50 bp holder deductible)")
    print(f"{'gap':>5s} {'lev':>11s} {'collat value':>12s} "
          f"{'shortfall':>10s} {'fund post':>10s} {'residual':>9s} "
          f"{'BTC tranche req':>16s} {'ccy tranche req':>16s}")
    for row in res["gap_table"]:
        print(f"{pct(row['gap'], 0):>5s} {row['leverage']:>11s} "
              f"{row['total_value']:12.1f} {row['shortfall']:10.1f} "
              f"{row['fund_post_gap']:10.2f} {row['residual_haircut']:9.1f} "
              f"{row['tranche_btc_required']:16.1f} "
              f"{row['tranche_ccy_required']:16.1f}")
    tr = res["tranche_remuneration"]
    print(f"tranche pay: unallocated 50% mint/redeem = "
          f"{tr['income_churn10x']:.2f}/yr at 10x churn "
          f"({tr['income_churn2x']:.2f} at 2x) per 100 supply; yield on "
          f"required -60% BTC tranche {pct(tr['yield_btc_tranche_churn10x'], 2)}"
          f", on currency tranche {pct(tr['yield_ccy_tranche_churn10x'], 2)}")

    print("\n=== Deterministic crash paths (live 3% weekly funding)")
    for row in res["crash_paths"]:
        cells = " | ".join(
            f"{lev}: net {row[lev]['net']:.1f} topup "
            f"{row[lev]['gross_topup']:.1f} ruin {row[lev]['ruin']} "
            f"fund residual {row[lev]['fund_residual']:.2f}"
            for lev in LEVERAGES)
        print(f"{row['label']} ({row['rolls']} rolls): {cells}")

    print("\n=== TWAP-lag mint arbitrage (G1) per 100 minted in the "
          "crash hour")
    for row in res["twap_arb"]:
        print(f"crash {pct(row['crash'], 0)} {row['window']:16s} "
              f"divergence {pct(row['divergence'], 2)} arb net no-M8 "
              f"{row['arb_net_no_m8']:.2f} with M8 {row['arb_net_m8']:.2f} "
              f"(M8 fee {pct(row['m8_fee'], 2)}); drain if 25% of supply "
              f"minted in the hour {row['drain_if_25pct_supply_minted']:.2f}"
              f" per 100 supply")
    for h in res["honest_divergence_cost"]:
        print(f"honest M8 cost at BTC vol {pct(h['sigma'], 0)}: divergence "
              f"std {pct(h['divergence_std'], 2)}, P(|div|>1%) "
              f"{pct(h['prob_above_threshold'], 2)}, expected fee "
              f"{pct(h['expected_m8_fee'], 3)} per mint/redeem")

    print("\n=== LP margin vs LVR upper bound (DECISIONS section 8 anchor)")
    print(f"{'FX vol':>7s} {'vol xTVL':>9s} {'range bp':>9s} {'lag min':>8s} "
          f"{'LVR':>7s} {'LP fee':>7s} {'net':>7s} {'eq. TVL frac':>13s}")
    for row in res["lp_table"]:
        print(f"{pct(row['fx_vol'], 0):>7s} {row['volume_mult']:9d} "
              f"{row['range_bps']:9d} {row['lag_min']:8d} "
              f"{pct(row['lvr'], 2):>7s} {pct(row['lp_fee_yield'], 2):>7s} "
              f"{pct(row['net_margin'], 2):>7s} "
              f"{row['equilibrium_tvl_frac']:13.2f}")
    print("tail: one 500 bp centre-error event extracts ~1.59% of TVL "
          "(audit E4) vs base-case net margin above.")

    print("\nLimits: daily steps (intraday trigger overshoot is one "
          "day's move, not one hour's); HP re-enters after ruin and "
          "funding is paid on constant notional, so funding income in "
          "ruin paths is an upper bound; utilisation elasticity, churn, "
          "volume and jump parameters are declared scenarios, not "
          "measurements; LVR is the decided upper-bound anchor scaled, "
          "not a simulated pool; no FX-leg, oracle-failure, L1-fee, "
          "tax or demand-elasticity modelling. This simulator prices "
          "mechanisms under stated assumptions; it does not prove "
          "solvency, demand, or that any actor shows up.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--paths", type=int, default=1000,
                        help="paths per seed per scenario (2 seeds run)")
    parser.add_argument("--json", metavar="FILE",
                        help="also write full results as JSON")
    args = parser.parse_args()
    res = run(args.seed, args.paths)
    print_report(res)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
