# SFD v1.0 ruler — closed denominator (2026-12-17)

[Português](V1_RULER.pt-BR.md)

This file fixes what "100% of v1.0" means, so progress is a count of named
slices with evidence, never an impression. It was inventoried from the tree at
`f7dab1d` (adversarial-audit remediation and DECISIONS 23 included) in three
parallel fronts: L1/oracle, engine/economics, docs/gates.

## Two rulers, always side by side

- **v1.0 (this file): 37/37 slices closed = 100% (DECISIONS 53 condition met, 2026-12-18: the first hosted push was unrunnable and C7 reopened at 36/37 by section 53's own trigger; the corrected push at `17d4fe4` was green in `ci.yml` and `regtest.yml`, job by job in `GATES_C7_C8.md`, last section).** Scope: the Tier-1 bilateral,
  non-fungible design decided in DECISIONS 23, for USD/EUR/BRL — design, motor
  and simulations reachable with only us and code: offline, regtest, Signet and
  labelled emulation. Emulation counts, and says it is emulation.
- **Full vision, Phases 0–5 (`ROADMAP.md`): 40.8%, derived.** Slice C3
  published reproducible phase weights and arithmetic in `README.md`
  (2026-12-17), replacing the inherited, non-auditable ~39%; the ~1.8-point
  difference is bookkeeping (half-credit for partial roadmap deliverables),
  not new work. Closing A9/B5/C3 and then B13/C5/C9 (with A10's consumer half) did
  not move it: the threshold deliverable stays partial (no independent
  operators, no transport signing session), the cap stays code, not
  immutable, fractional backstop routing is emulation inside the
  already-partial Phase-2 pool/AMM deliverable, and showcase, pending
  list and versioning are not roadmap deliverables; nor did B11/B12:
  the class-B pause is unbound emulation inside that same already-partial
  Phase-2 pool/AMM deliverable (no bound class-B pool can open), and B12
  is a council decision rejecting a mechanism, not a deliverable; nor
  A11/A12/B8: SATBRL on regtest with a test oracle and synthetic
  exact-step fixes stays the same already-partial (0.5) Phase-2 SATBRL
  deliverable, whose criterion is not a regtest rehearsal, and the
  fee-market builder and who-pays ABM are survival/economics evidence
  inside already-partial deliverables, not roadmap bullets of their
  own; nor A10/A14 or the B9 validation: the threshold deliverable
  stays partial (0.5) because one process still holds the operators
  on loopback/emulated carriers -- no independent operators, real
  network or commercial feed -- and independent validation is
  evidence inside the already-closed Phase-0 simulation deliverable;
  nor closing B9 or the B10 sub-slice: fixing the 14 isolated defects
  is correctness inside that same already-closed Phase-0 deliverable,
  not a new roadmap bullet, and the bonded capacity registry plus the
  capped mining-fee pass-through are emulation and a council decision
  inside the already-partial economics deliverable, still unwired from
  the engine journal; nor closing A13 or the A15/B10 sub-slices:
  the keeper's regtest roll (test oracle, caller-supplied co-sign
  status, exact grid steps) is evidence inside the already-partial
  (0.5) Phase-2 auto-roll deliverable, whose criterion is auto-roll
  on the threshold/rollup testnet, not a regtest rehearsal, cohort
  buckets stay inside the already-partial threshold deliverable
  (transaction layer, driver and transport still missing), and the
  B10 wiring is one-process emulation inside the already-partial
  economics deliverable, 1.5x still missing; nor closing A8 or B10:
  the driver-level regtest roll is evidence inside the already-
  partial Phase-1 manual-roll deliverable, whose on-chain
  criterion is the dated 2026-12-22 Signet roll, and the 1.5x class
  is library terms/grid plus one-process journal emulation inside
  that same already-partial economics deliverable, with no live HP
  capital, driver mode or regtest spend; nor closing A15/C4/C6:
  cohort buckets closed in emulation (logical operators in one
  physical process, no independent operators, live network or
  commercial feed) stay inside the already-partial (0.5) threshold
  deliverable, and the manual plus its from-zero acceptance are
  v1.0 gates, not roadmap deliverables; nor did building the tails
  (2026-12-17, DECISIONS 37-38): the missing out-of-band settlement
  was a defect inside already-closed slices and the C8 gate, not a
  new v1.0 slice, and the tails are correctness inside the same
  already-partial threshold/economics deliverables, with no cohort
  tail regtest spend, independent operators, live network or real
  gap (`GATES_C7_C8.md`). Redefining v1.0
  must never look like a jump in progress: both numbers are reported
  together, every time.

A slice is **closed** only with code and tests/evidence in the tree. Partial
names the exact missing bit. Remaining items of
`ADVERSARIAL_AUDIT_2026-12-17.md` live here as slices or honest limits, not as
a separate endless queue. Calendar is neither waited for nor faked: the WP6
on-chain roll maturing 2026-12-22 is a dated post-slice observation with a
pre-registered reopening trigger if it fails.

## A — L1 / DLC / oracle (15/15)

| # | Slice | State | Evidence / exact missing bit |
|---|---|---|---|
| A1 | Vault terms + CET grid, integer sats (USD/EUR/BRL) | closed | `sfd-vault` terms/cet; floor-deadlock regression |
| A2 | Taproot DLC transaction set (adaptor sigs, 303 CETs a tier — 301-step grid plus the two tails of DECISIONS 37 — refund, roll shapes, secret-free verifiers) | closed | Rust tx module (113 Rust tests at closing; 142 `#[test]` in the tree 2026-12-17 after the tails), cross-language vector; per-vault tails regtest-confirmed single-oracle 19/19, threshold tails library-tested only (C8 remainder) |
| A3 | Regtest consensus rehearsal (wrong-step rejected, priority window, refund, rolls) | closed | regtest rehearsal, 49/49 |
| A4 | Signet WP5, single oracle (SATUSD+SATEUR CETs confirmed, block 335268) | closed | dated on-chain record, 2026-12-15 |
| A5 | Chain view + broadcast safety / preflight | closed | chainview, preflight, property verifiers |
| A6 | Single-oracle rounds + DLC attestation (TWAP, cross halt, nonce registry) | closed | oracle/dlc/bip340, live round records |
| A7 | Threshold crypto per operator (DKG, FROST, transport, bulletin board, QC safety) | closed (loopback/emulation) | frost/threshold/transport/consensus modules + tests |
| A8 | WP6 roll end-to-end driven by the driver itself | closed (regtest) | the driver's own functions in runbook order against a throwaway regtest node (`prototype/regtest/rehearse_driver_roll.py`, 33 checks): setup, real Core wallet PSBT signing, funding/CET confirmation through bound chain reads (`regtest_chain.py` keeps chainview's complete-set/prevout/header/sequence/unspent rules over one local node, `corroborated=False` by name, 7 tests), exact top-up 95,738 sats derived and funded by the driver at −30% into the reopened 317,460-sat vault, withdrawal 50,782 sats at +30% into 170,940, fees and who-pays exact from bound prevouts, reopened grid settled at par and reopened refund confirmed after its locktime (`prototype/regtest/DRIVER_ROLL.md`). Limits: one local node, not the Signet quorum; test oracle, synthetic exact steps; both keys/wallets in one rehearsal, no interactive MuSig2 session; fixed 200/300-sat fees in an empty mempool (roll ~1.3–1.4 sat/vB, A12 bump not wired into the driver); no second-cycle driver command (reopened CET/refund are labelled consensus checks). Signet roll 2026-12-22 = dated observation, failure reopens A8 |
| A9 | Threshold shares complete a real CET | closed (regtest) | actual DKG 5-of-7/6-of-7 shares completed both tier CETs, 21/21, consensus rejected the cross-tier secret; one process held the operators, independence not proved |
| A10 | Signed v2 price round | closed (emulation) | producer, consumer and transport session all in tree: v2 round signed by actual FROST tier shares (7/7 + 13/13), engine mints/redeems/roll-checks fail-closed (4/4 + 7/7), and a per-operator FROST signing session in `tier_operator` over transport (5/5 new tests; session binds tier/epoch/pubkey/pinned set/round hash/signer set/attempt, attempt durable before any envelope leaves, identifiable abort, fail-closed refusals; loopback round consumed by the real engine, stress tier redeems). Limits: one test process holds the operator objects, loopback is labelled emulation, unsigned round is caller-supplied (no independent price verification per operator), signing-session liveness under fault not proven (A14 covers dissemination) |
| A11 | SATBRL vault settled | closed (regtest) | funded, settled and rolled in both shapes (top-up −30%, withdrawal +30%), 23/23, synthetic labelled PTAX-midpoint fixes through the real `brl_leg`, consensus rejected the wrong-step attestation (`prototype/regtest/SATBRL.md`). Limits: test oracle, not a threshold set or signed round; synthetic fixes landing exactly on grid steps; one miner-paid funding output; mocktime; nothing about Signet, live feeds or a real peg |
| A12 | Fee-market survival | closed | plain v2 CPFP bump builder (`prototype/fee_market.py`, 21/21), who-pays per line, mandatory fee cap with refusal past it, a planned roll priced as the CPFP child itself (standalone CET bump refused then), refund-deadline assessment; regtest congestion rehearsal with real mempool/RBF/miner selection at emulated scale (DECISIONS 29). Limits: no live auto-bump driver — unsigned transaction, caller-observed state/market/clock; not wired into Rust/CLI; integer sat/vB; exact-input funding with no change and a top-up roll have no unilateral bump path |
| A13 | Auto-roll keeper on-chain | closed (regtest) | `keeper_chain.py` carries the emulated keeper's due decision to a chain: co-signed top-up and withdrawal rolls confirmed in regtest (34 checks, amounts read back from the confirmed transactions), co-sign refusal/timeout settles the attested CET alone — corrected from the ruler's original "refusal → refund", which at −30% would pay the refusing party 47,719 sats (DECISIONS 25, 35) — pre-signed refund only when no attestation ever arrives, HP-refusal settlement not fee-free in v1.0 (`prototype/regtest/KEEPER.md`, 13 tests). Limits: test oracle, not a threshold set; caller-supplied co-sign status, not an interactive MuSig2 transport session; exact grid steps rehearsed (off-grid divergence recorded by name, chain authoritative, unit-tested only); engine has no refund transition; one keeper process, caller clock, no mempool watching or fee bumping, mocktime, regtest coins |
| A14 | Oracle liveness under fault | closed (emulation) | leaderless signed-evidence flood (6+6 phases, DECISIONS 31) with partition/drop/delay/crash harness, 11/11: crash boundaries exhaustive (normal 21/21 two dead, 0/35 three; stress 7/7 one, 0/21 two), all 63 bipartitions, equivocation excluded, forged ballot rejected on arrival, outside the stated bound fail-closed and never two prices. Limits: one process, virtual clock, caller-chosen faults; crash/partition/drop/delay plus start-of-round equivocation, not full Byzantine liveness (late adaptive injection can cost a round, measured fail-closed); real sockets/skew/DoS/confidential channel are deployment limits |
| A15 | Digit decomposition (vault-id leak, C6/M4) | closed (emulation) | literal digit decomposition rejected with numbers, cohort buckets built instead (DECISIONS 33, closed in 36): one vault-id-free announcement per (currency, maturity) cohort, daily schedule, and all five named remainders built — (1) variable-length cohort pre-signing in Rust (`cohort_tx.rs`: real two-party MuSig2 exchange, secret-free gates re-deriving plan/points/txs, own `SFDC` v1 encoding, the 301-step per-vault path untouched; USD 278 CETs/tier at 2x, 360 at 1.5x), (2) regtest cohort CET spends from real threshold shares (`rehearse_cohort_cet.py`, 26/26 checks: 1.5x cushion bucket 3000 outside the 2x band and a 2x bucket confirmed, consensus negatives `non-final`/invalid Schnorr), (3) driver cohort choice pinning `cohort_set_id` in a hash-chained journal re-judged on reopen, and WP5 setup consuming the pin (no vault-id announcement created), (4) per-operator transport: leaderless flood of announcements/reveals plus dealerless Joint-Feldman DKG, FROST announcement shares and attestation shares per operator, equivocation as cryptographic evidence, (5) the 1.5x cohort band [P0/3, 2.0x] in Rust and Python with identical pinned vectors (359-360 CETs, 82 cushion CETs USD). Defects fixed with regressions: self-signed cohort accepted, unfundable agenda docstring, Python silently applying the 2x band to 1.5x totals, deterministic MuSig2 nonce reuse under standardized cohort terms. Tests: Rust 137 lib + 1 bin, 37 new Python, regtest 26/26. Limits: emulation (logical operators in one physical process, in-memory cohort operator without persistence/board/reshare, mocktime), WP5 cohort complete/roll refuse by name (refund is its recorded exit; settlement proved in regtest, roll from a cohort CET does not exist), driver 2x only, standardized terms make vault id non-unique per cohort/terms/parties, no live oracle, liquidity or peg proved. Privacy precisely: non-singling-out by the oracle, not anonymity — funding amounts/timing stay public. Dated addition 2026-12-17 (DECISIONS 38): cohort tails by full enumeration, 5,501 buckets a tier in emulation, cliff regression passing, about 293 debug CPU-seconds a full setup against 38.5 in release; **no cohort tail CET spent in regtest** (C8 remainder, `GATES_C7_C8.md`) |

## B — Engine / AMM / economics (13/13)

| # | Slice | State | Evidence / exact missing bit |
|---|---|---|---|
| B1 | Vault lifecycle ledger + state machine (USD/EUR/BRL) | closed | lifecycle + tests + property verifier |
| B2 | Engine mint/redeem/roll, derived supply | closed (emulation) | engine + tests; BRL has no live PTAX feed in the engine |
| B3 | Oracle-bound hybrid AMM (derived centre/breaker) | closed (emulation) | amm/bound_amm/recentre + tests |
| B4 | Router AMM+backstop, whole vaults | closed | router + tests + verifier |
| B5 | Insurance + stability fee + cap ladder | closed (emulation) | effective cap min(tier, max(tier-0, fund/2.5%)) in `check_mint` (DECISIONS 24); composed passes the ledger-derived fund, journaled and re-judged on replay; unfunded-promotion regression |
| B6 | Auto-roll + composition (insurance+autoroll+router, journal/replay) | closed (emulation) | autoroll/composed + tests |
| B7 | Bilateral forwards, 2x collateral, band [0.5x, 2.0x] | closed (emulation) | forwards + tests |
| B8 | Stress ABM with complete who-pays ledger | closed (emulation) | `scripts/who_pays_abm.py`, 12 tests, L1 mining fees from real transaction vsizes, whole-journey costs, churn fixed one-way (fund gets 60% of mint/redeem, not 50%), haircut quantified (5% fund covers a 2x gap only to −51.46%; −60% recovery 82.00%), conservation asserts per path (DECISIONS 30). Hard finding: a 10,000 vault at 20 sat/vB and 3% funding loses the HP 161 bp on a flat price; mining-fee breakeven notional 16,701. Limits: 2x class in the ledger only, daily steps, constant funding/supply, no HP hedging or capital cost, declared scenarios not measurements; time-to-fund includes swap revenue from a pool Tier 1 does not have (C8 finding), and the fund has no L1 carrier between bilateral strangers |
| B9 | Independent validation of `simulate.py` (P7, non-circular proof) | closed | all 30 inline sections re-derived from published literals without importing `simulate`, and the 14 real defects it isolated are fixed: keeper carve priced on the swap stack only (bucket 1,000, 5% carve kept by recorded council reasoning), both re-centring counts from the printed cadence run (888 and 2,847 a year), each currency's own fall (SEK 4.52%, NOK 3.48%, MXN 6.0%), range superlatives as widths, exact scenario prices ending negative-zero and cent errors, largest-remainder exact in aggregate while splitting can still shift sats; all 14 expected failures converted to passing regressions at full strength, DECISIONS/WHITEPAPER/PHASE1_PLAN EN+PT-BR and ROADMAP numbers moved with them, root suite 93 OK re-run at integration 7. Limits: declared scenarios, not measurements; correctness of the simulation proves nothing about a real peg |
| B10 | Wire the already-decided economics (DECISIONS 21–22) | closed (emulation) | all 4 sub-items wired: bonded HP capacity registry (DECISIONS 32), journaled funding accrual without widening the 800 bp governance bound, capped CET/roll mining pass-through re-checked on replay, signed v2 spot pair with 10% mint pause and M8 to the fund (DECISIONS 34), and the 1.5x class (HP 2C, total 3C, floor P0/3) across Rust L1 terms/vault id, the per-vault 301-CET grid, oracle sets, funding/CET/refund/roll transactions and the Python lifecycle, engine journal, keepers, DLC/threshold grids and economics wiring; legacy journals load as 2x, tampered class/total fails replay, conservation asserted per grid step and ledger line (23 new Python tests; Rust 130 lib + 1 bin; `scripts/b10_class_1_5x_stress.py`: at −60% the 1.5x CET still pays the holder 100.00% vs 82.00% gap recovery at 2x, at −70% 91.50% vs 61.50%, worst grid deviation 79 bp vs 40 bp on a 10 bp sweep — **dated correction 2026-12-17 (C8): swept every US$ 1 the worst is 83.0 bp at 1.5x and 50.4 bp at 2x, past the fund's 50 bp deductible, question open in `GATES_C7_C8.md`** —, HP funding share halved on lock, 1.20% vs 2.40% at 300 bp/yr). Limits: fee rate is a keeper observation (cap bounds, not authenticates), holder payments are ledger lines, bond UTXO is proof of funds at check time not a slashable lock, spot signing is not venue truth, wired motor USD/EUR only (BRL outside it), the WP5 driver stays 2x only (the A15 1.5x cohort band and a 1.5x cohort bucket in regtest came after this row was written, 26/26; cohort tails are emulation only, DECISIONS 38), no live HP capital, peg or solvency proved |
| B11 | SOL-04 class-B pause + CL widening (C4/G4/M3) | closed (emulation) | fail-closed weekend/30 h-staleness pause of swaps+deposits, wide genesis (CL >= 200 bps, A <= 10), sqrt-age staleness fee, withdrawals/claims never pause, 8/8; temporal CL widening rejected with numbers (DECISIONS 27). Limits: unbound emulation — no bound class-B pool, signed class-B round or fixing feed exists, so clock and fixing time are caller-asserted until oracle wiring derives them from the signed round; constants scenario-chosen, not calibrated on real fixing gaps |
| B12 | SOL-03 corrected R factor | closed (decision) | global R rejected for Tier-1 bilateral with council numbers (no atomic carrier, cut pays the safe vault's HP, run manufactured, par broken), candidate pinned disabled by test, 5/5 (DECISIONS 28); reopening gate = DECISIONS 23 Tier-2 gates plus atomic ledger, in-transaction recipient and par-mint rule, all with numbers |
| B13 | Fractional routing (M11) | closed (emulation) | denomination ladder + exact multi-vault subset router, 13/13, who-pays ledger, no buffer pool (DECISIONS 26, per 23); limits: exact only at the ladder unit, re-laddering at roll not wired, no dedicated fractional composed-hook test, pre-opened output vaults with matched HP |

Already decided, not reopened without new facts: dynamic funding adopted in
modified form (12% hard cap), 1.5x class, BTC subordinated tranche rejected
with numbers, worst-of divergence fee, Tier-1 bilateral / BULL2 gated on the
pool (DECISIONS 21–23). Churn, time-to-target-fund and the
quantified haircut beyond the fund are decided with numbers in
DECISIONS 30 (B8). B8's small-vault mining-fee finding is decided with numbers in
DECISIONS 32 (capped pass-through; hard minimum and longer cycle
rejected); that wiring is now closed in B10 (emulation, limits above).

## C — Docs / acceptance / gates (9/9, C7 conditional)

| # | Slice | State | Evidence / exact missing bit |
|---|---|---|---|
| C1 | Single source of truth + docs-sync | closed | `spec/params.json`, docs-sync 106/106 |
| C2 | Whitepaper EN/PT-BR parity and audit doc fixes | closed | D1–D6, D8 fixed; D7 labelled |
| C3 | Showcase README | closed | EN/PT-BR showcase, proven/emulation/limit flow diagram, reproducible Phase 0–5 weights = 40.8%, overclaims removed, docs-sync 106/106 |
| C4 | Manual/runbook as product | closed | bilingual manual as product (`MANUAL.md`/`.pt-BR.md`: exact prerequisites per track, from-zero tracks, text flow diagram marked proven/emulation/limit, real regtest numeric example with who pays each fee, common errors, what each proof does and does not prove, honest limits) and the operator runbook now bilingual in full parity, every documented command/path checked against the tree and locked by docs-sync (section parity, PT counts, subcommands and .py paths exist); real doc defects fixed (mixed working roots, CET comment under `confirm-refund` with the broadcast line missing, stale count narrative and DECISIONS range, regtest README still saying Signet was blocked, README design version 0.3.0 vs 0.7.0). C6 then executed it from zero (2026-12-17, `ACCEPTANCE_C6.md`), defects fixed and regression-locked, so C4 closes with C6; totals are the integrator's |
| C5 | `DECISIONS_PENDING` as a short open list with triggers | closed | short open list with triggers EN/PT-BR, long narrative archived dated, docs-sync 106/106 |
| C6 | From-zero acceptance (clean clone, manual only) | closed | executed 2026-12-17 against `4b92ccc`, recorded in `ACCEPTANCE_C6.md`/`.pt-BR.md`: track A 93 tests + docs-sync, track B cargo 130+1 clean build, prototype 1,096 (documented run FAILED its own WP5 gate: `cargo test` does not leave `wp5_setup`; explicit build line fixed in both manuals/runbooks, WP5 module 38/38 0 skipped), oracle 483, track C regtest 49/49, dry-run ledger not runnable as written (placeholders/stale round/cross-check pair/undue roll) fixed as labelled replay runbook 4.1 and verified; stale diagram/script status fixed; 8 docs-sync regressions failed before, 114/114 after. Not executed, named: track D Signet repetition (faucet+calendar), sibling rehearsals, cold cache, clone step. Integration (2026-12-17) did NOT re-run the full heavy Python suite as one block: it re-measured counts after the A15 merge (1,115 prototype, 501 oracle, Rust 138) and ran targeted cohort/WP5/root suites plus docs-sync, declared in CHANGELOG 0.9.0 |
| C7 | Hidden rigorous clients (manual-only, rigorous technician, hurried user) with grades | closed (hosted CI green at `17d4fe4`, 2026-12-18, after reopening at 36/37 on the unrunnable first push) | executed in part 2026-12-17 (`GATES_C7_C8.md`): rigorous technician 7.5/10, hurried user 6/10, counts exact and suites green on `c65e835`, oracle complete 501/501 on that pre-tail head; `simulate.py` "Guaranteed"/banner/verdict/`--help`, README quickstart and stale surface fixed and regression-locked, dated superseding note on the v0.3.0 whitepaper/architecture. Exact missing bits: no graded manual-only report reached integration (no grade invented), no hosted CI, no complete 1,128/507 run or regtest re-run on the new head, whitepaper/architecture rewrite, manual cohort/tail coverage and the stale `prototype/README.md`, plus the named list in the gate record; Dated addendum 2026-12-17 (hard14/15 integration, `GATES_C7_C8.md`): whitepaper/architecture rewritten EN+PT, manual and prototype README EN+PT current, workflows in tree (no hosted run yet), sweeps closed with declared residue, counts 1,132/525/107/146 Rust; still open: complete run on the final head + green hosted CI, hidden clients again (incl. graded manual-only), signed-format name residue, large translations, tx.rs split; Cycle-2 addendum 2026-12-17 (hard16): ROADMAP PT complete, DECISIONS PT index locked by test (42-45 indexed), translation policy and signed-format v3 proposed, not decided (DECISIONS 45), CI matrix fourteen rehearsals (fund dispatch-only), counts 1,201/525/111/153 Rust, docs-sync 133; still open: complete run, green hosted CI, hidden clients again, dated translations/policy, v3 residue, tx.rs; Cycle-3 addendum 2026-12-17 (hard17): DECISIONS 46-49 indexed in PT in the same commit, CI matrix fifteen rehearsals plus one probe (grid v2 and insured funding on push, fund dispatch-only, hosted times unmeasured), counts 1,237/535/111/163 Rust, docs-sync 133; still open: complete run, green hosted CI, hidden clients again, dated translations/policy, v3 residue, tx.rs  **Closing council 2026-12-18 (DECISIONS 53):** clients graded manual-only 7.0/10, technician 7.8/10, hurried 7.0/10 before the fixes; complete suites whole at the final head (Rust 165, prototype 1,265, oracle 538, root 113, zero skips), regtest matrix and affected rehearsals green; translation policy adopted, signed-format residue and `tx.rs` named limits. **Condition: the first hosted push run of `ci.yml`/`regtest.yml` on the published head must be green; red or timed out reopens C7 at 36/37 automatically** (met 2026-12-18 after the unrunnable first push reopened it, `GATES_C7_C8.md`). Dispatch addendum, same day (head `c642cb9`): regtest dispatch 15/15 plus fund 24/24 hosted (96 s job wall), properties 14/18 green in seconds, four reds fixed -- three stale scripts, one real minor WP5 `complete()` refusal defect that falsified no counted claim, so no slice reopens; both workflows on push now, prototype 1,266 by collection, `docs/ci-and-verification.md` section 3 |
| C8 | Final adversarial pass + closing council on this ruler | closed | adversarial pass executed 2026-12-17 (`GATES_C7_C8.md`): critical reproduced — no out-of-band L1 settlement, 49.9% of face by refund at −50.1%, US$ 4,000 at −60% against the printed US$ 8,000 — and the tails then built the same day: per-vault 303 CETs a tier, regtest-confirmed single-oracle 19/19 (DECISIONS 37), cohort full enumeration 5,501 buckets a tier in emulation (DECISIONS 38); conservation, who-pays, oracle window and cap attacks failed. Exact missing bits: cohort tail regtest spend, threshold tail regtest, unilateral early settlement on threshold/cohort, L1 carrier of the fund/fees/cap, grid deviation 50.4/83.0 bp against the 50 bp deductible, WP5 completion not wired to tails, router backstop out-of-band refusal, lifecycle-vs-engine fee gap on 301, refund builder minimum grace, audit catalogue lag, and the closing council not held; Dated addendum 2026-12-17 (hard14/15): cohort tails regtest 47/47, threshold tails 49/49, catalogue re-checked, refund grace/301 fee/WP5 pre-checks closed (DECISIONS 40), grid v2 decided not wired (39), early-settlement mechanism threshold-regtest 11/11 (41); exact remainder then: early wiring + cohort checkpoint spend, L1 carrier, grid v2 wiring, router 302, closing council; Cycle-2 addendum 2026-12-17 (hard16): grid v2 wired (23.2/30.0 bp), router quote v2 admits 302 and refuses 301 by name, funding one source (42), early settlement wired with cohort checkpoint 15/15 (44), closed insured cohort epoch fund 24/24 beside the proof that a global cap, compulsory fee and uninsured carrier are impossible (43); exact remainder now: per-operator transport (early + fund setup), Rust fund v2 fee output, v2 early settlement, v2 regtest, routed 301 not built, closing council (C8-8); Cycle-3 addendum 2026-12-17 (hard17): early transport per operator built in local emulation (46), grid v2 early price-zone edge and both v2 settlements 12/12 (47), Rust fund v2 fee output 18/18 with 84-sat WP5 dust declared (48), routed 301 mint leg refused with numbers and exit-only route built, 28,614-sat cliff measured (49); exact remainder for the council: DKG batches/fallback proposer, chunked fund-setup protocol, roll-tx v2 fee output, cliff and first-come ledger draw, global cap impossible, Noise_XX/DKG bias, independent operators/live network post-v1.0, closing council (C8-8)  **Closing council 2026-12-18 (DECISIONS 53):** remainders 1-8 judged one by one on criteria fixed before judging; final adversarial highs/mediums fixed or priced (50-52), zero `expectedFailure`; new depth (DKG batches, chunked fund setup, roll fee v2, announcement rows, tranche driver, CLI keys, ledger/L1 double counting -- both motors must not run on one vault -- successor, binary 2x, first-come draw) named limits outside the slice texts or inside the ruler's own post-v1.0 fund limit, triggers in `GATES_C7_C8.md`. |
| C9 | Versioning + honest label | closed | design 0.2.0, 0.3.0 (B11/B12), 0.4.0 (A11/A12/B8), 0.5.0 (A10/A14, B9 validation, WP5 binary gate), 0.6.0 (B9 closed, B10 registry + DECISIONS 32), then 0.7.0 (A13 closed, A15 cohort buckets + DECISIONS 33, B10 wiring + DECISIONS 34–35), then 0.8.0 (A8 driver regtest roll closed, B10 1.5x closed in emulation, C4 manual partial), then 0.9.0 (A15 cohort closed in emulation + DECISIONS 36, C6 from-zero acceptance and C4 with it; C7/C8 gates still open), then 0.10.0 (decided design change, no slice closed: per-vault tail CETs DECISIONS 37, cohort full enumeration DECISIONS 38, C7/C8 gate records with both gates still open; Rust crate 0.4.0 to 0.10.0), changelog EN/PT-BR with versioning rule and honest label, then 0.11.0 (2026-12-18, DECISIONS 39-53, C8 closed and C7 conditional on green hosted CI; not 1.0.0, because the hosted run was still ahead and 1.0.0 reads as a stable product), then 0.11.1 (2026-12-18, patch: measured hosted dispatches, one minor code fix, grids and fund on push; version decided the same day -- stay 0.11.x, 1.0.0 reserved for independent operators, WP6 observed, and real liquidity) |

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
the insurance fund's L1 custody/carrier, protocol-fee collection and cap enforcement between bilateral strangers (named C8 remainder, not silently assumed); Phase 4 scale and Phase 5 long-tail currencies beyond USD/EUR/BRL; non-BTC
tranche (trigger: a design answering custody/issuer, or fee revenue 10x
larger). The WP6 Signet roll on 2026-12-22 is a dated observation: if it
fails, A8 reopens.

## Method and closing label

Speed comes only from parallelism on disjoint fronts with one sequential
integrator; tests, acceptance, adversarial and hidden clients are never cut.
Exhaustive verification only when it blocks a slice, is a critical failure, or
is exposed by the slice — no more serial "parts" as a whole round. Closed 2026-12-18 by the closing council (DECISIONS 53), criteria fixed
before judging and every remainder judged in the open: C8 closed, C7
conditional on the first hosted push run being green, the full vision
re-scored unmoved at 40.8% (no partial deliverable met its roadmap
criterion). What remains is the named limits above and in
`GATES_C7_C8.md`, the hosted run itself, and the dated WP6 Signet roll
on 2026-12-22, whose failure reopens A8.

Mandatory label at closing: **100% of the design/motor/simulations on this
closed ruler, NOT a product — adoption zero, no live liquidity, real
stability/peg unproven, mainnet only on the owner's new express decision.**
A false 100% is prohibited.
