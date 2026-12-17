# B10: bonded HP capacity registry and the small-vault mining-fee council

Date: 2026-12-17. Hard mode, slice B10, one coherent sub-slice
closed: the bonded Hedge Provider capacity registry DECISIONS.md
sections 21/25 named as prerequisite 1, plus the internal council
decision section 30 left open, implemented as a priced rule.
Emulation only: declared scenarios, test keys, a labelled fake
chain view in tests, no real funds, no network, no mainnet.

Code: `prototype/hp_capacity.py`, `prototype/mining_fee_pass_through.py`,
`scripts/council_small_vault_fees.py`, 20 tests in
`prototype/tests/test_hp_capacity.py`. Every council number is
measured by running the B8 integer-satoshi who-pays ledger
(conservation asserted on every path), scenario BTC price 100,000
currency units, 3% funding, 400 paths per stochastic cell.

## The council question and the numbers

Section 30: in a flat-price weekly-roll year at 20 sat/vB, miners
take 401 bp of a 10,000 vault's notional from the HP against its
240 bp funding share; the HP loses 161 bp before any BTC risk.
Three candidate answers were priced.

**A. Minimum vault notional — rejected as the answer.** Breakeven
is 16,701 at 20 sat/vB, 83,506 at 100, 250,519 at 300; a minimum
where the HP keeps even half its funding is double those, and the
0.25%/yr mining dial of section 22 implies 160,332 at 20 sat/vB
on the measured shapes. Worse, a minimum is set at one fee rate
and lived at another: a vault exactly breakeven at 20 sat/vB loses
its HP 960 bp/yr when the market goes to 100, and grandfathering
means the compliant vault stays while its HP bleeds or refuses the
roll — shrink by the back door. A hard minimum also excludes a
holder who would willingly pay the true cost, to protect an HP
who is still unprotected in a spike.

**C. Longer roll cycle — rejected for v1.0, reopening gate named.**
Flat price, 10,000 vault: 28-day rolls cut miners 403 → 107 bp at
20 sat/vB and the HP goes positive (+136 bp). But at 100 sat/vB
the 28-day HP still loses 282 bp: a longer cycle does not solve a
fee spike, it only moves the size at which the spike bites.
Stochastically (bear, ±30% trigger kept), 28 days raises the
probability of an out-of-range settlement in a year from 0.5% to
2.5% — the strike goes stale inside the trigger band, so the same
jump starts closer to the floor — with mean haircut 2.7 → 8.4 bp
and about 481 bp when it happens. The ABM checks the trigger
daily, which flatters long cycles most; a real trigger needs a
live keeper and a co-signing HP, and cycle length is also the
oracle maturity, funding settlement and keeper cadence, so a
small-vault cycle fragments all four. Trading a safety margin for
a fee saving that still fails in a spike is the wrong trade while
an answer exists that touches no safety parameter. Reopening gate:
measured trigger liveness and fee percentiles from a live testnet,
with the tail priced at the measured check interval, not daily.

**B. Capped mining-fee pass-through — adopted.** The holder
reimburses the HP's CET and roll mining fees at each roll, capped
at the fee rate in the HP's signed capacity commitment and agreed
at inception. Flat price, 10,000 vault, 20 sat/vB: HP −161 →
+237 bp/yr, holder 375 → 773 bp/yr all-in. At 100,000 the
surcharge is 40 bp; at 1,000 it is 3,983 bp, which is the honest
price of a weekly-rolled bilateral L1 vault at that size, quoted
before minting instead of subsidised by an HP who would not show
up. The cap is the mechanism: the HP co-signs the roll and
influences the fee paid, so above the cap every satoshi is the
HP's own — overpaying miners costs the party who chose the fee.
The funding transaction fee stays explicit inception terms, never
passed through. A holder who will not pay the surcharge settles
and supply shrinks (section 25); no L1 transaction shape changes,
because the surcharge is a settlement line at the roll.

Limits of the adopted answer, stated: total system cost is
unchanged — pass-through moves a fixed cost to the party who chose
the vault size, it does not make small vaults cheap, and retail
sizes still belong to batching/rollup designs gated by section 23.
Protection is only as good as the cap the HP offers and the holder
accepts; a low cap leaves spike risk with the HP, a high cap
quotes the holder a high worst case. Early rolls can add
settlements beyond the scheduled count: the cap bounds the rate,
never the count. No demand elasticity is modelled, so nothing here
proves a holder will pay 773 bp, only that an HP can rationally
offer the vault if one does.

This amends section 22(4): the inception minimum notional becomes
a quoted cost disclosure (projected surcharge in bp of notional,
before minting) rather than a hard gate, on the new B8/B10
numbers. Technical dust floors in the L1 terms are unchanged.

## The bonded capacity registry

A commitment is BIP340-signed over currency, class, capacity, bond
outpoint, validity, sequence and mining-fee cap, with an exact
field set. The bond UTXO is checked through an injected chain view
at registration and again at every reservation: unspent, owned by
the signing key, confirmed, worth at least the lock the capacity
implies (100% of notional for 2x, 200% for 1.5x). No chain view,
no registry. One outpoint backs at most one live commitment;
sequences are strictly increasing; revocation is signed and
grandfathers existing vaults. Utilisation is reserved over live
bonded capacity per currency and class; no live capacity is a
paused mint, not 0%. The funding rate of a reservation is the
post-reservation rate on the decided capped kink — marginal
demand pays the utilisation it creates — and beyond capacity the
mint pauses, never a fee past 12%.

What it does not prove: a bond UTXO on today's Bitcoin is proof of
funds at check time, not a slashable lock. The HP can move the
coins the block after any check; re-checking at reservation narrows
the window, it does not close it. The funded 2-of-2 vault output
remains the only collateral securing a holder, and an HP who
pledges to depress the rate and walks away pays in shown capital,
not in a slash. The bond covers the lock, not future top-ups. The
price argument must come from the authenticated oracle round in
the wired motor; the registry records the price used on every
check. Accounting a 1.5x offer does not wire the 1.5x vault.

## What remains in B10, exactly

1. Journaled accrual wiring: the kinked rate and the surcharge
   inside the engine/insurance journal, replay recomputing
   utilisation from registry state without widening the 800 bp
   governance-rate forgery check (section 25). The registry and
   rule now exist; the motor does not import them yet.
2. Signed spot field in the v2 oracle round, then the M8
   divergence fee (oracle front, exact field sets).
3. The 1.5x class across lifecycle CET grid, engine journal and
   L1 terms.
4. Regressions for the wiring above, once wired.

B10 stays partial. This round closed its first prerequisite and
its open council item, not the slice.
