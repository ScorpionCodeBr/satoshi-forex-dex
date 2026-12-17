# Adversarial Audit — 2026-12-17

**Satoshi Forex DEX (SFD): forensic sweep of contradictions, remediation
plan, and v0.2 → v1.0 architecture.**

This document publishes, in full, an adversarial audit of this repository
conducted on 2026-12-17, together with a remediation status table that is
updated as each block of fixes is published. It is published deliberately,
errors included: a project that asks to be trusted with a peg has to show
its worst findings, not only its best tests. Nothing in the catalog below
has been softened, re-graded, or silently corrected. Where the audit may
itself be wrong, the integrator annotates that later, with evidence, in the
status table — the finding as written stays.

## Executive verdict

> **REJECTED FOR MAINNET / APPROVED AS AN ENGINEERING LABORATORY.**

The repository shows unusual rigor in Bitcoin transaction validation (the
Rust `sfd-vault` crate, 111 tests at audit time), in property verification
over exact rational arithmetic (more than 3 million accumulated checks),
and in transparency about honest limits. However, the forensic sweep of the
560 pages identified **34 internal contradictions and structural flaws** —
the audit states 7 of them are blocking/existential (P0). The current
system fails exactly where the thesis is most demanding:

1. the floor CET (−50%) cannot be completed or relayed on L1, destroying
   the peg guarantee in the worst case;
2. the Hedge Provider (BULL2) economics are mathematically insolvent under
   real stress (35% ruin and an average 430% annual top-up for
   2.4%–6.4% APY), and decoupling token ownership from the top-up
   obligation creates fatal moral hazard;
3. the 6-of-7 circuit breaker is not enforced on Bitcoin L1;
4. the critical safety parameters in the Phase 2 emulation are
   unauthenticated caller assertions;
5. the 23 documents are severely desynchronized with each other and
   between English and Brazilian Portuguese.

No part of this verdict authorizes mainnet, real funds, or real trading.
All remediation work runs offline, on regtest, or on Signet (see Execution
rules).

### A note on the severity count, reproduced as found

The audit's executive verdict says 7 findings are P0. In the catalog itself,
exactly **6** findings carry an explicit P0 label (D1, C1, C2, P1, E1, E2),
**13** carry P1, **9** carry P2, and the six game-theory findings (G1–G6)
carry **no severity label at all** in the source. 6 + 13 + 9 + 6 = 34. We
reproduce the labels exactly as the audit wrote them and mark G1–G6
"unrated in source" rather than inventing a grade or quietly reconciling
the "7". If the integrator re-grades anything, that will appear as an
annotated status entry with evidence, not as an edit to the catalog.

## Method

- **Date and base:** 2026-12-17, over the complete text of the compiled
  documentation bundle generated that day — **23 documents, 560 pages**
  (whitepaper EN/PT-BR, architecture, decisions, plans, runbooks, prototype
  and verification material). Page numbers below refer to that compiled
  bundle; file and section are given so every claim can be checked in this
  repository.
- **Protocol:** a structured adversarial protocol in **six fronts**, each
  applying different attack criteria to the same documentary base and
  always citing the exact document and page of the evidence. The audit
  states plainly that this was a systematic, verifiable analysis, not
  hundreds of autonomous instances in parallel.

| Front | Scope audited | Failure criterion | Findings |
|---|---|---|---|
| 1 — Logic & documentation | All 23 documents cross-checked (EN vs PT-BR, whitepaper, architecture, decisions, plans, runbooks) | Conflicting parameters, decisions already taken listed as open, translation omissions, contradictory status | 8 (D1–D8) |
| 2 — Cryptography & Bitcoin L1 | Taproot DLCs, MuSig2, FROST, nonces, CETs, timelocks, the chosen rollup (Citrea, already named publicly in `DECISIONS.md` §1) / BitVM2, oracles, FX fixings | Non-relayable transactions, L1 bypass, privacy leakage, feed-timing incompatibility | 6 (C1–C6) |
| 3 — Programming & state | `amm.py`, `bound_amm.py`, `engine.py`, `insurance.py`, `composed.py`, `router.py`, `cap_ladder.py`, `forwards.py` | Unauthenticated assertions, exploitable rounding, precedence inversion, edge bugs, circular validation | 8 (P1–P8) |
| 4 — Finance & tokenomics | Hedge Provider (BULL2) solvency, LP loss-versus-rebalancing, insurance fund, forwards (§4.4), cost proofs (§§3.5–3.14, §6) | Negative expected return under stress, moral hazard, systemic correlation, omitted full-journey costs | 6 (E1–E6) |
| 5 — Game theory | Adversarial Nash equilibria, TWAP arbitrage, Sybil, keeper griefing, free options | Any rational strategy that extracts positive value from the protocol or causes liveness failure | 6 (G1–G6) |
| 6 — Remediation & AI evolution | Consolidation into an executable task DAG, code specifications, 12 v0.2 → v1.0 improvements | Deterministic, testable, unambiguous instructions | 18 tasks + 12 improvements |

Naming note: protocol names of this project and technical terms (Bitcoin,
FROST, Taproot, DLC, Signet) are kept, and the rollup is named because
`DECISIONS.md` already names it publicly. Other companies and institutions
in the source audit are genericized here (for example "a Japanese megabank
board", "the Mexican central bank's FIX", "fintechs"); no finding depends
on the name.

## Catalog of the 34 findings

Severity is the audit's own: **P0** blocking/existential, **P1** high,
**P2** medium, **unrated** where the source assigns none. "Remediation"
points to the audit's own plan: blocks P0-1…P0-5 and P1-1…P1-6, tasks
TASK-01…18, improvements M1–M12 (all summarized below). Where the audit
proposes no dedicated task, this document says so instead of inventing one.

### Front 1 — Documentation contradictions, versioning, EN ↔ PT-BR drift

Context from the audit: the iteration speed of 2026-12-15 to 2026-12-17
produced severe drift — `DECISIONS.md` and the `PHASE1_PLAN.md` logs evolved
far ahead of the main normative documents (`WHITEPAPER.md`,
`WHITEPAPER.pt-BR.md`, `ARCHITECTURE.md`, `ROADMAP.md`,
`prototype/runbook.md`).

#### D1 — P0 — Protocol roll fee entirely omitted from the PT-BR whitepaper

`WHITEPAPER.md` §§7–8 (pp. 467–468) includes the 1 bp protocol roll fee
(0.01%, 0.52%/year cap, 50% insurance / 50% keeper). `WHITEPAPER.pt-BR.md`
§§7–8 (p. 512) omits the fee from the fee table, the parameter table, and
the 30-day calculation — a direct violation of the synchronization rule in
`CONTRIBUTING.md` (p. 15).
**Remediation:** P0-5; TASK-11, guarded thereafter by TASK-15 / M9.

#### D2 — P1 — Decisions already taken still listed as "open"

`DECISIONS.md` §§1–10 (pp. 17–35) already decided the rollup (Citrea),
BULL2 (tradable, per currency), oracle lag (15-minute TWAP), the AMM
(A=25, 50 bp volatility-scaled concentrated-liquidity band, 80/20/0 split,
50/50 reserves), and the breaker pause. Yet `ARCHITECTURE.md` (p. 14),
`WHITEPAPER.md` §12 (p. 471), `WHITEPAPER.pt-BR.md` §12 (p. 515), and
`prototype/runbook.md` §7 (p. 560) still list them as open.
**Remediation:** P0-5; TASK-12.

#### D3 — P1 — Contradictory Phase 1 Signet status

`PHASE1_PLAN.md` WP5 (p. 218) and `prototype/runbook.md` §5 (p. 556) record
that SATUSD and SATEUR were funded, settled, and confirmed in Signet block
335268 (2026-12-15). Yet `PHASE1_PLAN.md` §8 (pp. 248–249) keeps the
checkboxes unchecked, §9 (p. 250) states that nothing ran on Signet,
`ROADMAP.md` (p. 418) says "No vault has run on Signet yet", and
`runbook.md` §5 (p. 555) still titles the section PENDING.
**Remediation:** P0-5; TASK-13.

#### D4 — P1 — Obsolete FROST specification in the whitepaper and architecture

`WHITEPAPER.md` §§5, 8 (pp. 466, 468) and `ARCHITECTURE.md` §2 (p. 12)
specify "5-of-7 FROST, 6-of-7 in stress" completing CETs.
`PHASE1_PLAN.md` WP7 (pp. 236–237) proves this is cryptographically
impossible with a single FROST group key and requires two distinct group
keys plus a per-event nonce DKG. The parent documents were never updated.
**Remediation:** P0-3 (document half), P0-5; TASK-12.

#### D5 — P2 — Inconsistent test and check counts

`audit_currency_math.py` appears as 144 checks (§§3.5–3.13) in
`WHITEPAPER.md` Appendix A (p. 473) and `ROADMAP.md` (p. 417), but as 167
checks (§§3.5–3.14) in `README.md` (p. 408) and `PHASE1_PLAN.md` (p. 249).
The Rust test count varies between 45 (`runbook.md`, p. 559), 55
(`prototype/README.md`, p. 539), 97 (`README.md`, p. 407), and 111
(`PHASE1_PLAN.md`, p. 188).
**Remediation:** TASK-13, then TASK-15 / M9 so counts are checked, not
remembered.

#### D6 — P2 — Circular error in SATCAD and SATNOK omitted from §12.4

`WHITEPAPER.md` §3.10 (p. 450) and the PT-BR text (p. 493) state that the
CAD (loonie) saving is the third largest "after the real and the loonie"
(circular; it should be after the real and the Mexican peso). In
`WHITEPAPER.md` §12.4 (p. 472) and PT-BR (p. 516), SATNOK (§3.13) was
omitted, jumping from §3.12 to §3.14.
**Remediation:** P0-5; TASK-12.

#### D7 — P2 — Mixed BTC price regimes and a stale EUR/USD

`WHITEPAPER.md` §§3.3–3.6 use BTC = US$ 90,000, §§3.7–3.13 use US$ 47,500,
and §3.14 uses US$ 49,342.13. In addition, every EUR cross uses an
illustrative EUR/USD of 1.08 while the official tables cited in the same
text imply about 1.0846–1.0863, producing systematic deviations of
0.39%–0.81%.
**Remediation:** P0-5 / TASK-12 territory; the audit's DAG has no dedicated
task for harmonizing the price regimes, which the docs front must close
explicitly rather than assume.

#### D8 — P2 — Duplicated Appendix B reference and a JPY inconsistency

Brazilian Decree 12,499/2025 (IOF) appears twice in Appendix B
(`WHITEPAPER.md` pp. 475–476; PT-BR pp. 520–521). In §3.6 (p. 441), the
quoted Japanese megabank board is TTB ¥159.40/159.55, but the bank
calculation uses TTB 159.65, understating the project's own saving by
¥2,500 (already pointed out in the earlier adversarial review, p. 8, and
not corrected).
**Remediation:** P0-5; TASK-12.

### Front 2 — Cryptography, Bitcoin L1, and oracles

#### C1 — P0, critical — Floor CET deadlock (−50% / step 0)

In `PHASE1_PLAN.md` WP5 (pp. 219–220), the Rust code documents that the
floor CET (step 0, where the Hedge Provider's slice is 0) carries zero
mining fee and a zero-value HP output, which is why `complete_cet` refuses
it as non-relayable. Fatal contradiction: the protocol promises the user
100% of the collateral (2C) in a −50% fall, but in exactly that scenario
the CET cannot be propagated on the Bitcoin L1 network. Without the CET,
the only remaining path is the refund timelock (which returns only C to
each side, a 50% loss for the user), breaking the peg exactly when it
matters most.
**Remediation:** P0-1 — an explicit fee reserve funded 50/50 at vault
opening (funding output 2·C + `fee_reserve_sats`), or deducting the CET fee
from the user's output when the HP payout is below dust (330 sats for
P2TR); omitting the HP output entirely below dust, building a single-output
CET; updating `verify_presigned_cets`, `complete_cet`, and the regtest CET
tests to prove real step-0 confirmation on regtest. TASK-02, TASK-03.

#### C2 — P0, critical — The 6-of-7 stress tier is keeper policy only, not an L1 lock

Admitted in `PHASE1_PLAN.md` (pp. 236, 245): during a circuit breaker
(>20% in 1 hour), the keeper ledger demands 6-of-7 signatures, but the
normal grid of 301 CETs (5-of-7) remains cryptographically valid and
spendable on Bitcoin L1. Five colluding oracles can settle any vault
directly on L1 during a crash, ignoring the circuit breaker entirely.
**Remediation:** P0-3 — asymmetric relative timelocks
(`OP_CHECKSEQUENCEVERIFY`) on the CETs: the stress grid (6-of-7) settles
with CSV = 0 (immediate), the normal grid (5-of-7) requires CSV = 6 blocks
(about 1 hour) after funding/roll, or a Taproot script path with a
challenge window, so 6-of-7 always overrides 5-of-7 on L1; whitepaper
updated for the two FROST group keys plus per-event nonce DKG. TASK-04.
See also G5, the same hole seen as an attack.

#### C3 — P1, high — Weekly rolling is incompatible with passive self-custody

The protocol requires rolls every 7 days (or ±30%), closing and opening
2-of-2 Taproot DLCs on L1. That demands interactive co-signing with the
user's private key every week. Users in cold storage or offline cannot
roll vaults; moreover, thousands of vaults generate thousands of weekly L1
transactions whose mining fees do not appear in the fee table of
`WHITEPAPER.md` §7 (p. 467).
**Remediation:** M2 (omnibus DLC vaults, L1 batching, safe signature
delegation); no dedicated TASK in the audit's DAG. Until M2 exists, the
honest statement of the constraint and its L1 cost belongs in the
documents.

#### C4 — P1, high — Daily fixing versus 5-minute AMM TWAP incompatibility

`WHITEPAPER.md` §5 (p. 465) and `DECISIONS.md` §11 (p. 36) recentre the AMM
through a 5-minute TWAP with a ±50 bp concentrated-liquidity band. But for
GBP, CHF, AUD, CAD, NZD, SEK, NOK, and MXN the FX leg is a daily fixing
(and the Mexican central bank's FIX has a legal T−2 day delay, p. 460). A
5-minute TWAP over a daily fixing is constant for 24 hours (and for 48–60
hours on weekends), invalidating the promise of "24/7 with the same rate
at 3 a.m. on Sunday" (`WHITEPAPER.md` §6.1, p. 466).
**Remediation:** M3 (weekend surcharge and dynamic band widening);
TASK-10. See also G4.

#### C5 — P1, high — Joint-Feldman DKG key bias and a bulletin board without BFT

`prototype/oracle/frost.py` (p. 239) uses Joint-Feldman, letting a rushing
dealer abort selectively to bias the group public key. In addition,
`bulletin_board.py` (p. 129) is an in-process emulation with no Byzantine
consensus: an operator can withhold entries or serve forks to different
peers.
**Remediation:** M5 (anchor DKG commitments, claims, and roster rotations
in a minimalist contract on the rollup). This is a scheduled item and an
honest limit until built and proven; the emulation must not be described
as if it already had Byzantine consensus.

#### C6 — P2, medium — Privacy leakage and selective censorship through `vault_id`

In `prototype/oracle/dlc.py` (p. 193), the outcome message binds the
`vault_id`. The oracle knows exactly which vault it is attesting, enabling
selective censorship. Digit decomposition (the dlcspecs approach) for
vault-agnostic attestation was postponed without a specification.
**Remediation:** M4 (generic numeric attestation, so one announcement
settles thousands of vaults without revealing identities). Scheduled /
honest limit until implemented; not claimed as fixed.

### Front 3 — Programming, emulation, and state invariants

#### P1 — P0, critical — Unauthenticated assertions break Phase 2 safety

In `bound_amm.py`, `composed.py`, `insurance.py`, and `cap_ladder.py`,
critical safety parameters (`breaker_active`, `now`, `keeper_id`, `hp_id`,
`holder_id`, `current_supply_usd_cents`, and the haircut snapshot) are free
caller assertions. As recorded in `DECISIONS.md` §15 (p. 50), lying about
`breaker_active` bypasses the `breaker_hold` refusal and fabricates a
`breaker_stress` bounty; reporting a reduced `current_supply_usd_cents`
defeats the supply cap.
**Remediation:** P0-4 — derive `breaker_active` automatically by comparing
the current round's 1-hour TWAP against the previous round recorded in the
ledger (a move >20% activates the breaker for 3,600 s); derive
`current_supply_usd_cents` directly from `engine.supply(currency)`
converted at the round's own attested rate, rejecting hand-supplied values.
TASK-07, TASK-08.

#### P2 — P1, high — Stability fee zeroed by rounding (flooring attack)

`verify_insurance_properties.py` (p. 178) proved that hourly stability
accrual rounds to 0 sats in vaults below about 292,000 sats (at 3% APY),
and even with 1 BTC loses 4,080 sats/year to rounding. Without a
sub-satoshi accumulator, the accrual cadence changes the protocol's real
revenue.
**Remediation:** P1-1 — a fractional-remainder accumulator at 10^18 scale
per vault. TASK-05. See also G2.

#### P3 — P1, high — Precedence inversion between `breaker_hold` and `hard_override`

`verify_cadence_properties.py` (p. 425) and
`verify_policy_properties.py` (p. 429) proved that, at 19 narrow
concentrated-liquidity band widths, the `hard_override` threshold sits
below the soft trigger (by up to 14.25 bps). An emergency deviation in
normal mode stays locked in `breaker_hold` during a breaker.
**Remediation:** P1-2 — a minimum CL half-width floor of 25 bps (where
soft = 15 bps and hard = 18.75 bps), guaranteeing
`hard_override >= soft_trigger` in 100% of cases, and the breaker refresh
firing at `min(soft_trigger, hard_override)`. TASK-06.

#### P4 — P2, medium — Roll-fee annual cap contradiction (52 vs 53 bps)

`DECISIONS.md` §5 (p. 20) states an annualized cap of 52 bps/year. But
`verify_insurance_properties.py` (p. 178) showed that a lineage charged at
t=0 and weekly pays 53 charges in the first 365 days (53 bps), violating
the literal cap in the specification.
**Remediation:** P1-3 — a rolling 365-day window with a strict cap of 52
charges in `insurance.py`, or explicitly documenting 53 charges in year 1
and 52.14 in the long run in `DECISIONS.md` §5 and `WHITEPAPER.md` §7.
TASK-05.

#### P5 — P1, high — Cap-ladder gaps (`cap_ladder.py`)

`verify_cap_ladder_properties.py` (p. 181) showed that 182 daily depegs of
exactly 100 bps lasting 24 hours each never reset the clean clock (a step
threshold with no accumulation). In addition, an insurance-fund draw pauses
cap promotion but neither pauses minting nor demotes the current cap.
**Remediation:** P1-4 — (a) a near-miss depeg accumulator (>50 bps for
>4 hours accumulated within 30 days resets the clock); (b) a mandatory
insurance-fund adequacy criterion (at least 2.5% of supply) before cap
promotion; (c) minting pause / cap demotion after a draw. TASK-08.

#### P6 — P2, medium — Suboptimal routing in `router.py`

The router operates only in whole-vault denominations (no partial
redemption), ignores the BTC leftover — measured at up to 0.74%
(87,363 sats, p. 425) — in route comparison, and does not validate
signatures, tier, or freshness at quote time (`quote_swap`).
**Remediation:** P1-5 (leftover in the objective function; freshness and
signature validation in `quote_swap`), TASK-09; M11 for fractional routing.

#### P7 — P2, medium — Circular validation in `simulate.py`

As pointed out in `ADVERSARIAL_REVIEW_2026-12-09.md` (p. 9), `simulate.py`
is not an independent test suite; its asserts compare computed outputs
against constants typed into the same file.
**Remediation:** TASK-17 / TASK-18 territory (consolidated regression tests
and the full suite); the audit's DAG has no dedicated task rewriting
`simulate.py` into independent validation, so that gap must be closed
explicitly, not assumed closed by a green suite.

#### P8 — P2, medium — Whitespace holder identities in `amm.py`

`verify_bound_amm_properties.py` (p. 428) recorded that `amm.py` accepts
whitespace-only strings as a valid, distinct `lp_holder`, while `keeper_id`
and `hp_id` refuse empty or whitespace-only strings — inconsistent identity
validation across modules.
**Remediation:** P1-5; TASK-09.

### Front 4 — Finance, economics, and tokenomics

#### E1 — P0, existential — Structural Hedge Provider (BULL2) insolvency

The HP takes a 2x long BTC position with total liquidation at −50% and a
−60% loss at the −30% roll trigger. The project's own simulation cited in
`DECISIONS.md` §2 (p. 18) proves that about 35% of HPs lose more than 100%
of initial capital and must add, on average, 430% of initial capital in
top-ups per year. In exchange they receive only 80% of the 1%–8% APY
stability fee (2.4%–6.4% APY). No rational capital will lock US$ 100
million in BTC (to cover US$ 10M × 10 currencies) under that risk-return
profile, especially in a market where BTC fell 47% while the paper was
being written.
**Remediation:** P0-2 — replace the fixed 1%–8% cap with a dynamic funding
curve (kinked rate) tied to HP liquidity utilization (for example 3% base
up to 80% utilization, scaling linearly to 30%–50% APY at 95%–100%);
settle the stability fee at every weekly roll instead of accruing to final
redemption; omnibus pool shares (see E2). Also M1, M6, M10; TASK-14,
TASK-16. A redesigned curve is a hypothesis until the agent-based stress
simulation and real-market observation judge it; it must not be announced
as proven solvency.

#### E2 — P0, existential — Moral hazard in the decoupled BULL2 token

`DECISIONS.md` §2 (p. 18) defines BULL2 as a tradable per-currency token,
but stipulates that "transferring the token does not transfer the DLC
counterparty keys: the HP of record keeps the top-up and roll obligations".
That creates a perfect perverse incentive: the original HP sells the BULL2
(capturing the upside option value) and stays trapped with the unlimited
L1 top-up obligation, making default at the roll mathematically rational.
**Remediation:** P0-2 — specify BULL2 as shares of a collective HP pool
(omnibus staking pool) on the rollup, where the pool itself executes and
funds roll top-ups, eliminating the decoupling between token holder and
top-up payer. TASK-14; related M2.

#### E3 — P1, high — Per-currency isolation illusion and an underfunded insurance fund

`WHITEPAPER.md` §7 (p. 468) states that separate funds isolate crises
between currencies. False for the dominant risk: every currency shares the
BTC collateral and the BTC/USD oracle, so a gapping BTC crash hits 100% of
the funds simultaneously. Moreover, a −60% gap (P1 = 0.4 × P0, in the
audit's price notation) generates a 20% deficit (19.5% with the 50 bp
deductible) — 4 times the fund's 5% target, which takes 2.17 to 8.3 years
to accumulate. Phase 4 allows scaling the cap to US$ 10M without requiring
minimum fund adequacy.
**Remediation:** P1-4(b) fund-adequacy gate (TASK-08), M7 (insurance-fund
tranching), TASK-16 stress simulation.

#### E4 — P1, high — Asymmetric LP risk and a fragile net margin

`WHITEPAPER.md` §4.2 (p. 463) states that the LP bears the same risk as
holding either token. False: the stress table (§4.5, p. 464) proves the LP
ends with about 100% of the collapsing token. In `DECISIONS.md` §§8–14
(pp. 27, 46), in the base scenario (50x volume) the LP's net APR falls to
2.66% against an LVR ceiling of 1.56%/year; a single 500 bp centre-error
event extracts 1.59% of TVL, erasing more than a year of net margin.
**Remediation:** corrected risk statement under TASK-14; M10 / TASK-16 to
model the feedback loops instead of asserting margins.

#### E5 — P1, high — Forwards (§4.4) do not guarantee the rate and demand 200% collateral

The whitepaper promises the exporter a guaranteed rate with no margin
calls. But `prototype/forwards.py` (p. 179) requires the exporter to lock
2x the notional in BTC at opening (no exporter will lock €200k in BTC to
protect €100k), requires top-ups of up to 3.56x the initial deposit in
combined FX+BTC rolls, and breaks the guarantee asymmetrically in extreme
falls (delivering only about 50% of the locked value).
**Remediation:** P1-6 — state explicitly that forwards require 2x hedger
collateralization and are guaranteed only within [0.5x, 2.0x]. TASK-14.

#### E6 — P1, high — Cost comparisons and micro-FX ignore the full journey

Claiming that a US$ 50 remittance costs US$ 0.03 (0.05%, p. 466) omits
rollup gas, L1 opening/roll fees (about 370 vB ≈ 7,400 sats at 20 sat/vB),
fiat on/off-ramp spreads, and the real tax risk of IOF incidence on the
BTC→BRL conversion (which underpins the largest advertised saving,
R$ 3,095.60).
**Remediation:** P1-6 — publish every saving table in two columns (protocol
cost vs all-in fiat-to-fiat cost) and compare against fintechs in absolute
money terms. TASK-14.

### Front 5 — Game-theory attack vectors

The source assigns these six no P0/P1/P2 label; they are reproduced unrated.

#### G1 — unrated in source — TWAP-lag arbitrage

In a fast BTC crash, the TWAP (1 hour = 17.65% lag; 15-minute stress =
5.08% lag, p. 19) sits above spot. Arbitrageurs redeem SATX receiving
overpriced BTC for a 0.10% fee. Systemic consequence: accelerated drainage
of HP capital and exhaustion of the insurance fund.
**Remediation:** M8 (dynamic anti-TWAP-arbitrage redemption fee,
proportional to the divergence between the 1-hour TWAP and the 5-minute
spot during high volatility); judged in TASK-16.

#### G2 — unrated in source — Sybil vault-fragmentation attack

Opening thousands of vaults below 292,000 sats (at 3% APY with hourly
accrual) makes the stability-fee floor round to 0 sats indefinitely.
Consequence: total stability-fee evasion; collapse of HP revenue.
**Remediation:** P1-1 sub-satoshi accumulator; TASK-05. Same root as P2.

#### G3 — unrated in source — Keeper griefing (31-minute cadence)

Every 31 minutes (just after the 30-minute `min_interval`, p. 50), an
attacker calls a not-due `recentre()` paying 0, resetting the age clocks
and accrued fees and preventing honest keepers from earning the bounty.
Consequence: keepers abandon the pool; no recentring during crises.
**Remediation:** M12 (refundable deposit or minimum gas/protocol fee on
not-due recentrings that reset age clocks).

#### G4 — unrated in source — Weekend free option

Because FX fixings do not exist from Friday 22:00 UTC to Sunday 22:00 UTC,
the pool quotes Friday's price through geopolitical events. Informed flow
drains the cheap leg of the AMM. Consequence: systematic LP loss (LVR)
every weekend.
**Remediation:** M3 / TASK-10. Same root as C4.

#### G5 — unrated in source — L1 bypass by 5 oracles in a crisis

In a >20%/hour crash the keeper demands 6-of-7, but 5 colluding oracles
sign the normal 5-of-7 grid directly and settle vaults on Bitcoin L1
without going through the rollup. Consequence: the stress circuit breaker
is useless under coordinated attack.
**Remediation:** P0-3 / TASK-04. Same hole as C2, stated as an attack.

#### G6 — unrated in source — Cross-sub-pool arbitrage (CL vs StableSwap)

`verify_amm_properties.py` (pp. 176–177) measured that, if the CL leg is
centred beside an unbalanced StableSwap leg, a round trip extracts up to
262,344 cents (66.88 bps better than the oracle). Consequence: direct value
extraction from LPs after extreme imbalance events.
**Remediation:** no dedicated TASK or M item in the audit's plan; the Python
front owns it explicitly, and closure requires a regression test reproducing
the measured extraction and proving it gone or bounded, not an assertion.

## Remediation plan, summarized

### Execution rules (the audit's execution contract)

1. **Order (DAG):** Block 1 (P0) → Block 2 (P1) → Block 3 (P2). Stop
   immediately if any validation command returns a non-zero exit code.
2. **Regression rule:** never weaken existing test assertions. For every
   code defect, first write a regression test that fails in the current
   state and passes after the patch.
3. **Single source of truth:** centralize all numeric parameters in
   `spec/params.json` and have Python, Rust, and the documentation
   validators read that file.
4. **Bilingual parity:** every edit to `WHITEPAPER.md`, `README.md`,
   `MANIFESTO.md`, or `PHASE1_PLAN.md` is mirrored atomically in the
   corresponding `.pt-BR.md` file in the same commit.
5. **Network restriction:** interacting with Bitcoin mainnet or real funds
   is forbidden. All validation runs offline, on regtest, or on Signet.

### Block 1 — Critical and existential remediations (P0)

- **P0-1** Eliminate the floor-CET (−50% / step 0) deadlock on Bitcoin L1
  (`prototype/sfd-vault/src/cet.rs`, `tx.rs`). See C1.
- **P0-2** Redesign Hedge Provider (BULL2) economics and close the moral
  hazard (`WHITEPAPER.md` §§3.2, 7, 8, 9 and PT-BR, `DECISIONS.md` §2,
  `prototype/insurance.py`). See E1, E2.
- **P0-3** Enforce the 6-of-7 stress tier on Bitcoin L1 through asymmetric
  CSV (`prototype/sfd-vault/src/oracle_set.rs`, `WHITEPAPER.md` §5,
  `ARCHITECTURE.md` §2). See C2, G5, D4.
- **P0-4** Authenticate breaker and supply context in the emulation layer
  (`prototype/bound_amm.py`, `composed.py`, `cap_ladder.py`). See P1.
- **P0-5** Mandatory document synchronization: SSOT and EN ↔ PT-BR parity
  (`spec/params.json` and `scripts/check_docs_sync.py`, both new;
  whitepapers, architecture, roadmap, Phase 1 plan, runbook). See D1–D8.

### Block 2 — Structural code and protocol remediations (P1/P2)

- **P1-1** Sub-satoshi stability accumulator (`prototype/insurance.py`).
  See P2, G2.
- **P1-2** Fix `breaker_hold` vs `hard_override` precedence
  (`prototype/recentre_policy.py`). See P3.
- **P1-3** Align the roll-fee cap (52 vs 53 bps). See P4.
- **P1-4** Harden the cap ladder (`prototype/cap_ladder.py`). See P5, E3.
- **P1-5** Fix `router.py` and identity validation in `amm.py`. See P6, P8.
- **P1-6** Rewrite the forwards specification (§4.4) and the cost proofs
  (§6): 2x collateral and the [0.5x, 2.0x] guarantee stated plainly; saving
  tables in protocol-cost vs all-in fiat-to-fiat columns; fintech comparison
  in absolute money. See E5, E6.

### Task DAG (TASK-01…18)

Each task counts as done only when its validation command exits 0.

| Task | Depends on | Target files | Change | Validation |
|---|---|---|---|---|
| TASK-01 | — | `spec/params.json` (new) | Create the SSOT with all parameters in force (`DECISIONS.md` §§1–20) | `python3 -m json.tool spec/params.json` |
| TASK-02 | 01 | `prototype/sfd-vault/src/cet.rs`, `tx.rs` | Fix the floor CET (step 0): omit an HP output below 330 sats and cover the mining fee | `cargo test --offline` |
| TASK-03 | 02 | `prototype/regtest/rehearse_wp5.py` | Add a regtest rehearsal leg confirming real step-0 (−50%) settlement | `python3 prototype/regtest/rehearse_wp5.py` |
| TASK-04 | 01 | `prototype/sfd-vault/src/oracle_set.rs` | Relative CSV: 6 blocks on the 5-of-7 grid vs 0 on the 6-of-7 grid | `cargo test --offline oracle_set` |
| TASK-05 | 01 | `prototype/insurance.py` | Sub-satoshi accumulator (10^18) in stability accrual; fix the 52 vs 53 bp cap | `python3 scripts/verify_insurance_properties.py` |
| TASK-06 | 01 | `prototype/recentre_policy.py` | CL half-width floor of 25 bps; fix `breaker_hold` vs `hard_override` precedence | `python3 scripts/verify_cadence_properties.py` |
| TASK-07 | 01 | `prototype/oracle/booking.py`, `bound_amm.py` | Derive `breaker_active` automatically from the ledger's round history | `python3 scripts/verify_bound_amm_properties.py` |
| TASK-08 | 07 | `prototype/composed.py`, `cap_ladder.py` | Derive USD supply from engine + round; near-miss depegs, fund gate at least 2.5%, pause on draw | `python3 scripts/verify_cap_ladder_properties.py` |
| TASK-09 | 07 | `prototype/router.py`, `amm.py` | Count BTC leftover in the router, validate signatures in `quote_swap`, refuse whitespace-only `lp_holder` | `python3 scripts/verify_router_properties.py` |
| TASK-10 | 01 | `prototype/amm.py` | Optional `weekend_surcharge_bps` parameter for daily-fixing pairs | `python3 scripts/verify_amm_properties.py` |
| TASK-11 | 01 | `WHITEPAPER.pt-BR.md` §§7–8 | Insert the 1 bp roll fee into tables and text for full parity with `WHITEPAPER.md` | EN vs PT-BR diff review |
| TASK-12 | 01–11 | `WHITEPAPER.md`, `ARCHITECTURE.md`, `ROADMAP.md` | Update decisions already taken (rollup, BULL2, AMM, 2 FROST keys + nonce DKG) and fix §3.6, §3.10, §12.4, Appendix B | `python3 scripts/audit_currency_math.py` |
| TASK-13 | 12 | `PHASE1_PLAN.md`, `PHASE1_PLAN.pt-BR.md`, `runbook.md` | Synchronize completed WP5/WP6 Signet checkboxes and update real test counts | Cross-checked status |
| TASK-14 | 12 | `WHITEPAPER.md` §§3.2, 4.4, 6, 7, 9 (+ PT-BR) | Document dynamic funding + omnibus BULL2 pool, 2x forward collateral, all-in tables | Review against the adversarial review |
| TASK-15 | 01–14 | `scripts/check_docs_sync.py` (new) | CI validator checking `spec/params.json`, EN/PT-BR parity, and test counts | `python3 scripts/check_docs_sync.py` |
| TASK-16 | 05–10 | `scripts/abm_stress_sim.py` (new) | Stochastic jump-diffusion simulator testing HP, LP, and fund solvency under −50% to −70% crashes | `python3 scripts/abm_stress_sim.py --seed 20261217` |
| TASK-17 | 01–16 | `prototype/tests/` (new `test_adversarial_regressions.py`) | Consolidate regression tests for P0-1, P0-3, P0-4, P1-1, P1-2, P1-4, P1-5 | `python3 -m unittest discover -s prototype/tests` |
| TASK-18 | 17 | Whole repository | Run the full suite (Rust + Python + oracle + property checks + docs sync + simulate) | `cargo test --offline && python3 simulate.py && python3 scripts/check_docs_sync.py` |

### Twelve architectural improvements (M1–M12, v0.2 → v1.0)

| ID | Proposal | Problem solved | Technical direction |
|---|---|---|---|
| M1 | Continuous dynamic funding rate | HP flight in bear markets (E1) | Kinked curve from 3% to 50% APY by HP utilization, settled weekly at the roll |
| M2 | Omnibus DLC vaults + L1 batching | Weekly L1 cost and the online-user requirement (C3) | Group vaults into collective pools with batched rolls and safe signature delegation |
| M3 | Weekend surcharge & dynamic widening | Weekend free option (C4, G4) | Raise the AMM fee to 25–50 bps and widen the CL band from Friday 21:30 UTC to Sunday 22:30 UTC for daily-fixing pairs |
| M4 | Digit decomposition in the oracles | `vault_id` privacy leakage (C6) | Generic numeric attestation (dlcspecs), so one announcement settles thousands of vaults without revealing identities |
| M5 | BFT bulletin board on the rollup | Fork risk in `bulletin_board.py` (C5) | Anchor DKG commitments, claims, and roster rotations in a minimalist rollup contract |
| M6 | Configurable HP leverage (1.5x / 2x) | 35% HP ruin at 2x (E1) | Offer vaults with a larger HP collateral ratio (for example 200% HP / 100% user = 1.5x long), widening the band to −66% |
| M7 | Insurance-fund tranching | Deficit 4x the fund in −60% gaps (E3) | A subordinated BTC staking layer, paid from part of the mint/redeem fee, absorbing gaps between −50% and −65% |
| M8 | Dynamic anti-TWAP-arbitrage fee | TWAP-lag drainage in crashes (G1) | A dynamic redemption fee proportional to the divergence between the 1-hour TWAP and the 5-minute spot during high volatility |
| M9 | Docs-as-code (automatic sync CI) | Chronic drift among 23 documents (D1–D8) | `scripts/check_docs_sync.py` validating `spec/params.json`, EN/PT-BR parity, and test counts in CI |
| M10 | Agent-based stochastic simulator (ABM) | No feedback-loop modeling (E1, E4) | Simulate jump processes (Merton jump-diffusion) with rational HPs, LPs, and arbitrageurs reacting simultaneously |
| M11 | Fractional backstop routing | Whole-vault rigidity in `router.py` (P6) | A partial-redemption buffer pool on the rollup, breaking large orders without pre-sized vaults |
| M12 | Anti-griefing keeper protection | 31-minute bounty sniping (G3) | A refundable deposit or minimum gas/protocol fee on not-due recentrings that reset age clocks |

## Remediation status

**Dated update, 2026-12-17 (gate C8 remainder 7 in `GATES_C7_C8.md`).**
This table was re-checked row by row against the tree at `8036f00`
(design 0.10.0; **35/37 v1.0 slices = 94.6%, beside 40.8% of the
full Phases 0–5 vision**, `V1_RULER.md`), because the earlier
integration snapshot still listed slices that have since closed as
open — exactly what this document's own update rule forbids. The
catalog of findings above is unchanged, word for word; only the
status below moved, and the original integration suite is kept,
labelled as the snapshot it was. **Fixed / closed** means a commit
plus a test that reproduced or judges the defect; where the closure
is emulation, the row says emulation and names what emulation does
not prove. **Designed/simulated** is not solvency, adoption, or a
live build. **Open / honest limit** stays open. Where the evidence
in the tree did not settle a row, the row stays open with the reason.
The verdict is unchanged: nothing here authorises mainnet.

Count of the 34 audited findings at `8036f00`, by this table:
**24 fixed or closed** (several in labelled emulation, limits in
their rows), **5 partial or open** (D2, D7, E1, E3, E4), and **5
honest post-v1.0 limits** (C2, C3, C5, E2, G5). That count is a
catalog bookkeeping line, not a progress percentage: progress is
35/37 = 94.6% of v1.0 beside 40.8% of the full vision, gates C7 and
C8 open. A critical defect found *after* this audit, by the C8
adversarial pass, is recorded in its own dated addendum below; it is
not one of the 34 and is not hidden inside their count.

| Item | Status | Evidence (commit + test) |
|---|---|---|
| D1 — roll fee missing in PT-BR | fixed | `a8e06ef`; `check_docs_sync.py` EN/PT-BR pairs (114 checks, 0 failed, re-run for this update) |
| D2 — decided items listed as open | audited items fixed; rewrite open | `21d2054` fixed the items the audit named. Since then the design moved again: the whitepaper/architecture body is v0.3.0 text (no cohort buckets, no tails) under a dated superseding note, and the full rewrite is a named open C7 remainder (`GATES_C7_C8.md`). A note is not the rewrite, so this row does not close |
| D3 — contradictory Signet status | fixed | `c595053` (WP5 done, block 335268; the WP6 Signet roll maturing 2026-12-22 is a dated observation, not a result, and its failure reopens ruler slice A8) |
| D4 — obsolete FROST specification | fixed | `21d2054` two group keys + per-event nonce DKG, EN/PT-BR/architecture; actual 5-of-7/6-of-7 shares later completed both tier CETs on regtest (`6d72560`, slice A9, 21/21) |
| D5 — inconsistent test/check counts | fixed as checked counts | `c595053`, `aa9f2a2`; docs-sync fails on drift. Current counts were re-measured by collection at `8036f00` (1,128 prototype / 507 oracle / 142 Rust `#[test]` / 98 root), which is not a complete run on that head — the complete 1,128/507 suites and regtest re-runs on the new head are an open C7 remainder, and there is no hosted CI |
| D6 — circular SATCAD, SATNOK omitted | fixed | `21d2054` |
| D7 — mixed BTC regimes, stale EUR/USD | labelled, not rewritten; open | `21d2054`: regimes and the 0.39–0.81% EUR/USD difference stated before the sections, historical numbers kept dated. Harmonising them belongs to the open whitepaper rewrite (D2), not to a silent edit |
| D8 — duplicated reference, JPY inconsistency | fixed | `21d2054` text; code synced at integration: TTB 159.40, bank net ¥1,592,500, saving +¥13,196.75 (~US$ 82.14) in `simulate.py` and `audit_currency_math.py` (167/167) |
| C1 — floor CET deadlock (−50%) | fixed, and extended past the floor | `24fe91b` dust HP output omitted, user 2C minus fee shortfall, regression failed before; `97337d3` regtest step-0 confirmed (single output, 222,022 sats). The C8 pass then found the same cliff one step further out (no CET below the floor at all); per-vault tails 301/302 are built and regtest-confirmed single-oracle 19/19 (`82f854c`, DECISIONS 37) — see the C8 addendum for what still has no chain spend |
| C2 — 6-of-7 not enforced on L1 | priority window built; absolute enforcement an honest post-v1.0 limit | `b0e1d29`: stress final at maturity, normal at maturity+3,600 s, CSV rejected with proof, regtest 49/49. Script cannot see breaker state; after the window 5-of-7 is valid again if no stress CET confirmed. Trigger to reopen: new covenant/introspection capability in production Bitcoin |
| C3 — weekly roll vs passive self-custody | honest limit | `54984e9` weekly co-sign and L1 cost stated. What now exists is machinery, not passive custody: the driver's own regtest roll end to end (`7521a60`, slice A8, 33 checks) and a keeper roll whose co-sign refusal settles the attested CET alone (`d4a8717`, slice A13) — both with test oracles and caller-supplied co-sign status, no interactive MuSig2 transport session. Omnibus/batching (M2, SOL-09 Tier 2) unbuilt by decision (DECISIONS 23, option C); a user offline for weeks still cannot roll |
| C4 — daily fixing vs 5-minute TWAP | closed in emulation, unbound | `54984e9` limit stated; `bd31352` opt-in weekend surcharge 25–50 bp; then slice B11 (`49c1dbf`, DECISIONS 27): fail-closed weekend/30 h-staleness pause of swaps and deposits, wide genesis (CL ≥ 200 bps, A ≤ 10), sqrt-age staleness fee, withdrawals/claims never pause, 8/8; temporal CL widening rejected with numbers. Limit in the row, not under it: no bound class-B pool, signed class-B round or fixing feed exists, so clock and fixing time are caller-asserted, and the constants are scenario-chosen, not calibrated on real fixing gaps. "Same rate at 3 a.m. on Sunday" remains false and is not claimed |
| C5 — Joint-Feldman bias, no BFT board | honest limit | Still real, and not closed by the liveness work. `a49a3d0` deterministic pre-FROST QC consensus emulation and slice A14 (`4ddc84d`, DECISIONS 31: leaderless signed-evidence flood, partition/drop/delay/crash harness, 11/11, fail-closed outside the stated bound) remove the board from the critical path in emulation; neither fixes the Joint-Feldman rushing-dealer bias in the DKG, anchors anything on a rollup, or proves Byzantine liveness (late adaptive injection can cost a round, measured fail-closed). Noise_XX is still a specification only (`docs/sol10-noise-xx.md`, "not implemented"): no vetted library, transport not confidential or forward-secret today. One process still holds the operators |
| C6 — `vault_id` privacy and censorship | closed in emulation (cohort buckets, not digit decomposition) | Slice A15 (`e06e25d`, DECISIONS 33 and 36): literal digit decomposition rejected with numbers, one vault-id-free announcement per (currency, maturity) cohort built instead — variable-length cohort pre-signing in Rust, regtest cohort CET spends from real threshold shares (26/26, including a 1.5x cushion bucket), driver pinning `cohort_set_id`, per-operator DKG/transport, 1.5x band [P0/3, 2.0x]; cohort tails by full enumeration, 5,501 buckets a tier in emulation (`b0cec4f`, DECISIONS 38). Limits: logical operators in one physical process, **no cohort tail CET spent in regtest** (C8 remainder), WP5 cohort complete/roll refuse by name, driver 2x only. Privacy precisely: non-singling-out by the oracle, not anonymity — funding amounts and timing stay public |
| P1 — unauthenticated safety assertions | fixed in emulation, stated residue | `0141dd7` breaker derived from signed ledger rounds, contradicting bool refuses; `3bb1b28` supply derived from engine + attested round; slice A10 then signed the round itself with actual FROST tier shares and a per-operator signing session (`ec791b0`, `5135f01`, `33aef0c`), engine fail-closed. `now` and caller identity remain emulation inputs, the unsigned round is still caller-supplied (no independent price verification per operator), and the ABI rule in `docs/sol11-tcb-abi.md` has no deployed contract behind it |
| P2 — stability fee floored to zero | fixed | `9b2a5c8` exact sub-satoshi accumulator; insurance verifier 240,845 checks, 0 failures |
| P3 — `breaker_hold` / `hard_override` inversion | fixed | `30a4d28` 25 bp effective half-width floor, hard ≥ soft; cadence verifier 523,382/0 |
| P4 — 52 vs 53 bp roll-fee cap | fixed | `9b2a5c8` literal 52 in any rolling 365-day window; exact semi-open statement in DECISIONS 22 |
| P5 — cap-ladder gaps | fixed in emulation | `3bb1b28` depeg accumulator/budget, fund ≥ 2.5% promotion gate, draw pauses mint; verifier 1,613,004/0. Slice B5 (`78986da`, DECISIONS 24) then wired the effective cap into `check_mint` itself, ledger-derived fund, journaled and re-judged on replay. The cap is code in one process, not an immutable contract, and has no L1 carrier between bilateral strangers (C8 remainder 3) |
| P6 — suboptimal router | fixed, whole vaults and fractional in emulation | `f55d69e` leftover-aware objective, validated quote rounds; router verifier 212,803/0. Fractional routing (M11) closed as slice B13 (`e0d6916`, DECISIONS 26): denomination ladder + exact multi-vault subset router, 13/13, no buffer pool; exact only at the ladder unit, re-laddering at roll not wired. The router backstop still refuses out-of-band quotes — admitting tail 302 needs a versioned quote decision (C8 remainder 5) |
| P7 — circular validation in `simulate.py` | closed | Slice B9: all 30 inline sections re-derived from published literals without importing `simulate` (`a5ed37d`; `tests/test_simulate_independent.py` and siblings), and the 14 real defects that isolated were fixed (`bea1983`), every expected failure converted to a passing regression at full strength, numbers moved in DECISIONS/whitepaper/plan EN+PT-BR and roadmap with them. Declared scenarios, not measurements: a correct simulation proves nothing about a real peg |
| P8 — whitespace holder identities | fixed | `f55d69e` single `validate_id` |
| E1 — HP structural insolvency | designed, simulated and wired in emulation; **not proven, open** | `44d1611` capped kinked funding, `0b62e61` ABM, `f7a004c` council, DECISIONS 21–22; uncapped 30–50% rejected. Since then the decided economics were wired (slice B10: bonded capacity registry `7601131`, journaled funding and capped mining-fee pass-through `f481f42`, 1.5x class across L1 terms, CET grid and journal `ce16d46`) and judged with a complete who-pays ledger (slice B8, `bd4c3f8`, DECISIONS 30) — which found the opposite of comfort: at 20 sat/vB and 3% funding a 10,000 vault loses the HP **161 bp a year on a flat price**, mining-fee breakeven notional 16,701. No holder-tolerable fee makes a 2x long whole in a bear year, and whether any HP capital shows up at these terms is unanswered. This row closes only on real-market observation, which v1.0 does not contain |
| E2 — BULL2 moral hazard | decision closed, build an honest post-v1.0 limit | DECISIONS 21 + dated section 2 amendment: tradability gated on the omnibus pool; DECISIONS 23 keeps Tier 1 bilateral and non-fungible. The pool is unbuilt, so the decoupled token does not exist — the hazard is removed by not shipping the instrument, not by solving it. Trigger: the DECISIONS 23 Tier-2 gates |
| E3 — isolation illusion, underfunded fund | corrected and gated; **tail carrier and deductible open** | `3bb1b28` 2.5% gate, wired into `check_mint` (B5); haircut quantified (`bd4c3f8`: a 5% fund covers a 2x gap only to −51.46%, −60% recovery 82.00%, BTC tranche rejected with numbers); the L1 settlement the fund was supposed to top up now exists per vault (tails, `82f854c`). Still open, named in `GATES_C7_C8.md`: the fund, protocol fees and cap have **no L1 carrier** between two bilateral strangers — who holds the fund BTC, pays the draw or enforces the cap is unbuilt; worst CET-grid deviation swept every US$ 1 is 50.4 bp at 2x and **83.0 bp at 1.5x**, past the fund's 50 bp deductible, question undecided; B8 time-to-fund includes swap revenue from a pool Tier 1 does not have (declared scenario) |
| E4 — asymmetric LP risk, fragile margin | statement corrected, margin measured; **real margin open** | `54984e9` risk statement; `0b62e61` ABM LVR (base margin +0.34%/yr, negative in stated stresses); class-B pause (B11) bounds the stale-fixing leg in emulation. No live pool, liquidity or informed flow exists, so the measured margin is a scenario result, and the C8 pass states its own limit here: no own AMM invariant exhaustion |
| E5 — forwards do not guarantee the rate | fixed in docs; capped candidate disabled | `54984e9` 2x collateral, [0.5x, 2.0x]; `1138b1a` disabled SATX collar, wrong-way risk stated; `simulate.py` no longer prints "Guaranteed" for the capped forward, locked by `tests/test_gate_surface_claims.py` (`8036f00`) |
| E6 — full-journey costs omitted | fixed in docs and in the ledger | `54984e9` protocol vs all-in two-column costs; slice B8 (`bd4c3f8`) put L1 mining fees from real transaction vsizes and whole-journey costs into the who-pays ledger with conservation asserts, and slice A12 (`35a3abd`) priced fee-market survival with a mandatory cap. Fiat on/off-ramp spreads and tax incidence remain declared assumptions, not measurements |
| G1 — TWAP-lag arbitrage | closed in emulation, not live | `44d1611` divergence fee (ABM crash-hour net 17.55 → 0.90 per 100); slice B10 (`f481f42`, DECISIONS 34) wired the signed v2 spot pair, 10% mint pause and M8 fee to the fund in the journal. Spot signing is not venue truth, and no live market has tried to drain anything |
| G2 — Sybil vault fragmentation | fixed | `9b2a5c8` accumulator (split equals single exactly) |
| G3 — keeper griefing, 31 minutes | fixed | `6cb012c` non-due recentre does not reset age/fees clocks; bound verifier 9,796/0 |
| G4 — weekend free option | closed in emulation, unbound | With C4: `bd31352` opt-in surcharge, then B11 class-B pause (`49c1dbf`). No bound class-B pool or fixing feed, so the weekend it pauses is a caller-asserted clock |
| G5 — L1 bypass by 5 oracles | window only; honest post-v1.0 limit | With C2 (`b0e1d29`). Added by C8 and still open: unilateral early settlement does not exist on the threshold and cohort paths (tier CETs carry `lock_time = maturity` or +3,600 s), so the ±30% early roll there is cooperative only — refusal plus a further fall settles at the tail clamp at maturity, nothing can be locked in early |
| G6 — CL vs StableSwap cross-arbitrage | fixed for creatable shapes | `bd31352` SS genesis >100 bp from oracle refused; measured +262,344c shape uncreatable, grid ≤ 0; AMM verifier 190,102/0 |
| M1 — dynamic funding rate | adopted modified, wired in emulation | DECISIONS 21: 3% to 12% hard cap, not 50%; journaled accrual without widening the 800 bp governance bound (`f481f42`). Wired is not funded: see E1 |
| M2 — omnibus DLC vaults + batching | honest limit, decided | SOL-09 decided 2026-12-17 by delegation, option C: Tier 1 bilateral for now, fungible Tier 2 a post-v1.0 limit (DECISIONS 23). Cohort buckets (A15) batch the *announcement*, not the collateral or the rolls |
| M3 — weekend surcharge & widening | closed in emulation; temporal widening rejected with numbers | `bd31352` surcharge; B11 (`49c1dbf`, DECISIONS 27) wide genesis and staleness pause, temporal CL widening measured and rejected rather than left pending |
| M4 — digit decomposition | closed in emulation by cohort buckets | With C6 (`e06e25d`, DECISIONS 33/36): the literal proposal was rejected with numbers and the vault-id-free cohort announcement built instead |
| M5 — BFT bulletin board | honest limit | QC emulation (`a49a3d0`) and the A14 leaderless flood (`4ddc84d`) only; no rollup anchoring, no vetted Noise_XX, DKG bias untouched — see C5 |
| M6 — configurable HP leverage | adopted and wired in emulation | 1.5x class, DECISIONS 21; ABM bear ruin 0.85% → 0.00% under stated assumptions; `ce16d46` carried it across Rust L1 terms/vault id, the per-vault grid, oracle sets, transactions and the Python journal (at −60% the 1.5x CET still pays the holder 100.00% vs 82.00% gap recovery at 2x). The WP5 driver stays 2x only, HP funding share is halved on lock, and no live HP has chosen either class |
| M7 — insurance-fund tranching | rejected with numbers | BTC tranche needs 43.8% of supply pre-funded for a −60% residual, paid 1.14% at 10x churn. A non-BTC tranche is a post-v1.0 limit with a stated trigger (a design answering custody/issuer, or fee revenue 10x larger) |
| M8 — anti-TWAP-arbitrage fee | adopted, wired in emulation | DECISIONS 21–22 (over worst-of pricing); `f481f42` |
| M9 — docs-as-code sync CI | checker built; hosted CI open | `e8baa01` `spec/params.json`, `aa9f2a2` `check_docs_sync.py`, now 114 checks including manual/runbook commands and section parity (`6a19825`). It runs when someone runs it: **no hosted CI**, and it still checks no version string (C7 remainders) |
| M10 — agent-based simulator | built, then given a who-pays ledger | `0b62e61`, seed 20261217, deterministic, conservation asserts; `scripts/who_pays_abm.py` (`bd4c3f8`, 12 tests) names the payer per line. Limits in the council record and DECISIONS 30: daily steps, constant funding/supply, no HP hedging or capital cost |
| M11 — fractional backstop routing | closed in emulation | Slice B13 (`e0d6916`, DECISIONS 26): denomination ladder + exact subset router, 13/13, no buffer pool; limits in the P6 row |
| M12 — anti-griefing keeper protection | fixed by no-reset | `6cb012c`; a deposit/5 bp minimum was not adopted, with reasons |

### Dated addendum — the critical the C8 pass found after this audit

Not one of the 34, and recorded here so this catalog never reads as
the whole list of what was wrong. On 2026-12-17 the final adversarial
pass (`GATES_C7_C8.md`) reproduced that **out-of-band settlement did
not exist on L1**: no tail CET in any path, so on the README's own
example −50.0% paid 100% of face and −50.1% fell through to the
refund at 49.9%, and −60% refunded US$ 4,000 where the README printed
the intended clamped US$ 8,000. It was known in the depths (DECISIONS
30 and 33 call the clamp a model, not settlement proof) and had
vanished from the surface. The tails were then built the same day —
per-vault 303 CETs a tier, regtest-confirmed single-oracle 19/19
(`82f854c`, DECISIONS 37); cohort full enumeration, 5,501 buckets a
tier in emulation, cliff regression failing on the old code and
passing now (`b0cec4f`, DECISIONS 38) — and **gate C8 still does not
close**. Its remainders at `8036f00`, exactly as recorded there: no
cohort tail spend in regtest and threshold-tier tails library-tested
only; no unilateral early settlement on the threshold/cohort paths;
no L1 carrier for the fund, protocol fees and cap; grid deviation
50.4/83.0 bp against a 50 bp deductible, undecided; WP5 driver
completion not wired to tails, router backstop refusing out-of-band
quotes, a lifecycle-vs-engine fee line disagreeing on 301; no minimum
grace in the refund builder; and the closing council on the ruler not
held. Gate C7 is open beside it: no graded manual-only client report
(the rigorous technician graded 7.5/10, the hurried user 6/10, and no
third grade was invented), no hosted CI or complete run recorded on
the new head, the whitepaper/architecture rewrite, and manual
cohort/tail coverage. This addendum is a pointer; `GATES_C7_C8.md`
governs.

### Formal-solutions map (SOL-01 to SOL-15)

| ID | Outcome |
|---|---|
| SOL-01 k classes / volatility funding / discount | algebra exact above floor only; kappa1 under-compensates by factor k, corrected term busts the 12% cap — volatility fee and `rmax>=35%` rejected; issuance discount a capped Phase-2 candidate (`1138b1a`, DECISIONS 22). The 1.5x class itself is wired in emulation (`ce16d46`); the rejected terms stay rejected |
| SOL-02 worst-of / commit-and-settle / real band | worst-of proof exact but rejected as default (honest cost); disabled code `3ee5726`; zero-EV claim refuted (14/15 of face); real band as cost identity. M8, the adopted alternative, is wired in emulation (`f481f42`) |
| SOL-03 conditioned cap / R factor | **closed by decision** (slice B12, `917335f`, DECISIONS 28). The fund-conditioned cap is built and enforced in `check_mint` (`78986da`, DECISIONS 24 — the earlier "not in `check_mint`" note is superseded). The corrected R candidate (`cap_ladder.corrected_redemption_factor`, exact Fractions, 10 independent tests in `prototype/tests/test_sol03_r_factor.py`: the audited form cut only 50 where 100 was owed and went negative; the subtractive form cuts exactly the uncovered value, clamps in [0, Rold] and returns the shortfall) was then judged by council with numbers and **a global R rejected for Tier-1 bilateral** — no atomic carrier, the cut pays the safe vault's HP, a run is manufactured, par is broken — candidate pinned disabled by test (`prototype/tests/test_r_factor_decision.py`, 5/5). Reopening gate: the DECISIONS 23 Tier-2 gates plus an atomic ledger, in-transaction recipient and par-mint rule, all with numbers. Rejected is a decision, not a haircut that exists: beyond the fund, the holder bears the gap (E3) |
| SOL-04 KKT / class-B pause | **closed in emulation** (slice B11, `49c1dbf`, DECISIONS 27): fail-closed weekend/30 h-staleness pause, wide genesis, sqrt-age staleness fee, withdrawals never pause, 8/8; temporal widening rejected with numbers. Unbound — no signed class-B round or fixing feed, caller-asserted clock (C4/G4 rows) |
| SOL-05 SATX collar forwards | adopted modified, disabled, capped and wrong-way (`1138b1a`); nothing since has enabled it, and live forwards are a post-v1.0 limit |
| SOL-06 Mmin / 52 window / TCO | formula exact, stale-price headline rejected, inception-only minimum; 52 semi-open window exact. The small-vault question it left was decided with numbers in DECISIONS 32 (capped mining-fee pass-through; hard minimum and longer cycle rejected) and wired in emulation (`f481f42`) — the fee rate is a keeper observation, bounded by the cap, not authenticated |
| SOL-07 TRUC v3 + Pay-to-Anchor | measured on regtest (`97337d3`): package works, no hybrid self-relaying anchor; **option, not default** — fee-shortfall CET is default, and slice A12 (`35a3abd`, DECISIONS 29) built plain CPFP with a mandatory cap beside it, no live auto-bump driver |
| SOL-08 asymmetric timelocks | adapted: absolute maturity / maturity+3,600 s (`b0e1d29`); CSV and commit variants disproved as written; absolute enforcement post-v1.0 (C2/G5) |
| SOL-09 two-tier omnibus | Tier 1 is the prototype; **Tier 2 fungible SATX unbuilt by decision** (DECISIONS 23, option C delegated by the owner 2026-12-17: not rollup-held collateral, not a custom bridge, not bonded brokers; `docs/sol09-two-tier-omnibus.md`, exit accounting emulation). Cohort buckets do not change this: collateral stays bilateral and non-fungible |
| SOL-10 QC consensus / Noise_XX | deterministic pre-FROST QC emulation and the A14 leaderless flood built (`4ddc84d`); **Noise_XX specification only**, no vetted library, transport not confidential/forward-secret today, and the Joint-Feldman DKG bias untouched (C5). An honest limit, not a scheduled promise with a date |
| SOL-11 TCB / ABI | specification (`docs/sol11-tcb-abi.md`) + emulation derivation (TASK-07/08, signed v2 rounds in A10); no contract deployed, Schnorr-precompile gate open, rollup mint/redeem a post-v1.0 limit (trigger: target-testnet forced-exit demonstration) |
| SOL-12 thresholds / budgets / ids | depeg budget and `validate_id` built; threshold table verified w20-200 but not adopted (TASK-06 floor covers 1-9999); RAY dominated by exact rational |
| SOL-13 stratified immutability / oracle revenue | adopted modified as a decision: 50/25/25 fund/LP/oracles, not 50/30/20; hysteresis reduces chatter, does not eliminate it (DECISIONS 22). Stated plainly for this update: immutability has no contract to be immutable in, and B8 corrected the fund's mint/redeem share in the ledger to 60% (50% direct plus 20% of the other half, DECISIONS 30) — anyone reconciling the two sections should start there, not assume either number is live revenue |
| SOL-14 keeper griefing | fixed by no-reset clocks (`6cb012c`) |
| SOL-15 SSOT state / fixture isolation | `spec/state.toml`, archived-snapshot registry, isolated whitepaper-math tests (`a49a3d0`); the P7 rewrite this row used to leave open is closed as slice B9 (`bea1983`) |

### Integration suite (TASK-17/18, run 2026-12-17) — historical snapshot

Kept as recorded; it describes the tree of that integration, not the
tree at `8036f00`. What was and was not run on the current head is
`GATES_C7_C8.md` section 3 — in short, counts re-measured by
collection (1,128 / 507 / 142 Rust / 98 root), Rust full release
141 lib + 1 bin passed, the oracle's complete 501/501 run belongs to
the pre-tail head `c65e835`, and the complete 1,128/507 suites on the
new head have not been run. No green number below may be quoted as
current.

Rust `cargo test --offline --release` 113 passed (112+1), exit 0;
`prototype/tests` 902 tests OK (24 skipped); `prototype/oracle/tests`
410 OK; `tests/test_whitepaper_math.py` 6 OK; `simulate.py` exit 0;
`check_docs_sync.py` 91/91; `audit_currency_math.py` 167/167; ABM
`--seed 20261217` exit 0 (2,000 pooled paths/scenario). Regtest legs
(49/49) were run by the Rust front, not rerun at integration. The
first integration run found five stale property-test pins of the old
router/cap-ladder defects; they were inverted to the fixed behaviour
with stronger assertions, then the full suite passed.

### Still open, plainly

At `8036f00`, with `GATES_C7_C8.md` governing the gate lists: the
whitepaper/architecture rewrite and the labelled price regimes inside
it (D2, D7); whether HP or LP capital shows up at the decided terms,
and solvency through a real gap (E1, E4 — unanswerable inside v1.0);
the insurance fund's L1 custody/carrier, protocol-fee collection and
cap enforcement between bilateral strangers, and the 83.0 bp grid
deviation against a 50 bp deductible (E3); a cohort tail regtest
spend and a threshold-tail rehearsal; unilateral early settlement on
the threshold/cohort paths; WP5 completion wired to tails, the router
quote decision on 302, the lifecycle/engine fee line on 301, and a
minimum grace in the refund builder; hosted CI and a complete run
recorded on the current head; the graded manual-only client report
and manual cohort/tail coverage; and the closing council on the
ruler, which has not been held. Honest post-v1.0 limits, never gates:
absolute 6-of-7 L1 enforcement beyond the 3,600 s window (C2/G5);
omnibus, batching, passive self-custody and tradable BULL2 (C3, E2,
DECISIONS 23); the Joint-Feldman DKG bias, rollup-anchored BFT and a
vetted Noise_XX transport (C5); independent operators, a real
network, commercial intraday FX, external audits, adoption and live
liquidity. Closed since the previous snapshot and no longer listed
here: KKT/class-B pause (B11), the SOL-03 R decision (B12, rejected
for Tier 1), independent validation of `simulate.py` (B9), fractional
routing (B13), vault-id-free cohort attestation (A15), the wired
funding/1.5x/M8 economics (B10) and temporal CL widening (rejected
with numbers, DECISIONS 27). TRUC/P2A is a measured non-default
option, not an open defect.

## How this document is kept honest

- This document is updated with every published block of remediation: the
  status table gains the real commit and the real test that proves the
  change, or the item stays open.
- **A false 100% is forbidden.** No percentage, milestone, or "fixed" mark
  may be claimed against a denominator that quietly excludes these
  findings, and no finding closes on the strength of a plan, a curve on
  paper, or a green suite that never reproduced the defect. Regression
  first: the test fails before the patch and passes after it.
- Economic redesigns (E1–E4, M1, M6–M8) close, at most, as *designed and
  simulated*. Whether rational capital actually funds the Hedge Provider
  side, and whether the peg holds through a real gapping crash, are
  questions only real-market observation over real time can answer; they
  stay labeled as unproven until then.
- Honest limits stay limits: Byzantine consensus and the Joint-Feldman
  DKG bias (C5/M5), a vetted Noise_XX transport, omnibus batching and
  passive self-custody (C3/M2), and absolute 6-of-7 L1 enforcement
  (C2/G5) are not present properties of the system. (Dated correction,
  2026-12-17: this bullet used to list vault-agnostic attestation
  (C6/M4) and fractional routing (M11) beside them; both have since
  closed in labelled emulation, slices A15 and B13, with the limits
  their rows state — emulation closing a slice never upgrades it to a
  live property.)
- If a finding above turns out to be wrong, the correction is annotated in
  the status table with evidence. The catalog is never silently rewritten
  to make the history look better.
- The verdict stands until the evidence changes it: **rejected for mainnet,
  approved as an engineering laboratory** — offline, regtest, and Signet
  only, no real funds.
