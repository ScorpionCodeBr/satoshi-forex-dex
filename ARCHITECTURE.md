# Satoshi Forex DEX — Architecture (v0.3.0)

Design only. No code is deployed, no mainnet, no audit yet.

> **Dated superseding note, 2026-12-17 (C7 finding).** The body below
> is v0.3.0 text, two generations behind: no cohort buckets, no tail
> CETs, no Tier-1 bilateral v1.0 scope as decided, and this file is
> still English-only. What governs today is `V1_RULER.md` (35/37 =
> 94.6% of v1.0 beside 40.8% of the full vision; C7/C8 open,
> `GATES_C7_C8.md`), `DECISIONS.md` through section 38 and
> `CHANGELOG.md` (design 0.10.0); where they disagree with this body,
> they win. The rewrite is a named open C7 item — this note is not it,
> and the body is deliberately not renumbered. NOT a product: adoption
> zero, no live liquidity, real stability/peg unproven.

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
ZK Rollup (EVM-equivalent; decided Phase 2 target: Citrea,
  DECISIONS.md §1 — rollup-agnostic interface kept)
  - SATX mint / redeem / rollover engine (immutable, per currency)
  - BULL2 one per currency and class, tradability gated on the omnibus HP pool (DECISIONS.md §2 as amended by §21; Phase 2)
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
  jurisdictions. Threshold Schnorr under **two distinct FROST group
  keys**: normal 5-of-7 and stress 6-of-7 (BTC moves >20% in 1 hour),
  each tier with its own disjoint CET grid and a fresh per-vault-event
  nonce DKG — one key cannot prove signer count, and a FROST aggregate
  cannot complete a pre-signed CET (PHASE1_PLAN.md WP7). Asymmetric
  absolute locktimes (2026-12-17): stress CETs final at maturity,
  normal CETs at maturity+3,600 s — a one-hour L1 priority window for
  6-of-7, not absolute enforcement (after the window 5-of-7 is valid
  again if no stress CET confirmed; absolute enforcement post-v1.0).
  Floor CET: dust HP output omitted, user gets 2C minus the fee
  shortfall, relayable and regtest-confirmed.
- **BTC/USD:** median of Binance, Coinbase, Kraken, Bitstamp spot.
- **BTC/X (liquid X):** direct BTC/X spot from the same set plus a
  local exchange where the pair is liquid.
- **BTC/X (thin X):** `BTC/USD × USD/X`, where USD/X is the median of
  the central-bank reference rate (ECB, Fed H.10, BCB PTAX, …) and two
  commercial FX feeds. Outlier rejection 0.5% for crosses, 1% for BTC.
- **TWAPs:** 1 hour for settlement/roll, shortened to 15 minutes in a
  stress hour (>20% move, DECISIONS.md §3); 5 minutes for AMM
  re-centring.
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
Hybrid SATX/SATY pools (decided 2026-12-07; genesis parameters
DECISIONS.md §§8–11): oracle-re-centred concentrated liquidity as the
primary leg (genesis range 50 bps half-width, volatility-scaled),
stableswap fallback (A = 25), mint/redeem as final backstop; genesis
reserves 50% CL / 50% stableswap; fee 0.05%, split 80/20/0
LP/insurance/protocol until the insurance fund reaches its 5% target.
Centred on the oracle cross rate, re-centred on the 5-minute TWAP
(25 bp soft trigger, 24 h maximum centre age, DECISIONS.md §11).
During a circuit breaker, swaps and LP deposits pause until a
stress-tier re-centring (DECISIONS.md §10); withdraw and fee claims
never pause. One rollup transaction, atomic.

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

## Decisions — decided and still open

Decided (DECISIONS.md §§1–20; parameter index `spec/params.json`):

- Rollup: **Citrea** is the Phase 2 target (§1), with recorded
  re-evaluation gates; the rollup-agnostic interface is kept.
- BULL2: **tradable, one token per currency**, 1:1 against funded
  vaults, Phase 2 (§2). Token transfer does not transfer DLC
  counterparty keys (recorded moral-hazard limit).
- Oracle lag: 15-minute TWAP in stress hours (§3); authenticated
  transport before share resharing (§6); PTAX exact midpoint (§20).
- Protocol roll fee: 1 bp, user pays, 50% insurance / 50% keeper,
  0.52%/year ceiling (§5).
- AMM: hybrid adopted; A = 25, CL range 50 bps vol-scaled, fee split
  80/20/0, reserves 50/50 (§§8–9); breaker swap pause until a
  stress-tier re-centring (§10); re-centring cadence, keeper pay and
  partial enforcement (§§11, 14–15); insurance claim/draw/haircut
  rules (§§12–13, 16–19).

Still open: only the short list in `DECISIONS_PENDING.md` (internal
council decisions with numbers, each with its trigger). The
HP-economics redesigns once listed here were decided in
DECISIONS.md sections 21-23 (capped funding, no BTC tranche,
Tier-1 bilateral with fungible Tier 2 a post-v1.0 limit);
deployment/audit/launch and absolute L1 enforcement of the stress
tier are honest post-v1.0 limits in `V1_RULER.md`, not open
decisions waiting on anyone.
