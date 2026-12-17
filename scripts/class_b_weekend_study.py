#!/usr/bin/env python3
"""SOL-04 / C4 / G4 / M3 measurement (DECISIONS.md section 27).

Emulation, labelled: a 4,000,000-cent pool at rate 1 (CL and
stableswap 1,000,000 per side each, the decided 50/50 genesis),
a stale daily fixing, and one informed trader who knows the true
rate moved by delta and picks the best input on a 5,000-cent grid.
Profit is net output minus the true value of the input: exactly
what the pool and fee recipients together lose. Scenario deltas,
not an empirical volatility claim; no network fees, no second
trader, no recentring. A paused pool leaks 0 by construction and
also earns 0 -- the availability cost is stated in section 27,
never hidden here. Run: python3 scripts/class_b_weekend_study.py
"""
import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype"))
import amm  # noqa: E402

SATURDAY = int(datetime.datetime(2026, 12, 19, 12,
               tzinfo=datetime.timezone.utc).timestamp())
POOL_CENTS = 4_000_000


def pool(range_bps=50, surcharge=0, amplification=25,
         cl=1_000_000, ss=1_000_000):
    return amm.HybridAmm(
        "XXX", "USD", oracle_rate_num=1, oracle_rate_den=1,
        cl_base_cents=cl, cl_quote_cents=cl,
        cl_range_bps=range_bps, ss_base_cents=ss,
        ss_quote_cents=ss, ss_amplification=amplification,
        daily_fixing_pair=bool(surcharge),
        weekend_surcharge_bps=surcharge)


def best_profit(p, delta, step=5_000):
    """(profit_cents, amount_in) for the informed trader selling
    the depreciated leg into the stale pool; 0 if no input pays."""
    best = (0.0, 0)
    for amount in range(step, 2_000_001, step):
        try:
            q = p.quote(amm.BASE_TO_QUOTE, amount, now=SATURDAY)
        except amm.AmmError:
            break
        best = max(best, (q.net_out_cents - amount * (1 - delta),
                          amount))
    return best


REGIMES = {
    "status quo CL50/A25, 5bp": lambda: pool(),
    "+25bp surcharge": lambda: pool(surcharge=25),
    "+50bp surcharge": lambda: pool(surcharge=50),
    "weekend-widened CL200/A25 +50": lambda: pool(200, 50),
    "class-B shape CL200/A10, 55bp": lambda: pool(200, 50, 10),
    "class-B shape CL500/A10, 55bp": lambda: pool(500, 50, 10),
    "stableswap-only A10 +50": lambda: pool(50, 50, 10, 1_000,
                                            1_999_000),
}

if __name__ == "__main__":
    for delta in (0.005, 0.01, 0.02, 0.05, 0.10):
        print(f"true move {delta:.1%} against the stale fixing")
        for name, make in REGIMES.items():
            profit, amount = best_profit(make(), delta)
            print(f"  {name:34} leak {profit:9.0f}c "
                  f"({profit / POOL_CENTS:.3%} of pool) in={amount}")
        print(f"  {'class-B pause (section 27)':34} leak         0c "
              "(0.000% of pool), and 0 fees earned")
    for r in (50, 200, 500):
        q = pool(r).quote(amm.BASE_TO_QUOTE, 100_000, now=SATURDAY)
        print(f"honest 100,000c trade CL{r}: gross slippage "
              f"{(100_000 - q.gross_out_cents) / 10:.1f} bps")
