# SFD v1.0 ruler — closed denominator (2026-12-17)

[Português](V1_RULER.pt-BR.md)

This file fixes what "100% of v1.0" means, so progress is a count of named
slices with evidence, never an impression. It was inventoried from the tree at
`f7dab1d` (adversarial-audit remediation and DECISIONS 23 included) in three
parallel fronts: L1/oracle, engine/economics, docs/gates.

## Two rulers, always side by side

- **v1.0 (this file): 15/37 slices closed = 41%.** Scope: the Tier-1 bilateral,
  non-fungible design decided in DECISIONS 23, for USD/EUR/BRL — design, motor
  and simulations reachable with only us and code: offline, regtest, Signet and
  labelled emulation. Emulation counts, and says it is emulation.
- **Full vision, Phases 0–5 (`ROADMAP.md`): ~39%, inherited estimate.** That
  number has no published derivation in the repository (no phase weights), so
  it is recorded here as non-auditable and frozen until slice C3 publishes
  reproducible weights. Redefining v1.0 must never look like a jump in
  progress: both numbers are reported together, every time.

A slice is **closed** only with code and tests/evidence in the tree. Partial
names the exact missing bit. Remaining items of
`ADVERSARIAL_AUDIT_2026-12-17.md` live here as slices or honest limits, not as
a separate endless queue. Calendar is neither waited for nor faked: the WP6
on-chain roll maturing 2026-12-22 is a dated post-slice observation with a
pre-registered reopening trigger if it fails.

## A — L1 / DLC / oracle (7/15)

| # | Slice | State | Evidence / exact missing bit |
|---|---|---|---|
| A1 | Vault terms + CET grid, integer sats (USD/EUR/BRL) | closed | `sfd-vault` terms/cet; floor-deadlock regression |
| A2 | Taproot DLC transaction set (adaptor sigs, 301 CETs, refund, roll shapes, secret-free verifiers) | closed | Rust tx module, 113 Rust tests, cross-language vector |
| A3 | Regtest consensus rehearsal (wrong-step rejected, priority window, refund, rolls) | closed | regtest rehearsal, 49/49 |
| A4 | Signet WP5, single oracle (SATUSD+SATEUR CETs confirmed, block 335268) | closed | dated on-chain record, 2026-12-15 |
| A5 | Chain view + broadcast safety / preflight | closed | chainview, preflight, property verifiers |
| A6 | Single-oracle rounds + DLC attestation (TWAP, cross halt, nonce registry) | closed | oracle/dlc/bip340, live round records |
| A7 | Threshold crypto per operator (DKG, FROST, transport, bulletin board, QC safety) | closed (loopback/emulation) | frost/threshold/transport/consensus modules + tests |
| A8 | WP6 roll end-to-end driven by the driver itself | partial | shapes proven via Rust example; missing driver-level regtest roll (top-up + withdrawal). Signet roll 2026-12-22 = dated observation |
| A9 | Threshold shares complete a real CET | partial | regtest tier-CET used test secrets; missing actual 5-of-7/6-of-7 shares, both tiers, stress window |
| A10 | Signed v2 price round | partial | v2 attestation + stress TWAP built; not wired into FROST signing → engine booking |
| A11 | SATBRL vault settled | partial | leg/feeds/offline path ready, never funded; missing regtest settle + roll |
| A12 | Fee-market survival | partial | no CPFP bump builder, no congestion rehearsal; who-pays per line required |
| A13 | Auto-roll keeper on-chain | partial | keeper closed over emulated engine only; missing keeper → regtest roll, co-sign refusal/timeout → refund |
| A14 | Oracle liveness under fault | partial | safety/fail-closed proven; missing partition/drop harness proving the stated liveness bound or fail-closed, transport decision recorded |
| A15 | Digit decomposition (vault-id leak, C6/M4) | open | reachable with us and code; build it or move it to limits by dated council decision — never silently |

## B — Engine / AMM / economics (6/13)

| # | Slice | State | Evidence / exact missing bit |
|---|---|---|---|
| B1 | Vault lifecycle ledger + state machine (USD/EUR/BRL) | closed | lifecycle + tests + property verifier |
| B2 | Engine mint/redeem/roll, derived supply | closed (emulation) | engine + tests; BRL has no live PTAX feed in the engine |
| B3 | Oracle-bound hybrid AMM (derived centre/breaker) | closed (emulation) | amm/bound_amm/recentre + tests |
| B4 | Router AMM+backstop, whole vaults | closed | router + tests + verifier |
| B5 | Insurance + stability fee + cap ladder | partial | `dynamic_cap` not in `check_mint`; wire it or record a reasoned exclusion |
| B6 | Auto-roll + composition (insurance+autoroll+router, journal/replay) | closed (emulation) | autoroll/composed + tests |
| B7 | Bilateral forwards, 2x collateral, band [0.5x, 2.0x] | closed (emulation) | forwards + tests |
| B8 | Stress ABM with complete who-pays ledger | partial | missing L1 mining fees of rolls, whole-journey spread/slippage; churn definition to fix; conservation asserts, payer per line |
| B9 | Independent validation of `simulate.py` (P7, non-circular proof) | partial | slices 2–3 done; ~30 inline sections still self-referential |
| B10 | Wire the already-decided economics (DECISIONS 21–22) | partial | kinked funding, 1.5x class, divergence fee coded **disabled**; missing wiring, oracle-authenticated divergence (never asserted), supply-shrink rule, regressions |
| B11 | SOL-04 class-B pause + CL widening (C4/G4/M3) | open | only opt-in weekend surcharge exists |
| B12 | SOL-03 corrected R factor | partial | disabled candidate tested, shortfall exposed; missing council decision with numbers and, if adopted, wiring/anti-bank-run |
| B13 | Fractional routing (M11) | open | router settles whole vaults only |

Already decided, not reopened without new facts: dynamic funding adopted in
modified form (12% hard cap), 1.5x class, BTC subordinated tranche rejected
with numbers, worst-of divergence fee, Tier-1 bilateral / BULL2 gated on the
pool (DECISIONS 21–23). Still needing internal council decisions with numbers:
R factor (B12), SOL-04 design (B11), supply-shrink rule (B10), churn and
time-to-target-fund (B8), quantified haircut beyond the fund (a 5% fund covers
a 2x gap only to about −51.5%).

## C — Docs / acceptance / gates (2/9)

| # | Slice | State | Evidence / exact missing bit |
|---|---|---|---|
| C1 | Single source of truth + docs-sync | closed | `spec/params.json`, docs-sync 91/91 |
| C2 | Whitepaper EN/PT-BR parity and audit doc fixes | closed | D1–D6, D8 fixed; D7 labelled |
| C3 | Showcase README | partial | no flow diagram, stale status, one overclaiming "guaranteed" forward line, reproducible Phase 0–5 weights unpublished |
| C4 | Manual/runbook as product | partial | strong runbook, English only, never executed from zero following only the manual |
| C5 | `DECISIONS_PENDING` as a short open list with triggers | partial | long implementation narrative today |
| C6 | From-zero acceptance (clean clone, manual only) | open | integration suites exist; no clean-clone manual-only run |
| C7 | Hidden rigorous clients (manual-only, rigorous technician, hurried user) with grades | open | no evidence in tree |
| C8 | Final adversarial pass + closing council on this ruler | open | earlier audits/councils exist; post-fix pass missing |
| C9 | Versioning + honest label | open | design changed greatly under "v0.1"; missing successive version bump, changelog, label below |

## Honest post-v1.0 limits (never gates, never "waiting")

Mainnet and real money (only on the owner's new express decision); fungible
Tier-2 SATX / omnibus / passive self-custody / tradable BULL2 (trigger: mature
verifiable bridge, DECISIONS 23 gates); rollup mint/redeem and TCB/ABI contract
(trigger: target-testnet forced-exit demonstration); absolute 6-of-7 L1
enforcement beyond the 3,600 s window (trigger: new covenant/introspection
capability in production Bitcoin); seven independent operators, real network,
vetted Noise_XX, commercial intraday FX (trigger: real operators/feeds);
independent external audits and formal proof; adoption, live liquidity, real
Hedge Provider/LP capital, peg and solvency under a real gap, cap ladder over
real 6+6 months, live forwards, public testnet/bug bounty with third parties;
Phase 4 scale and Phase 5 long-tail currencies beyond USD/EUR/BRL; non-BTC
tranche (trigger: a design answering custody/issuer, or fee revenue 10x
larger). The WP6 Signet roll on 2026-12-22 is a dated observation: if it
fails, A8 reopens.

## Method and closing label

Speed comes only from parallelism on disjoint fronts with one sequential
integrator; tests, acceptance, adversarial and hidden clients are never cut.
Exhaustive verification only when it blocks a slice, is a critical failure, or
is exposed by the slice — no more serial "parts" as a whole round. Current
bottlenecks: A9/A10 (threshold → L1), B10 (decided economics still disabled),
B9 (non-circular proof).

Mandatory label at closing: **100% of the design/motor/simulations on this
closed ruler, NOT a product — adoption zero, no live liquidity, real
stability/peg unproven, mainnet only on the owner's new express decision.**
A false 100% is prohibited.
