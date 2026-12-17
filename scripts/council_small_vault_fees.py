#!/usr/bin/env python3
"""SFD B10 council: the small-vault mining-fee answer, with numbers.

DECISIONS.md section 30 (slice B8) left one internal council item
open inside B10: in a flat-price weekly-roll year at 20 sat/vB and
3% funding, miners take 401 bp of a 10,000 vault's notional from
the Hedge Provider against its 240 bp funding share, so the HP
loses 161 bp before any BTC risk. Which answer does v1.0 adopt --
a minimum vault notional, a mining-fee pass-through to the holder,
or a longer roll cycle with its wider gap exposure priced?

Every number here is measured by running the B8 integer-satoshi
who-pays ledger (scripts/who_pays_abm.py, conservation asserted on
every path) on the base ABM's declared scenarios, never by a vsize
shortcut quoted from memory. Emulation only: declared scenarios,
scenario BTC price 100,000 currency units, no real funds, no
network. L1 figures scale linearly with price and fee rate and
inversely with vault notional.

Honest limits, where the numbers are: the roll trigger is checked
daily in the ABM, which flatters every cycle length and the longer
ones most (a real trigger needs a live keeper and a co-signing HP);
out-of-grid settlements take the presigned per-vault tail split
(301 whole vault / 302 cap split) plus a fund draw and are
counted -- the split is wired, the roll continuation after a
tail is still an economic model (on chain: settle plus a fresh
vault), and none of it is settlement proof on a live chain;
2x class only; constant funding; no demand
elasticity, so "the holder pays X" never becomes "the holder will
pay X". This prices mechanisms; it does not prove anyone shows up.
"""

import argparse
import json
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))
import abm_stress_sim as abm  # noqa: E402
import who_pays_abm as w  # noqa: E402

FUNDING = 0.03
HP_FUNDING_BPS = 240          # 80% of 3%, DECISIONS.md 21


def _flat_events(rolls, cycle_days):
    return [(cycle_days, 1.0, 1.0, False)] * rolls \
        + [(1, 1.0, 1.0, True)]


def _reimbursable_ccy(ledger):
    """HP-paid CET + roll mining fees: exactly what the capped
    pass-through reimburses (the funding fee share is explicit
    inception terms and stays with the HP)."""
    return sum(sats * price / w.SATS
               for label, payer, payee, sats, price in ledger.lines
               if payer == "hp" and payee == "miners"
               and label in ("miner_cet", "miner_roll"))


def flat_year(notional=10_000, fee_rate=20, rolls=52, cycle_days=7):
    ledger, s = w.simulate_vault(_flat_events(rolls, cycle_days),
                                 notional, fee_rate, FUNDING)
    bp = lambda ccy: ccy / notional * 10_000  # noqa: E731
    reimbursable = _reimbursable_ccy(ledger)
    return {
        "notional": notional, "fee_rate": fee_rate, "rolls": rolls,
        "hp_net_bps_today": bp(s["hp_pnl_ccy"]),
        "holder_cost_bps_today": bp(-s["user_pnl_ccy"]),
        "miners_bps": bp(s["miners_ccy"]),
        "hp_mining_bps": bp(s["hp_miner_ccy"]),
        "reimbursable_bps": bp(reimbursable),
        # Pass-through at a cap at or above the market rate: the
        # holder reimburses the reimbursable line, nothing else
        # moves, so the two nets shift by exactly that line.
        "hp_net_bps_pass_through": bp(s["hp_pnl_ccy"] + reimbursable),
        "holder_cost_bps_pass_through":
            bp(-s["user_pnl_ccy"] + reimbursable),
    }


def minimum_notional_table():
    """Option A. A breakeven minimum leaves the HP zero margin
    before capital cost and BTC risk, and a minimum set at one fee
    rate is breached in spirit by the next fee spike -- with
    grandfathering (DECISIONS.md 22) the compliant vault stays and
    its HP bleeds or refuses the roll, which is section 25 shrink
    by the back door."""
    rows = {}
    for fee in (20, 100, 300):
        breakeven = w.hp_miner_breakeven_notional(fee, FUNDING)
        rows[f"fee{fee}"] = {
            "breakeven_notional": round(breakeven),
            # HP keeps half its funding share after miners:
            "notional_hp_keeps_half_funding": round(breakeven * 2),
            # Mining at or below the 0.25%/yr policy dial of
            # DECISIONS.md 22, on the measured shapes:
            "notional_mining_25bp": round(
                breakeven * HP_FUNDING_BPS / 25),
        }
    spike = flat_year(notional=round(
        w.hp_miner_breakeven_notional(20, FUNDING)), fee_rate=100)
    rows["breakeven_at_20_then_fee_100"] = {
        "notional": spike["notional"],
        "hp_net_bps": round(spike["hp_net_bps_today"], 1),
    }
    return rows


def cycle_table(paths=400, seed=20261217):
    """Option C, stochastic: same daily paths, scheduled cycle
    7/14/28 days, +-30% early-roll trigger kept and checked daily
    (the flattering assumption, labelled). A longer cycle saves
    scheduled rolls but lets the strike go stale inside the trigger
    band, so the same jump starts closer to the floor."""
    out = {}
    original = abm.ROLL_DAYS
    try:
        for name in ("base", "bear"):
            for cycle in (7, 14, 28):
                abm.ROLL_DAYS = cycle
                rng = random.Random(seed)
                rows = []
                for _ in range(paths):
                    events, _t, _m = abm.gen_events(
                        rng, abm.SCENARIOS[name])
                    _led, s = w.simulate_vault(events, 10_000, 20,
                                               FUNDING)
                    rows.append(s)
                haircuts = [r["haircut_ccy"] for r in rows
                            if r["haircut_ccy"] > 0]
                out[f"{name}_{cycle}d"] = {
                    "mean_rolls": round(statistics.mean(
                        r["rolls"] for r in rows), 1),
                    "miners_bps_mean": round(statistics.mean(
                        r["miners_ccy"] for r in rows), 1),
                    "p_out_of_range_year": round(sum(
                        r["out_of_range_settlements"] > 0
                        for r in rows) / paths, 3),
                    "haircut_bps_mean": round(statistics.mean(
                        r["haircut_ccy"] for r in rows), 1),
                    "p_haircut_year": round(len(haircuts) / paths, 3),
                    "haircut_bps_when_it_happens": round(
                        statistics.mean(haircuts), 0)
                    if haircuts else 0,
                }
    finally:
        abm.ROLL_DAYS = original
    return out


def run(paths=400):
    return {
        "scenario_price": w.P0, "funding": FUNDING,
        "tx_shapes_vb": w.TX_SHAPES,
        "today_and_pass_through_flat": [
            {k: (round(v, 1) if isinstance(v, float) else v)
             for k, v in flat_year(n, f).items()}
            for n in (1_000, 10_000, 100_000) for f in (20, 100)],
        "option_a_minimum_notional": minimum_notional_table(),
        "option_c_longer_cycle_flat": [
            {k: (round(v, 1) if isinstance(v, float) else v)
             for k, v in flat_year(10_000, f, rolls, days).items()}
            for rolls, days in ((52, 7), (26, 14), (13, 28))
            for f in (20, 100)],
        "option_c_longer_cycle_stochastic_10k_fee20":
            cycle_table(paths),
        "paths_per_cell": paths,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--paths", type=int, default=400)
    args = parser.parse_args()
    print(json.dumps(run(args.paths), indent=1))
