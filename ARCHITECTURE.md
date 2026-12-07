# Satoshi Forex DEX — Architecture (v0.1)

Design only. No code is deployed, no mainnet, no audit yet.

## Overview

Three layers, same as Satoshi Dollar, plus a fourth: the Forex DEX.

```
User wallet (BTC L1 + rollup wallet)
   |
   | locks BTC in DLC vault (Taproot 2-of-2, per currency X)
   v
DLC Vaults — Bitcoin L1, one vault family per currency X
  - User locks C = M / P0(X) BTC, Hedge Provider locks C BTC
  - Oracle set signs BTC/X price (direct, or BTC/USD x USD/X cross)
  - Payout split is deterministic from P0, P1, C
   |
   | ZK proof of lock (BitVM2-anchored, proof only, no custody)
   v
ZK Rollup (EVM-equivalent, e.g. Alpen Strata / Citrea style)
  - SATX mint / redeem / rollover engine (immutable, per currency)
  - BULL2 accounting for hedge providers (per vault)
  - Per-currency insurance fund accounting
  - Forex DEX: AMM pools (SATX/SATY) + mint/redeem router
   |
   v
SATX tokens (on the rollup)
  SATUSD, SATEUR, SATBRL, SATJPY, SATGBP, ...
  Bridgeable only by burning on the rollup and proving it on L1.
  The rollup never holds user BTC.
```

## Components

### 1. DLC vault (per currency)

Identical to the SATD vault, parameterized by currency X:

- Entry price `P0(X)` = BTC/X, 1-hour TWAP at mint.
- Range `[0.5x, 2.0x] P0`, roll every 7 days, early roll at ±30%.
- Payout: user `M / P1`, HP `2C - M / P1`.
- One vault family per currency. Vaults for different currencies are
  independent: a BTC/BRL crash does not touch a SATEUR vault, and
  insurance funds are per currency (WHITEPAPER.md §7).

### 2. Oracle

- **7 independent oracles**, different organizations, infrastructure,
  jurisdictions. **5-of-7 FROST** threshold Schnorr; 6-of-7 in stress
  (BTC moves >20% in 1 hour).
- **BTC/USD:** median of Binance, Coinbase, Kraken, Bitstamp spot.
- **BTC/X (liquid X):** direct BTC/X spot from the same set plus a
  local exchange where the pair is liquid.
- **BTC/X (thin X):** `BTC/USD × USD/X`, where USD/X is the median of
  the central-bank reference rate (ECB, Fed H.10, BCB PTAX, …) and two
  commercial FX feeds. Outlier rejection 0.5% for crosses, 1% for BTC.
- **TWAPs:** 1 hour for settlement/roll; 5 minutes for AMM re-centring.
- Oracle identities, keys, and feeds are public. Anyone can verify a
  signature against the published price.

### 3. Rollup engine (immutable)

Per currency, the same engine as SATD:

- `mint(M, X)`: verify L1 lock proof → mint `M` SATX minus 0.10%.
- `redeem(M, X)`: burn SATX → close vault at TWAP → pay `M / P` BTC
  minus 0.10%. Redemption never pauses except the short automatic
  circuit breaker after an extreme oracle move.
- `roll(X)`: settle at `P1`, open a new DLC at `P0 = P1`, every 7 days
  or at ±30%.
- `forceExit`: if the sequencer censors a user, submit a forced-exit
  transaction on L1 with a BitVM2 / ZK proof of DLC ownership.
  Exit window: 7 days.

No admin key, no upgrade proxy, no pause controlled by a company.
Parameters are fixed at deployment; supply caps are in immutable code
per phase, per currency.

### 4. Forex DEX

Two execution paths, one router:

**a) Mint/redeem router (backstop, always available).**
`swapViaVault(A, X -> Y)`: burn SATX → BTC → mint SATY at the oracle
cross `P_Y / P_X`. Fee 0.20% total. No pool needed, so it works for
any pair, including pairs with no pool. It is also the arbitrage bound:
a pool quoting worse than this rate (after fees) gets arbitraged.

**b) AMM pools (fast path).**
Concentrated-liquidity SATX/SATY pools, centred on the oracle cross
rate, re-centred automatically as the 5-minute TWAP moves. Fee 0.05%.
One rollup transaction, atomic. Liquidity providers earn the fee;
their risk is the peg risk of the two tokens, not directional FX risk
beyond that. Pool ranges are narrow by design (stablecoin pairs move
slowly), so capital efficiency is high.

The router picks the cheapest path for the requested size: AMM for
small/medium swaps inside pool depth, mint/redeem for large swaps or
pairs with no pool. The user sees the quote and the path before
confirming; the router never silently switches to a worse path.

**c) Forwards (Phase 4).**
DLC with a future settlement date (7 / 30 / 90 days). Hedger and HP
both fully collateralize at inception; no margin calls. Settlement at
the oracle price on the maturity date, with rolls if the move exceeds
±30% before maturity. Premium set by HP competition per maturity.

## Data flow — a EUR → BRL swap (AMM path)

```
User: 10,000 SATEUR
  -> Router quotes: oracle EUR/BRL 5.832, pool depth OK, fee 0.05%
  -> 1 rollup tx: 10,000 SATEUR in, 58,290.84 SATBRL out
  -> Atomic: both legs complete together, or neither does
  -> No BTC moves, no vault opens or closes, no bank involved
```

## Data flow — a EUR → BRL swap (mint/redeem path)

```
User: 10,000 SATEUR
  -> Burn SATEUR, vault closes at BTC/EUR TWAP -> 0.12 BTC
  -> Mint SATBRL with 0.12 BTC at BTC/BRL TWAP -> 58,320 gross
  -> Fees 0.10% + 0.10% -> 58,203.42 SATBRL net on 58,320 gross (see simulate.py)
  -> 2 vault operations, always available, no pool needed
```

Note: the exact mint/redeem net depends on whether fees are taken in
SATX on each leg; `simulate.py` implements the whitepaper convention
(redeem fee on the BTC leg, mint fee on the SATY leg) and prints the
number. Do not quote a mint/redeem net from memory — run the script.

## Security properties (and non-properties)

- The rollup holds **no BTC**. It holds accounting only.
- A payout still needs the oracle signature and the DLC script
  conditions, even if the rollup operator is malicious.
- A censored user can force-exit to L1 in 7 days.
- The oracle set is the residual trust point, for every currency at
  once on BTC/USD, and per currency on the FX cross. See RISKS.md.
- This architecture has **not** been audited. Treat it as a design to
  be broken, not as a system to trust with funds.

## Open decisions

- Rollup: Alpen Strata vs Citrea vs custom BitVM2 rollup.
- AMM: oracle-re-centred concentrated liquidity (proposed) vs
  Curve-style stableswap invariant. Needs a simulation shoot-out.
- BULL2: tradable per currency, one token across currencies, or
  internal accounting only?
