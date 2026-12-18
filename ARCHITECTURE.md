# Satoshi Forex DEX — Architecture (0.11.1)

Portuguese: [ARCHITECTURE.pt-BR.md](ARCHITECTURE.pt-BR.md)

Rewritten for design 0.10.0 (2026-12-17), stitched to 0.11.0 at the
closing council (2026-12-18, DECISIONS 53); 0.11.1 the same day is a
patch with no architecture change (measured hosted dispatches, one
minor WP5 refusal fix, `docs/ci-and-verification.md` section 3). **37/37 v1.0 slices = 100%,
beside 40.8% of the full Phases 0–5 vision** (`V1_RULER.md`,
`GATES_C7_C8.md`; DECISIONS 53 condition met -- the first hosted push
was unrunnable and C7 reopened at 36/37, then the corrected push at
`17d4fe4` was green in both workflows). Design, motor and simulations, **NOT a product** —
adoption zero, no live liquidity, real stability/peg unproven, no token,
no mainnet, no independent audit. Mainnet only on the owner's new express
decision. Where this file and `V1_RULER.md` / `DECISIONS.md` disagree, they
win. Company and venue names are kept out by the author's convention; the
decision record names what it decided.

## 1. Overview — what is built, emulated, and not built

```
User key ──┐
           ├─ Bilateral Taproot DLC vault (Bitcoin L1)      BUILT (test nets)
HP key ────┘    303 CETs a tier (301 grid + tails 301/302)
                or cohort 5,501 buckets a tier
                + timelocked refund, roll shapes
                     ▲ attestation (one reveal)
        ┌────────────┼──────────────────┐
  single oracle   threshold 5/7+6/7   cohort event
  Signet+regtest  regtest/emulation   emulation
                     │
   Engine · insurance ledger · cap · auto-roll · AMM · router · forwards
                     EMULATION, one process, ledger numbers
                     │
   Fungible SATX · omnibus · rollup mint/redeem · uninsured fund carrier (impossible) · mainnet
                     POST-v1.0 LIMIT, not built
```

v1.0 (DECISIONS.md section 23) is the top two rows for USD/EUR/BRL. There
is no rollup in v1.0, no token, and nothing holds user bitcoin except the
2-of-2 vault output itself.

## 2. The vault (L1)

- Terms: face `M`, entry `P0` (1-hour TWAP), class 2x (`C+C`, band
  [0.5x, 2.0x]) or 1.5x (`C+2C`, floor `P0/3`, cap 2.0x), 7-day roll,
  ±30% early trigger. Integer sats throughout; conservation asserted per
  outcome.
- Outcomes: enumerated-outcome DLC, not digit decomposition. The outcome
  message binds (vault id, step, price_bps, user sats, HP sats); adaptor
  point `T_m = R + e_m*P`; the oracle reveals exactly one `s_m`.
  **303 CETs a tier**: 301-step grid plus tail 301 (below floor: whole
  vault to the user) and 302 (above cap: exactly the cap split), sentinel
  `price_bps`, continuous at both boundaries (DECISIONS.md section 37;
  numbers in `WHITEPAPER.md` section 3.2). Pre-tail announcements fail
  closed by set id. A roll from a tail is refused by name.
- Refund: timelocked, each side's own collateral, the exit for oracle
  silence only. The drivers' 86,400 s grace is the builder floor since
  2026-12-17 (DECISIONS.md section 40); shorter locktimes refuse by name
  on all three paths.
- Fees: existing rule per outcome (301 single output, fee off the user;
  302 fee off the HP share); plain v2 CPFP bump builder with mandatory cap
  (section 29), no live auto-bump driver.
- Code: Rust `sfd-vault` (terms, grid, Taproot transaction set, adaptor
  signatures, secret-free verifiers, cohort transaction layer) with a
  cross-language vector against the Python lifecycle.

## 3. Attestation paths

### 3.1 Single oracle

One key, TWAP rounds, cross halt, nonce registry. Signet USD/EUR settled
(block 335268, pre-tail); tails regtest-confirmed 19/19, consensus refusing
the floor/cap secret on the tail. Refusal or timeout at a roll settles the
attested CET alone. Trust: that one key, totally.

### 3.2 Threshold

Seven operators, **two distinct FROST group keys** — normal 5-of-7, stress
6-of-7 (>20% in 1 hour) — disjoint CET grids, fresh per-vault-event nonce
DKG, dealerless Joint-Feldman DKG (bias limit declared), leaderless
signed-evidence flood transport (section 31), bulletin board, QC safety.
Stress CETs final at maturity, normal at maturity+3,600 s: a one-hour
priority window, not absolute enforcement. Actual shares completed both
tier CETs on regtest (21/21), and both tails in both tiers since (49/49, actual DKG shares, mocktime); v2 signed round produced, consumed
fail-closed by the engine, signed per-operator over loopback. Boundaries:
one process held the operators (independence unproven), vetted Noise_XX
not built, unsigned round
caller-supplied in the session test.

### 3.3 Cohort

One vault-id-free announcement per (currency, maturity), daily schedule;
every vault signs all **5,501 buckets a tier**, same clamp, one nonce and
one reveal, identical counts and byte sizes (section 38). Real two-party
MuSig2 exchange, secret-free gates re-deriving plan/points/transactions,
own `SFDC` v1 encoding, driver pinning `cohort_set_id` in a hash-chained
journal re-judged on reopen. Measured cost: about 38.5 CPU-seconds a vault
in release, 759,340 bytes stored, about 293 debug CPU-seconds a setup.
Boundaries: tails spent in regtest **47/47** (lower, upper, both floor
boundaries, full 5,501-bucket tables, actual DKG shares; only those
buckets spent, one process, USD, mocktime; band/cushion 26/26 beside it);
WP5 cohort complete/roll refuse by name, refund
is its recorded exit; driver 2x only; standardized terms make vault id
non-unique per cohort/terms/parties; non-singling-out, not anonymity.

### 3.4 Rolls, per path

Co-signed successor vaults with exact top-up/withdrawal; driver (A8) and
keeper (A13) rolls confirmed on regtest; Signet roll 2026-12-22 is a dated
observation. Single-oracle refusal settles the attested CET alone.
Threshold/cohort tier CETs carry `lock_time = maturity` or +3,600 s, so
an early ±30% roll itself stays cooperative. Unilateral early
*settlement* (DECISIONS.md section 41): first-passage early event on the
threshold path, consensus-proved in regtest **11/11** (−40% CET about
seven days before maturity, six real DKG shares); cohort six-hourly
stress checkpoints spent in regtest **15/15**, with sessions/encoding,
keeper, padding and runbook built (section 44); per-operator transport
built in local emulation -- separate processes, durable burn, board-first
reveal, board keeper (section 46) -- and grid v2 early settlement on the
price-zone edge, regtest 12/12 (section 47). Open: DKG digit-nonce batches
and a fallback proposer over those processes, the successor named, not
executed, independent operators (post-v1.0 by nature). It removes the counterparty from the exit, never the oracle.

## 4. Oracle data

Median public spot set for BTC/USD; direct BTC/X where liquid, else
`BTC/USD × USD/X` from central-bank reference plus two commercial feeds;
outlier rejection 0.5% crosses, 1% BTC; TWAP 1 hour, 15 minutes in a stress
hour, 5 minutes AMM re-centring (model); BRL on the exact PTAX midpoint,
missing side refuses by name. No independent operators, real network or
commercial intraday FX exist; spot signing is not venue truth.

## 5. Engine and market (emulation)

One process, hash-chained journal, replay re-judges every line: lifecycle
ledger, mint/redeem/roll with derived supply, fund-gated cap
`min(tier, max(tier-0, fund/2.5%))`, journaled capped-kink funding (12%
hard cap; 800 bp governance bound never widened), capped mining-fee
pass-through, bonded HP capacity registry (proof of funds, not a slashable
lock), signed v2 spot with 10% mint pause, auto-roll keeper, oracle-bound
hybrid AMM (CL 50 bps half-width, stableswap A = 25, 50% CL / 50%
stableswap, 0.05% fee split 80/20/0, breaker pause, withdrawals never
pause), whole-vault and fractional subset router (out-of-band backstop
quote v2 admitting 302 flat at the cap, 301 refused by name, section 42;
the exit-only 301 route built and the mint leg refused with numbers, a
28,614-sat cliff declared, section 49),
class-B staleness pause (unbound), capped bilateral forwards, who-pays
stress ABM. Grid v2 is wired and versioned (23.2/30.0 bp against v1
50.4/83.0; both v2 settlements regtest-spent 12/12). **The fund's only possible L1 carrier is a
closed insured cohort epoch** (section 43: members n-of-n, fees on chain
in insured terms v2, enumerated draws, cap at enrollment, regtest 24/24);
between uninsured bilateral strangers a carrier, a global cap and a
compulsory fee are proved impossible. The Rust builder and drivers emit
the v2 fee output (section 48, regtest 18/18; 84 sats of dust at WP5
scale); the roll transaction carries none, and the chunked setup protocol
is priced, not built. Base cover is **maturity-only -- an early exit
forfeits it** -- beside an opt-in parametric early tranche (section 51;
no driver wires checkpoints into a setup session yet). Wired motor USD/EUR; BRL has no live feed in the engine.

## 6. Not built — post-v1.0, with triggers

Fungible Tier-2 SATX, omnibus rolls, passive self-custody, tradable BULL2
(one per currency and class, gated on the omnibus pool; trigger: mature
verifiable bridge or demonstrated demand, section 23 gates); rollup
mint/redeem and forced exit (a Phase 2 rollup target and fallback are
decided in DECISIONS.md section 1, rollup-agnostic interface kept; trigger:
target-testnet forced-exit demonstration); any fund carrier, global cap or compulsory fee between uninsured strangers (proved impossible, section 43), underwriter capital;
absolute 6-of-7 enforcement (trigger: production covenant capability);
independent operators and feeds; audits, formal proof, live liquidity, peg
under a real gap. The earlier architecture drew the rollup as if present;
it is not, and this section is the correction.

## 7. Security properties and non-properties

- No custodian: settlement needs the oracle reveal and the DLC script
  conditions; either party broadcasts the attested CET alone.
- Conservation and the clamp hold for all 303 outcomes and 5,501 buckets;
  wrong-outcome reveals are refused by consensus where rehearsed.
- Not trustless: the oracle set is the residual trust point, per path in
  `WHITEPAPER.md` section 4.4. Silence in a crash refunds own collateral
  only — the worst case, stated.
- Not audited, not anonymous (amounts and timing public), not passive
  (weekly co-signature), not face-guaranteed below the floor, and the fund
  is a ledger. Treat this as a design to be broken, not a system to trust
  with funds.

## 8. Decisions

Numbered record: `DECISIONS.md` (1–20 indexed in `spec/params.json`; 21–22
economics councils; 23 Tier-1 bilateral; 24–36 cap, routing, pause,
fee-market, who-pays, transport, cohort, wiring; 37 per-vault tails; 38
cohort full enumeration; 39 grid v2/deductible; 40 refund grace, 301 fee, WP5 tails; 41 unilateral early settlement; 42 router quote v2 and funding; 43 closed
insured cohort fund and the impossibility proof; 44 early settlement
wired; 45 translation/v3 proposed, not decided; 46 early transport per
operator; 47 grid v2 early price-zone edge; 48 Rust fund fee output; 49
exit-only 301 route; 50 board verifies/clock ceiling; 51 fund
H2-H5/M1/M2/M3/M6, maturity-only printed; 52 M5 mint leg removed). Open:
`DECISIONS_PENDING.md` short list with triggers, plus C7/C8 remainders in
`GATES_C7_C8.md` — DKG batches and fallback proposer, chunked fund-setup
protocol, roll-tx v2 fee output, the 28,614-sat cliff and first-come
ledger draw, complete run, green hosted CI,
hidden clients, closing council. Cohort/threshold tail regtest (47/47, 49/49), WP5 tail
pre-checks and the refund builder grace closed 2026-12-17. Nothing here authorizes mainnet.
