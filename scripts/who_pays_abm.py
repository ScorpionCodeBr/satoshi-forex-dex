#!/usr/bin/env python3
"""SFD B8: stress ABM with a complete who-pays ledger (emulation).

Extends ``scripts/abm_stress_sim.py`` (same declared Merton
jump-diffusion scenarios, roll rule and decided fee stack) with the
pieces V1_RULER.md slice B8 named as missing:

1. **L1 mining fees of every transaction**, from the actual
   transaction shapes built in ``prototype/sfd-vault/src/tx.rs``
   (vsize derived below and pinned against the Rust-measured CET),
   with the payer each builder actually charges: the CET fee comes
   off the HP share (the user pays only the shortfall at the floor,
   ``cet_effective_fee_sats``), the roll fee is inside the HP top-up
   or deducted from the HP withdrawal, and the funding fee shares
   are explicit caller terms (declared 50/50 here, never a hidden
   default of the builder).
2. **Whole-journey costs** mint -> hold -> roll -> redeem, direct
   and via an AMM exit quoted on the real ``prototype/amm.py``
   hybrid pool, plus CET-grid tracking error and the expected
   honest divergence (M8) fee from the base ABM.
3. **A fixed churn definition** (below) and time-to-target-fund
   measured on chained multi-year paths under churn/swap scenarios.
4. **Quantified haircut beyond the fund**, by gap, fund level and
   collateral class, with the exact gap at which a 5% fund runs out.
5. **Conservation**: the representative-vault simulation moves
   integer satoshis through a ledger where every line names payer
   and payee; asserts run on every path (sats sum to zero across
   all accounts, the vault ends empty, currency-valued flows sum
   to zero at contemporaneous prices).

Churn definition (the fix). ``churn`` c is ONE-WAY turnover:
c = (notional minted in a year) / (average supply), and in steady
supply the same c is redeemed, so fee-bearing mint+redeem volume is
``2 * c * supply``. The base ABM's "mint+redeem churn 10x supply/yr"
was the two-way total, i.e. c = 5 under this definition; reading it
as one-way would double mint/redeem income. Every number here states
c one-way. A second correction: the fund receives 60% of
mint/redeem fees, not 50% -- 50% direct plus the fund's 20% slice
of the other half under the decided 80/20/0 split (DECISIONS.md
sections 7-8, ``prototype/insurance.py`` unallocated split); the
LP receives the other 40%. The base ABM credited only the direct
50%, undercounting fund income.

Declared scenarios, not measurements: BTC starts at 100,000
currency units (a round scenario price so satoshi fees can be
expressed against notional; every L1 figure scales linearly with
price and fee rate and inversely with vault notional), fee rates
2/20/100/300 sat/vB, vault notionals 1k/10k/100k, funding held at
a stated constant rate, swap volume a stated multiple of TVL with
TVL = supply. No real funds, no network, fixed seeds.

Honest limits, stated where the numbers are: a settlement
outside [0.5x, 2.0x] now HAS a presigned per-vault CET -- the
enumerated tails 301 (strictly below the floor: the whole
vault, HP 0) and 302 (strictly above the cap: exactly the cap
split), ``lifecycle.outcome_for_price``; ``cet_for_price``
stays grid-only. This ABM's clamp to the boundary reproduces
that tail split (301 exactly the total; 302 ``round(side/2)``,
within 1 sat of the CET's round-half-up cap claim, the same
integer rounding the in-band rows carry), so the split is no
longer an invented model and no number moved when the tails
landed. What IS still a model is the continuation: a roll
from a tail is refused on chain (a tail carries no real
reopening price), so the real path is tail-settle plus a
fresh vault (funding transaction, mint fee, fresh terms and
an HP who agrees again), while this ABM reopens at the real
price paying the roll shape and protocol roll fee, plus the
fund draw below the floor. Such events are counted
(``out_of_range_settlements``, name kept for the JSON); their
frequency is the size of that continuation gap. The cohort
design still has no tails -- this ABM is the bilateral
per-vault vault, not a cohort. The
representative vault's fund is its pro-rata share starting at the
5% target with only vault-attributable income (no swap income), so
its draws are conservative; the aggregate time-to-target module
credits every income line. Daily steps, as the base ABM. Funding
is paid on constant notional even after ruin (upper bound on HP
income). This prices mechanisms under stated assumptions; it does
not prove demand, liquidity, or that any actor shows up.
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prototype"))
import abm_stress_sim as abm  # noqa: E402
import amm as amm_mod  # noqa: E402

SATS = 100_000_000
P0 = 100_000.0            # scenario BTC price, currency units
DUST = 330                # P2TR dust, tx.rs P2TR_DUST_SATS
MINT_REDEEM_BPS = 10
SWAP_BPS = 5
ROLL_PROTOCOL_BPS = 1     # of successor collateral per side, user pays
DEDUCTIBLE_BPS = 50
FUND_TARGET_FRAC = 0.05
FEE_RATES = (2, 20, 100, 300)          # sat/vB scenarios
VAULT_NOTIONALS = (1_000, 10_000, 100_000)


# ---------------------------------------------------------- tx shapes
def p2tr_vsize(n_inputs, n_outputs):
    """Exact vsize of a key-path-P2TR-only transaction.

    Stripped: 4 version + 1 vin count + 41/input (32 txid + 4 vout
    + 1 empty scriptSig + 4 sequence) + 1 vout count + 43/output
    (8 value + 1 script len + 34 P2TR script) + 4 locktime.
    Witness: 2 marker/flag + 66/input (1 item count + 1 len + 64
    Schnorr signature, SIGHASH_DEFAULT). Weight = 4*stripped +
    witness; vsize = ceil(weight/4). Counts assume < 253 inputs /
    outputs, true for every shape here. Pinned by test against the
    Rust-measured signed CET: 154 vB (tx.rs
    cet_size_is_measured_for_the_roll_cost_estimate_both_vaults).
    """
    stripped = 4 + 1 + 41 * n_inputs + 1 + 43 * n_outputs + 4
    witness = 2 + 66 * n_inputs
    return -(-(4 * stripped + witness) // 4)


# Shapes as built in prototype/sfd-vault/src/tx.rs. Funding input
# count is wallet-dependent; declared here as one P2TR input per
# side with change on both sides (more inputs cost ~58 vB each).
TX_SHAPES = {
    # funding_psbt: user+HP inputs -> funding + 2 change
    "funding_2in_3out": p2tr_vsize(2, 3),
    # cet_tx two-output (Rust-measured 154); refund is the same shape
    "cet_1in_2out": p2tr_vsize(1, 2),
    # cet_tx floor/dust single output
    "cet_floor_1in_1out": p2tr_vsize(1, 1),
    # roll_tx: user payout + HP payout + HP top-up -> funding
    "roll_topup_3in_1out": p2tr_vsize(3, 1),
    # roll_withdraw_tx: 2 payouts -> funding + HP withdrawal
    "roll_withdraw_2in_2out": p2tr_vsize(2, 2),
}


# ------------------------------------------------------------- ledger
class Ledger:
    """Integer-satoshi ledger; every line names payer and payee.

    Balances may go negative for external actors (cash they brought
    in). Conservation is structural -- a transfer debits and
    credits the same sats -- and is still asserted, together with
    the currency value of all flows at contemporaneous prices
    (each line is zero-sum at its own price, so the total is zero
    even though the vault's own currency balance carries the BTC
    price move)."""

    def __init__(self):
        self.lines = []       # (label, payer, payee, sats, price)
        self.balances = {}
        self._ccy = {}

    def transfer(self, label, payer, payee, sats, price):
        assert isinstance(sats, int) and sats >= 0, (label, sats)
        assert payer != payee and price > 0
        if sats == 0:
            return
        self.lines.append((label, payer, payee, sats, price))
        self.balances[payer] = self.balances.get(payer, 0) - sats
        self.balances[payee] = self.balances.get(payee, 0) + sats
        value = sats * price / SATS
        self._ccy[payer] = self._ccy.get(payer, 0.0) - value
        self._ccy[payee] = self._ccy.get(payee, 0.0) + value

    def balance(self, account):
        return self.balances.get(account, 0)

    def currency_pnl(self, account):
        """Realised currency P&L: every flow converted at the price
        of its own event (declared marking; holding the sats
        instead would add BTC exposure that is not the mechanism's
        P&L)."""
        return self._ccy.get(account, 0.0)

    def assert_conserved(self):
        assert sum(self.balances.values()) == 0, self.balances
        ccy = sum(self.currency_pnl(a) for a in self.balances)
        assert abs(ccy) < 1e-6, ccy
        for label, payer, payee, sats, _price in self.lines:
            assert label and payer and payee and sats > 0


def _sats_for(currency, price):
    return int(round(currency * SATS / price))


def _split_fee(ledger, label, payer, fee_sats, price, shares):
    """Split a fee by (payee, fraction) shares; rounding remainder
    to the first payee (the fund, as amm.split_fee_amount does)."""
    paid = 0
    amounts = []
    for _payee, frac in shares[1:]:
        amt = int(fee_sats * frac)
        amounts.append(amt)
        paid += amt
    ledger.transfer(label, payer, shares[0][0], fee_sats - paid, price)
    for (payee, _frac), amt in zip(shares[1:], amounts, strict=False):
        ledger.transfer(label, payer, payee, amt, price)


def grid_ratio(r):
    """Nearest CET grid step (301 steps, 0.5x..2.0x, 50 bp of P0),
    clamped to the boundary. Returns (ratio, out_of_range):
    outside the grid the clamp is the presigned tail split
    (301 below, 302 above; module docstring), not an invented
    one -- callers must still count it, because the roll
    continuation after a tail is modelled, not wired."""
    out = r < 0.5 or r > 2.0
    step = round((min(max(r, 0.5), 2.0) - 0.5) / 0.005)
    return 0.5 + 0.005 * step, out


# ------------------------------------------------- representative vault
def simulate_vault(events, notional=10_000.0, fee_rate=20,
                   funding_rate=0.03,
                   fund_start_frac=FUND_TARGET_FRAC):
    """One bilateral vault, mint to redeem, integer sats.

    ``events`` are base-ABM roll events (dt_days, r_cycle,
    price_rel, is_final) with P0 relative 1. The 2x class only
    (HP lock = notional; 1.5x is in the base ABM and haircut
    table). The fund is this vault's pro-rata
    share. Returns the ledger and a summary; conservation asserted
    before returning."""
    led = Ledger()
    n = float(notional)
    price = P0
    # Fund seed at target: external money, named as such.
    led.transfer("fund_seed", "external", "fund",
                 _sats_for(fund_start_frac * n, price), price)
    side = int(n * SATS / price)              # floor, as VaultTerms
    hp_side = side
    led.transfer("collateral_user", "user", "vault", side, price)
    led.transfer("collateral_hp", "hp", "vault", hp_side, price)
    # Funding mining fee, declared 50/50 explicit shares.
    fund_fee = TX_SHAPES["funding_2in_3out"] * fee_rate
    led.transfer("miner_funding_user_share", "user", "miners",
                 fund_fee - fund_fee // 2, price)
    led.transfer("miner_funding_hp_share", "hp", "miners",
                 fund_fee // 2, price)
    _split_fee(led, "mint_fee", "user",
               _sats_for(n * MINT_REDEEM_BPS / 10_000, price), price,
               (("fund", 0.60), ("lp", 0.40)))

    rolls = topups = withdraws = out_of_range = draws = 0
    haircut_ccy = 0.0
    hp_topup_ccy = 0.0
    day = 0
    last_roll_fee_day = -10**9
    for dt, r, price_rel, is_final in events:
        day += dt
        price = P0 * price_rel
        total = led.balance("vault")
        assert total == side + hp_side
        # Stability/funding for the cycle, holder pays, 20% fund /
        # 80% HP, valued at the roll price (declared timing).
        _split_fee(led, "funding", "user",
                   _sats_for(funding_rate * n * dt / abm.DAYS, price),
                   price, (("fund", 0.20), ("hp", 0.80)))
        # CET settlement on the real grid.
        r_grid, out = grid_ratio(r)
        out_of_range += bool(out)
        user_row = min(total, int(round(side / r_grid)))
        hp_row = total - user_row
        agreed = TX_SHAPES["cet_1in_2out"] * fee_rate
        if hp_row >= agreed + DUST:
            cet_fee = agreed
        else:  # floor/dust: single output, tx.rs effective fee
            cet_fee = min(max(TX_SHAPES["cet_floor_1in_1out"] * fee_rate,
                              hp_row), total - DUST)
        # Gross payouts, then the fee from who actually bears it:
        # HP share first, user only the floor shortfall (tx.rs).
        hp_fee_part = min(hp_row, cet_fee)
        user_fee_part = cet_fee - hp_fee_part
        user_in, hp_in = user_row - user_fee_part, hp_row - hp_fee_part
        led.transfer("cet_user_payout", "vault", "user", user_row, price)
        led.transfer("cet_hp_payout", "vault", "hp", hp_row, price)
        led.transfer("miner_cet", "hp", "miners", hp_fee_part, price)
        led.transfer("miner_cet_floor_shortfall", "user", "miners",
                     user_fee_part, price)
        assert led.balance("vault") == 0
        # Gap draw: user below notional net of the 50 bp deductible.
        shortfall = n - n * DEDUCTIBLE_BPS / 10_000 \
            - user_in * price / SATS
        if shortfall > 0 and r < 0.5:  # floor breached, not grid noise
            want = _sats_for(shortfall, price)
            pay = min(want, led.balance("fund"))
            if pay > 0:
                draws += 1
                # Stays user cash: the roll spends only the CET
                # outputs, so compensation never subsidises the
                # HP top-up.
                led.transfer("fund_gap_draw", "fund", "user", pay, price)
            haircut_ccy += max(0.0, shortfall - pay * price / SATS)
        if is_final:
            _split_fee(led, "redeem_fee", "user",
                       _sats_for(n * MINT_REDEEM_BPS / 10_000, price),
                       price, (("fund", 0.60), ("lp", 0.40)))
            break
        # Roll: reopen at this price. Protocol fee at most 1/7 days.
        rolls += 1
        if day - last_roll_fee_day >= 7:
            last_roll_fee_day = day
            _split_fee(led, "protocol_roll_fee", "user",
                       _sats_for(n * ROLL_PROTOCOL_BPS / 10_000, price),
                       price, (("fund", 0.50), ("keeper", 0.50)))
        side = int(n * SATS / price)
        hp_side = side
        need = side + hp_side
        # Shape decides the mining fee; the HP pays it either way
        # (inside the top-up, or out of the withdrawal).
        if user_in + hp_in < need + TX_SHAPES["roll_topup_3in_1out"] * fee_rate:
            roll_fee = TX_SHAPES["roll_topup_3in_1out"] * fee_rate
            topups += 1
        else:
            roll_fee = TX_SHAPES["roll_withdraw_2in_2out"] * fee_rate
            withdraws += 1
        led.transfer("roll_user_payout_in", "user", "vault", user_in, price)
        led.transfer("roll_hp_payout_in", "hp", "vault", hp_in, price)
        diff = need - (user_in + hp_in)
        if diff > 0:
            led.transfer("roll_hp_topup", "hp", "vault", diff, price)
            hp_topup_ccy += diff * price / SATS
        elif diff < 0:
            led.transfer("roll_hp_withdrawal", "vault", "hp", -diff, price)
        # On chain inside the top-up / out of the withdrawal; in the
        # ledger the HP pays the miners directly so the payer is a
        # named actor, never the vault.
        led.transfer("miner_roll", "hp", "miners", roll_fee, price)
        assert led.balance("vault") == need
    led.assert_conserved()
    assert led.balance("vault") == 0
    miner_ccy = led.currency_pnl("miners")
    return led, dict(
        rolls=rolls, topup_rolls=topups, withdraw_rolls=withdraws,
        out_of_range_settlements=out_of_range, fund_draws=draws,
        haircut_ccy=haircut_ccy, hp_topup_ccy=hp_topup_ccy,
        hp_pnl_ccy=led.currency_pnl("hp"),
        user_pnl_ccy=led.currency_pnl("user"),
        miners_ccy=miner_ccy,
        hp_miner_ccy=sum(sats * pr / SATS for _l, payer, payee, sats, pr
                         in led.lines if payer == "hp" and payee == "miners"),
        user_miner_ccy=sum(sats * pr / SATS for _l, payer, payee, sats, pr
                           in led.lines if payer == "user" and payee == "miners"),
        fund_pnl_ccy=led.currency_pnl("fund"),
        keeper_ccy=led.currency_pnl("keeper"),
        lp_ccy=led.currency_pnl("lp"),
        terminal_price_rel=events[-1][2])


# ------------------------------------------------------------ churn/fund
def fund_income_annual(churn_one_way, swap_multiple=50.0,
                       stability_rate=0.03, charged_rolls=52,
                       supply=100.0):
    """Fund income per year, every line with its payer.

    churn c one-way (see module docstring): mint+redeem volume
    2c*supply at 10 bp, fund 60%. Swap volume = multiple * TVL
    (TVL = supply declared) at 5 bp, fund 20%. Stability 20% of
    the rate on supply. Protocol roll fee 1 bp per charged roll
    (ceiling 52/yr), fund 50%. All paid by holders/traders; no
    line is minted from nothing."""
    lines = {
        "stability_share (holders)": 0.20 * stability_rate * supply,
        "mint_redeem_60pct (minters/redeemers)":
            0.60 * MINT_REDEEM_BPS / 10_000 * 2 * churn_one_way * supply,
        "swap_share (traders)":
            0.20 * SWAP_BPS / 10_000 * swap_multiple * supply,
        "roll_fee_share (holders)":
            0.50 * ROLL_PROTOCOL_BPS / 10_000 * charged_rolls * supply,
    }
    return lines


def time_to_target(scenario="base", churn_one_way=5.0,
                   swap_multiple=50.0, stability_rate=0.03,
                   years=10, paths=300, seed=20261217, supply=100.0):
    """Years for an empty BTC-held fund to first cover 5% of supply,
    on chained base-ABM years, with gap draws taken out on the way
    (2x class, 50 bp deductible). Income credited per roll cycle
    at the cycle price; protocol roll fee charged at most weekly.
    Returns distribution + fraction never reaching in the horizon.
    Supply constant: growth would move the target away, stated."""
    scen = abm.SCENARIOS[scenario]
    annual = fund_income_annual(churn_one_way, swap_multiple,
                                stability_rate, supply=supply)
    flow_annual = sum(v for k, v in annual.items()
                      if not k.startswith("roll_fee"))
    target = FUND_TARGET_FRAC * supply
    reached, draws_total = [], 0
    rng = random.Random(seed)
    for _ in range(paths):
        units = 0.0            # BTC units, P0 relative 1
        price_mult = 1.0
        day = 0
        last_fee = -10**9
        hit = None
        for _year in range(years):
            events, terminal, _m = abm.gen_events(rng, scen)
            for dt, r, price_rel, _f in events:
                day += dt
                price = price_mult * price_rel
                income = flow_annual * dt / abm.DAYS
                if day - last_fee >= 7:
                    last_fee = day
                    income += 0.50 * ROLL_PROTOCOL_BPS / 10_000 * supply
                units += income / price
                if r < 0.5:    # 2x floor breached
                    shortfall = supply * (1 - DEDUCTIBLE_BPS / 10_000) \
                        - 2 * supply * r
                    if shortfall > 0:
                        draws_total += 1
                        units -= min(units, shortfall / price)
                if hit is None and units * price >= target:
                    hit = day / abm.DAYS
            price_mult *= terminal
            if hit is not None:
                break
        if hit is not None:
            reached.append(hit)
    return dict(scenario=scenario, churn_one_way=churn_one_way,
                swap_multiple=swap_multiple,
                income_per_year=sum(annual.values()),
                income_lines=annual, paths=paths, horizon_years=years,
                frac_reached=len(reached) / paths,
                years_to_target=(abm.summarise(reached) if reached else None),
                mean_draws_per_path=draws_total / paths,
                no_draws_no_price_move_years=target / sum(annual.values()))


# ---------------------------------------------------------------- haircut
def haircut_row(gap, fund_frac=FUND_TARGET_FRAC, lock_multiple=1.0,
                supply=100.0):
    """Instant gap from a fresh vault: collateral (1+lock)*supply
    falls by ``gap``, the BTC-held fund falls with it, holders eat
    the 50 bp deductible first, the fund pays what it has, the rest
    is holder haircut. Mining fees excluded here (vault-size
    dependent; the ledger simulation includes them)."""
    r = 1.0 - gap
    collateral = (1.0 + lock_multiple) * supply * r
    user = min(supply, collateral)
    shortfall = max(0.0, supply * (1 - DEDUCTIBLE_BPS / 10_000) - user)
    fund_post = fund_frac * supply * r
    pay = min(shortfall, fund_post)
    haircut = shortfall - pay
    return dict(gap=gap, lock_multiple=lock_multiple, fund_frac=fund_frac,
                collateral_value=collateral, shortfall=shortfall,
                fund_post_gap=fund_post, fund_pays=pay,
                haircut=haircut,
                holder_recovery=(user + pay) / supply,
                fund_frac_needed=(shortfall / (supply * r) if r else math.inf))


def fund_exhaustion_gap(fund_frac=FUND_TARGET_FRAC, lock_multiple=1.0):
    """Smallest gap at which the fund no longer covers the shortfall
    (bisection on haircut_row, not a quoted constant)."""
    lo, hi = 0.0, 0.999
    if haircut_row(hi, fund_frac, lock_multiple)["haircut"] <= 0:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        if haircut_row(mid, fund_frac, lock_multiple)["haircut"] > 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


# ---------------------------------------------------------------- journey
def amm_exit_table(tvl_units=1_000_000,
                   sizes_frac=(0.001, 0.01, 0.05, 0.10, 0.25, 0.40)):
    """Slippage quoted on the real hybrid pool (genesis defaults:
    CL 50 bp, A=25, reserves split 50/50, rate 1), selling one
    currency for the other. Slippage is against the oracle rate,
    before the 5 bp swap fee; total is what the seller loses."""
    rows = []
    per_ccy = tvl_units * 100 // 2          # cents
    for frac in sizes_frac:
        pool = amm_mod.HybridAmm(
            "SATUSD", "SATEUR", oracle_rate_num=1, oracle_rate_den=1,
            cl_base_cents=per_ccy // 2, cl_quote_cents=per_ccy // 2,
            ss_base_cents=per_ccy - per_ccy // 2,
            ss_quote_cents=per_ccy - per_ccy // 2)
        amount = int(tvl_units * 100 * frac)
        q = pool.quote(amm_mod.BASE_TO_QUOTE, amount)
        rows.append(dict(
            size_frac_of_tvl=frac, amount_units=amount / 100,
            slippage_bps=(1 - q.gross_out_cents / amount) * 10_000,
            fee_bps=q.fee_cents / amount * 10_000,
            total_cost_bps=(1 - q.net_out_cents / amount) * 10_000,
            cl_share_of_input=q.cl_in_cents / amount))
    return rows


def journey_table(funding_rate=0.03, rolls=52):
    """Deterministic flat-price year (weekly rolls, price unchanged)
    so mechanism cost is isolated from BTC P&L: every line a holder
    or the HP pays, by vault size and fee rate. Grid tracking error
    and expected honest M8 are reported beside, not added in: the
    grid error is zero-mean (max 25 bp of price at r=1, i.e. up to
    ~25 bp of notional either way per settlement), M8 is an
    expectation from the base ABM."""
    rows = []
    events = [(7, 1.0, 1.0, False)] * rolls + [(1, 1.0, 1.0, True)]
    for notional in VAULT_NOTIONALS:
        for fee_rate in FEE_RATES:
            led, s = simulate_vault(events, notional, fee_rate,
                                    funding_rate)
            by_label = {}
            for label, payer, _payee, sats, price in led.lines:
                if label.startswith(("collateral", "cet_", "roll_user",
                                     "roll_hp_payout", "fund_seed",
                                     "roll_hp_withdrawal",
                                     "roll_hp_topup")):
                    continue
                by_label[(label, payer)] = by_label.get((label, payer), 0.0) \
                    + sats * price / SATS
            rows.append(dict(
                notional=notional, fee_rate=fee_rate,
                holder_cost_ccy=-s["user_pnl_ccy"],
                holder_cost_bps=-s["user_pnl_ccy"] / notional * 10_000,
                hp_net_ccy=s["hp_pnl_ccy"],
                hp_net_bps_of_notional=s["hp_pnl_ccy"] / notional * 10_000,
                miners_ccy=s["miners_ccy"],
                miners_bps_of_notional=s["miners_ccy"] / notional * 10_000,
                lines={f"{k[0]} [{k[1]} pays]": round(v, 4)
                       for k, v in sorted(by_label.items())}))
    return rows


def hp_miner_breakeven_notional(fee_rate, funding_rate=0.03, rolls=52):
    """Vault notional at which the HP's 80% funding share exactly
    covers the mining fees the builders charge the HP in a flat
    weekly-roll year (scenario price; scales linearly with price
    and fee rate). Below it the HP loses money on a flat price
    before any BTC risk or capital cost. Measured by running the
    ledger, not by a vsize shortcut."""
    events = [(7, 1.0, 1.0, False)] * rolls + [(1, 1.0, 1.0, True)]
    _led, s = simulate_vault(events, 100_000, fee_rate, funding_rate)
    return s["hp_miner_ccy"] / (0.80 * funding_rate)


# ------------------------------------------------------------------- run
def run(seed=20261217, paths=300):
    out = dict(seed=seed, paths_per_scenario=paths, tx_shapes_vb=TX_SHAPES,
               scenario_price=P0, scenarios={})
    for idx, (name, scen) in enumerate(abm.SCENARIOS.items()):
        cells = {}
        for funding in (0.03, 0.08, 0.12):
            for fee_rate in (20, 100):
                cells[f"funding{funding:.0%}_fee{fee_rate}"] = []
        rng = random.Random(seed * 1_000_003 + idx * 10_007)
        event_sets = [abm.gen_events(rng, scen)[0] for _ in range(paths)]
        for events in event_sets:
            for funding in (0.03, 0.08, 0.12):
                for fee_rate in (20, 100):
                    _led, s = simulate_vault(events, 10_000, fee_rate,
                                             funding)
                    cells[f"funding{funding:.0%}_fee{fee_rate}"].append(s)
        scen_out = {}
        for cell, rows in cells.items():
            hp = [r["hp_pnl_ccy"] / 100 for r in rows]   # % of 10k lock
            scen_out[cell] = dict(
                hp_pnl_pct_of_lock=abm.summarise(hp),
                prob_hp_net_negative=abm.frac(hp, lambda v: v < 0),
                miners_pct_of_notional=abm.summarise(
                    [r["miners_ccy"] / 100 for r in rows]),
                hp_miner_pct_of_notional=abm.summarise(
                    [r["hp_miner_ccy"] / 100 for r in rows]),
                hp_pnl_ex_miner_pct_of_lock=abm.summarise(
                    [(r["hp_pnl_ccy"] + r["hp_miner_ccy"]) / 100
                     for r in rows]),
                mean_rolls=sum(r["rolls"] for r in rows) / len(rows),
                mean_out_of_range=sum(r["out_of_range_settlements"]
                                      for r in rows) / len(rows),
                prob_any_out_of_range=abm.frac(
                    rows, lambda r: r["out_of_range_settlements"] > 0),
                haircut_pct_of_notional=abm.summarise(
                    [r["haircut_ccy"] / 100 for r in rows]),
                hp_topup_pct_of_lock=abm.summarise(
                    [r["hp_topup_ccy"] / 100 for r in rows]))
        out["scenarios"][name] = scen_out
    out["journey_flat_year"] = journey_table()
    out["hp_miner_breakeven_notional"] = {
        f"fee{f}_funding{r:.0%}": hp_miner_breakeven_notional(f, r)
        for f in FEE_RATES for r in (0.03, 0.08, 0.12)}
    out["amm_exit"] = amm_exit_table()
    out["honest_m8"] = [abm.honest_divergence_cost(0.60),
                        abm.honest_divergence_cost(1.20)]
    out["time_to_target"] = [
        time_to_target(scenario=sc, churn_one_way=c, swap_multiple=sw,
                       paths=min(paths, 300), seed=seed)
        for sc, c, sw in (("base", 0.5, 10), ("base", 1, 10),
                          ("base", 1, 50), ("base", 2.5, 50),
                          ("base", 5, 50), ("base", 10, 50),
                          ("bear", 1, 10), ("bear", 5, 50),
                          ("bull", 1, 10))]
    out["haircut"] = [haircut_row(g, f, lock)
                      for lock in (1.0, 2.0) for f in (0.05,)
                      for g in (0.50, 0.515, 0.55, 0.60, 0.65, 0.70, 0.80)]
    out["haircut_fund_levels_60pct_gap"] = [
        haircut_row(0.60, f) for f in (0.0, 0.025, 0.05, 0.10, 0.20)]
    out["fund_exhaustion_gap"] = {
        f"fund{f:.1%}_lock{lock}": fund_exhaustion_gap(f, lock)
        for f in (0.025, 0.05, 0.10) for lock in (1.0, 2.0)}
    out["churn_income"] = {
        f"c={c}": fund_income_annual(c) for c in (0.5, 1, 2.5, 5, 10)}
    return out


def print_report(res):
    print("SFD B8 who-pays stress ABM (emulation; declared scenarios, "
          f"seed {res['seed']}, {res['paths_per_scenario']} paths/scenario, "
          f"BTC scenario price {res['scenario_price']:,.0f})")
    print(f"tx vsize (tx.rs shapes): {res['tx_shapes_vb']}")
    for name, cells in res["scenarios"].items():
        print(f"\n=== {name}: HP 2x, 10k vault, 1 year, all costs in")
        for cell, c in cells.items():
            hp = c["hp_pnl_pct_of_lock"]
            print(f"  {cell:22s} HP net %lock mean {hp['mean']:7.2f} "
                  f"med {hp['median']:7.2f} p5 {hp['p5']:7.2f} "
                  f"P(<0) {c['prob_hp_net_negative']:.1%} | miners "
                  f"{c['miners_pct_of_notional']['mean']:.3f}%N | rolls "
                  f"{c['mean_rolls']:.1f} | P(tail 301/302) "
                  f"{c['prob_any_out_of_range']:.2%} | haircut mean "
                  f"{c['haircut_pct_of_notional']['mean']:.3f}%N p95 "
                  f"{c['haircut_pct_of_notional']['p95']:.2f} | topups "
                  f"mean {c['hp_topup_pct_of_lock']['mean']:.0f}%lock")
    print("\n=== Flat-price journey year (52 weekly rolls): holder cost "
          "/ HP net / miners, bps of notional")
    for r in res["journey_flat_year"]:
        print(f"  N={r['notional']:>7,} fee {r['fee_rate']:>3} sat/vB: "
              f"holder {r['holder_cost_bps']:8.1f} bp  HP "
              f"{r['hp_net_bps_of_notional']:8.1f} bp  miners "
              f"{r['miners_bps_of_notional']:8.1f} bp")
    print(f"  HP mining-fee breakeven notional: "
          f"{ {k: round(v) for k, v in res['hp_miner_breakeven_notional'].items()} }")
    print("\n=== AMM exit (real pool quote, TVL 1M): size / slippage / "
          "fee / total bp")
    for r in res["amm_exit"]:
        print(f"  {r['size_frac_of_tvl']:.1%} of TVL: slippage "
              f"{r['slippage_bps']:.2f} fee {r['fee_bps']:.2f} total "
              f"{r['total_cost_bps']:.2f} bp (CL took "
              f"{r['cl_share_of_input']:.0%} of input)")
    print("\n=== Time to 5% fund from empty (c = one-way churn)")
    for t in res["time_to_target"]:
        y = t["years_to_target"]
        print(f"  {t['scenario']:4s} c={t['churn_one_way']:<4} swap "
              f"{t['swap_multiple']:.0f}x: income {t['income_per_year']:.2f}"
              f"/yr per 100, reached {t['frac_reached']:.0%} in "
              f"{t['horizon_years']}y"
              + (f", median {y['median']:.2f}y p5 {y['p5']:.2f} "
                 f"p95 {y['p95']:.2f}" if y else "")
              + f" | no-draws/flat {t['no_draws_no_price_move_years']:.2f}y")
    print("\n=== Haircut beyond the fund (fund 5%, per 100 supply)")
    for r in res["haircut"]:
        print(f"  lock {r['lock_multiple']:.0f}xN gap -{r['gap']:.1%}: "
              f"shortfall {r['shortfall']:.2f} fund post "
              f"{r['fund_post_gap']:.2f} haircut {r['haircut']:.2f} "
              f"recovery {r['holder_recovery']:.2%} fund needed "
              f"{r['fund_frac_needed']:.1%}")
    print(f"  exhaustion gaps: "
          f"{ {k: (round(v, 4) if v else v) for k, v in res['fund_exhaustion_gap'].items()} }")
    print("\nLimits: see module docstring. Out-of-grid settlements take "
          "the presigned tail split (301 whole vault / 302 cap split) "
          "and are counted; the roll continuation after a tail is "
          "modelled (on chain it is settle plus a fresh vault). "
          "Scenario price/fee rates/churn/volume are declared, "
          "not measured; supply constant; funding constant per cell "
          "and paid after ruin (HP income upper bound); daily steps.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--paths", type=int, default=300)
    parser.add_argument("--json", metavar="FILE")
    args = parser.parse_args()
    res = run(args.seed, args.paths)
    print_report(res)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
