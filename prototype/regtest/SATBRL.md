# SATBRL regtest rehearsal (v1.0 slice A11)

`rehearse_satbrl.py` funds, settles and rolls the pinned
prototype SATBRL vault (R$ 10,000 mint at the R$ 513,000.00 live
spot median a mint binds to; 1,949,317 sats per side, 3,898,634
total) on a throwaway regtest bitcoind under real consensus
rules. Prices are synthetic regtest prices, never market data or
a PTAX publication; the settlement/roll price still comes through
the real PTAX-midpoint leg (`prototype/oracle/brl_leg.py`, both
sides required, DECISIONS.md section 20, 0.5% cross halt).

1. **-30% (step 40), top-up roll.** Synthetic BTC/USD $63,000 x
   synthetic PTAX midpoint 5.70 = fix R$ 359,100.00. A
   cross-divergent leg halts and selects no price; the step-40
   CET adapted with the step-41 attestation is rejected by
   consensus. The attested CET confirms paying user 2,784,740 /
   HP 1,113,694 sats (200-sat CET fee from the HP share); the
   roll spends both payouts plus an HP top-up UTXO into the
   reopened vault (5,569,478 sats). Gross top-up 1,670,845; HP
   outlay 1,671,244 = top-up + 200 CET fee + 200 roll fee - the
   user's 1-sat rounding excess.
2. **+30% (step 160), withdrawal roll.** Synthetic BTC/USD
   $117,000 x the same midpoint = fix R$ 666,900.00. The CET
   confirms paying user 1,499,475 / HP 2,398,959 net; the two
   payouts alone fund the reopened vault (2,998,950 sats) and
   the HP withdrawal is exactly 899,284 sats = gross HP excess
   899,684 + user excess 0 - 200 CET fee - 200 roll fee.

Both signed rolls pass their secret-free receiving gate in Rust
before any hex is emitted. Run:

```
python3 prototype/regtest/rehearse_satbrl.py
```

Exit code 0 only if all 23 checks pass (verified 2026-12-17,
Bitcoin Core 32.1 regtest). Limits: the attestation is the A3
rehearsal test oracle, not a threshold set (A9) or a signed
price round (A10); the synthetic fixes land exactly on grid
steps, while a real fix generally quantizes to the nearest 0.5%
CET; one miner-paid funding output, so separate party
contributions and setup exchange are not proved here. Nothing
about Signet, live feeds, liquidity or a real peg follows. No
mainnet, no real funds, no token.
