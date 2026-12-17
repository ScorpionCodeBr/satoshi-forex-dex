# B8 — Stress ABM with a complete who-pays ledger (2026-12-17)

Emulation only: declared scenarios, no real funds, no network.
Code: `scripts/who_pays_abm.py` (extends `scripts/abm_stress_sim.py`;
`simulate.py` untouched), tests `prototype/tests/test_who_pays_abm.py`
(12). Reproduce: `python3 scripts/who_pays_abm.py --paths 300`
(seed 20261217). Scenario BTC price 100,000 currency units — every L1
figure scales linearly with price and fee rate, inversely with vault
notional. Daily steps; funding constant per cell and paid after ruin
(HP income upper bound); supply constant.

## 1. L1 mining fees, from the actual transaction shapes

Vsize derived from the `prototype/sfd-vault/src/tx.rs` shapes and
pinned by test to the Rust-measured signed CET (154 vB): funding
2-in/3-out 255 vB (one P2TR input per side, change both sides;
declared), CET 154, floor CET 111, roll top-up 3-in/1-out 226, roll
withdrawal 2-in/2-out 212. CET + roll = 366–380 vB, bracketing the
whitepaper's ~370 vB budget. **The payer is the HP**: the CET fee
comes off the HP share (user pays only the floor shortfall), the roll
fee sits inside the HP top-up or comes out of the HP withdrawal;
funding shares are explicit caller terms (declared 50/50 here).

Consequence, measured in a flat-price weekly-roll year (52 rolls,
3% funding): miners take 403 bp of notional on a 10,000 vault at
20 sat/vB, against the HP's 240 bp funding share — **the HP loses
161 bp on a flat price before any BTC risk**. HP mining-fee
breakeven notional: 16,701 at 20 sat/vB / 3% funding; 6,263 at 8%;
83,506 at 100 sat/vB / 3%; 250,519 at 300 sat/vB / 3%. A 1,000 vault
pays miners 4,034 bp/yr at 20 sat/vB. Weekly L1 rolls are a
large-vault product; small vaults need batching/omnibus, longer
cycles, or a fee pass-through — the numbers do not allow pretending
otherwise.

## 2. Whole journey, payer per line

Flat year, 10,000 vault, 20 sat/vB, 3% funding (currency units):
holder pays funding 300.0 (20% fund / 80% HP), protocol roll fees
52.0 (1 bp weekly, 50% fund / 50% keeper), mint 10.0 + redeem 10.0
(60% fund / 40% LP), own funding-miner share 2.6 — total 374.5 bp.
HP pays miners 400.8 (CET 163.2 + rolls 235.0 + funding share 2.6).
Beside, not added: CET-grid tracking error is zero-mean, max 25 bp of
price per settlement at r=1; expected honest M8 divergence fee
0.08 bp per mint/redeem at 60% BTC vol, 6.0 bp at 120%. AMM exit
quoted on the real `prototype/amm.py` pool (TVL 1M, genesis
defaults): total cost 5.0 bp at 0.1% of TVL, 6.0 at 1%, 15.0 at 10%,
29.8 at 25%, 85.1 at 40% (slippage 80.1 + fee ~5).

## 3. Churn, fixed; time to the 5% fund

**Definition: churn c is one-way** — notional minted per year /
average supply; steady supply redeems the same c, so fee-bearing
volume is 2c·supply. The base ABM's "10x" was the two-way total
(c = 5); reading it one-way doubles mint/redeem income. Second
correction: the fund gets **60%** of mint/redeem fees (50% direct +
20% of the other half), not the 50% the base ABM credited.

Fund income per 100 supply/yr: 1.08 at c=1/swap 10x, 1.96 at
c=5/swap 50x, 2.56 at c=10/swap 50x (stability 0.60, roll 0.26 in
all). Time from empty to 5%, chained paths with draws, 300 paths:
base c=1/swap 10x median 3.86 y (92% within 10 y); c=5/swap 50x
2.33 y (99%); bear c=1/swap 10x median 4.97 y and only 62% within
10 y — a BTC-held fund in a bear market may simply never arrive.
Growth of supply would move the target away; not modelled.

## 4. Haircut beyond the fund (per 100 supply, fund 5% in BTC)

A 5% fund covers a 2x gap only to **−51.46%** (bisection, not a
quote); 10% buys only −52.62%. At −55% haircut 7.25 (recovery
92.25%); −60%: 17.50 (82.00%, a 48.8% fund would be needed); −70%:
38.00 (61.50%); −80%: 58.50 (41.00%). The 1.5x class (lock 2xN)
holds to −67.38%; −70% haircut 8.00, −80% 38.50. The fund is
deductible-plus-a-little, not gap insurance; the roll trigger and
the collateral class are the real protection, and any claim beyond
that is false.

## 5. HP under stress, all costs in (10,000 vault, 300 paths)

HP P&L is dominated by unhedged leveraged-long BTC exposure, not
mechanism fees — stated so the fee drag is read correctly. Base,
3% funding, 20 sat/vB: mean −0.2% of lock, median −3.9%, p5 −214%,
P(net<0) 51%, miners 3.95% of notional, gross top-ups mean 384% of
lock. At 100 sat/vB miners 19.8% of notional and mean −15.9% even
in base; 12% funding still leaves mean −8.7% at 100 sat/vB. Bear
3%/20: mean −82.5%, p5 −366%, top-ups 522% of lock. Bull 3%/20:
mean +121%. Out-of-range settlements ([0.5x, 2.0x] breached between
daily checks) occurred in 0.33% of bear paths, 0% elsewhere at
daily resolution — **no CET exists there on chain**; the model
clamps to the boundary split plus a fund draw and counts it. That is
an economic model of the intended outcome, not settlement proof.

## Conservation

Integer satoshis, every line payer → payee; asserts on every path:
sats sum to zero across user/HP/vault/fund/keeper/LP/miners/external,
currency flows sum to zero at contemporaneous prices, vault ends
empty. Fund compensation stays user cash and never subsidises the HP
top-up (the roll spends only CET outputs).

## Limits

Declared price/fee-rate/churn/volume scenarios, not measurements;
2x class in the ledger (1.5x in base ABM + haircut table); pro-rata
fund in the vault ledger with vault-attributable income only;
constant funding, no demand elasticity, no HP hedging cost or
capital cost, no tax. Nothing here proves demand, liquidity, or
that an HP shows up at these terms — section 1 says at small sizes
one rationally would not.
