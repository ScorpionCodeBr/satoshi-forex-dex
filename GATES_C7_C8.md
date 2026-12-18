# Gates C7 and C8 — hidden clients and final adversarial pass (2026-12-17)

[Português](GATES_C7_C8.pt-BR.md)

**C7 CLOSED AGAIN, 2026-12-18 (DECISIONS 53 condition met, last
section of this file): the first hosted push was unrunnable and C7
reopened at 36/37 by section 53's own trigger; the corrected push at
`17d4fe4` was green in `ci.yml` (4/4 jobs) and `regtest.yml` (15/15
push rehearsals, fund skipped as dispatch-only in that run), so the
count is 37/37 = 100% of the design/motor/simulations, beside 40.8%
of the full vision, NOT a product. Same day, the hosted dispatches
measured the fund 24/24 and the full property grids, four reds fixed
(three stale scripts, one real minor defect), both workflows put on
push, design 0.11.1 -- last section of this file. The dated record
below stands as its days' evidence; where it disagrees, the last
section governs.**

**Verdict: neither gate closes in this round. 35/37 v1.0 slices =
94.6%, beside 40.8% of the full Phases 0–5 vision (`V1_RULER.md`).
Design, motor and simulations, NOT a product — adoption zero, no live
liquidity, real stability/peg unproven, mainnet only on the owner's
new express decision.** The adversarial pass found a reproduced
critical defect in the scenario the whole project says it fears; the
tails it demanded were then built the same day (DECISIONS 37–38), and
the remainders below are why the gates still do not close. Relabelling
them post-v1.0 limits to close 100% would be the false 100% the ruler
prohibits.

Why the rulers did not move: the missing tails were a defect inside
already-closed slices and the C8 gate, not a new v1.0 slice, so
building them closes no slice (35/37 = 94.6% stands); and they are
correctness inside already-partial roadmap deliverables (threshold,
economics), with no independent operators, live network, liquidity or
real gap, so the full vision stays 40.8%.

The client and adversarial fronts ran on clean copies of `c65e835`;
the tail fronts and this integration followed on top of it. Offline,
regtest and labelled emulation only; no real money, mainnet, deploy
or token.

## 1. C8 adversarial — critical found, tails built, gate still open

### Critical, as reproduced: out-of-band settlement did not exist on L1

No tail CET existed in any path (per-vault, threshold, cohort). Past
the band the only exit was the timelocked refund, each side's own
collateral. On the README's own example (US$ 10,000 face, `P0`
US$ 90,000, 11,111,111 sats per side): at −50.0% the floor CET paid
100% of face, at **−50.1% there was no CET** and the refund paid
**49.9% of face** — about 50 points for a 0.1% print, and a direct
bribe incentive at the floor. At −60% the L1 refund was **US$ 4,000
(40%)** while the README printed the intended clamped model,
US$ 8,000; 1.5x at −70% refunded 30% before any ledger fund; at
+100.1% the refund handed the user BTC worth 200.1% of face and the
provider lost the upside it had bought. Cohort buckets ended at the
same edges. It was known in the depths (DECISIONS 30 and 33 call the
clamp a model, not settlement proof) and had vanished from the
surface — no pending item, ruler limits silent, README printing the
intended number as a receipt.

### What was then built (2026-12-17)

- **Per-vault tails (DECISIONS 37).** Two more announced outcomes,
  **303 CETs a tier** in the single-oracle and both threshold-tier
  paths: step 301 below the floor pays the whole vault to the user,
  step 302 above the cap pays exactly the cap split; sentinels, never
  prices; pre-tail announcements fail closed; conservation for all
  303 outcomes, both classes. −60% now pays 22,222,222 sats =
  US$ 8,000 = 80% of face before fund/fees, −50.1% 99.80%, continuous
  at both boundaries. **Regtest-confirmed, single-oracle 2x USD,
  19/19 checks** (`prototype/regtest/rehearse_tail_cets.py`): on the
  US$ 100 prototype vault 301 confirmed as one 222,022-sat output
  after the 200-sat fee, 302 as 55,556 / 166,466, and consensus
  itself refused the floor/cap secret on the tail. Threshold tails
  are library-tested only.
- **Cohort tails (DECISIONS 38, `docs/cohort-tail-council.md`).**
  Council with criteria fixed before counting and every shape
  counted chose **full enumeration, 5,501 buckets a tier**, the same
  clamp, one nonce and one reveal, identical counts and byte sizes
  for every vault. Implemented in Python and Rust **in emulation**;
  the cliff regression failed on the old code and passes now (every
  bucket settles and conserves, no one-bucket jump reaches 1% of the
  total, band-only plans refuse by name). The measured price is real:
  about 38.5 CPU-seconds of pre-signing a vault in release, 759,340
  bytes stored, about 293 debug CPU-seconds a full setup — cohort
  suites belong in release. **No cohort tail CET was spent in
  regtest.**

### C8 remainders, exactly

1. **No cohort tail spend in regtest**, and **threshold-tier tails
   not rehearsed on chain** (library-tested only).
2. **Unilateral early settlement does not exist on the threshold and
   cohort paths.** Tier CETs carry `lock_time = maturity` (stress) or
   +3,600 s (normal), so the ±30% early roll is cooperative only:
   refusal plus a further fall now settles at the tail clamp at
   maturity instead of the refund, but nothing can be locked in
   early. Only the single-oracle path settles the attested CET alone.
3. **The insurance fund, protocol fees and the cap have no L1
   carrier** between two bilateral strangers (DECISIONS 35: ledger
   numbers; no CET output collects a protocol fee on chain). Who
   holds the fund BTC, pays the draw or enforces the cap is unbuilt.
4. **Grid deviation exceeds the fund deductible.** Swept every US$ 1,
   worst deviation is **50.4 bp at 2x and 83.0 bp at 1.5x**, not the
   40/79 bp a 10 bp sweep found (dated correction in the ruler); the
   fund's 50 bp deductible, described as absorbing CET-grid noise,
   does not absorb 83.0 bp. **Decided 2026-12-17 (DECISIONS 39,
   `docs/grid-deductible-council.md`), not yet wired:** the deductible
   is gap-only first loss and never meets the in-band deviation (a
   category error in DECISIONS 19's wording); constant-ratio grid v2,
   same 301 CETs, measured in emulation at exact worst 23.2/30.0 bp,
   is adopted. This remainder closes only when the named v2 slice
   (versioned terms, Python/oracle/Rust/threshold/WP5, vectors,
   regtest near the 1.5x floor) lands; interim tolerance 50.4/83.0 bp,
   bilateral, the fund does not cover it.
5. **Wiring gaps named in DECISIONS 37 — two of three closed
   2026-12-17 (DECISIONS 40).** WP5 completion is wired to the
   tails with the order reversed: a secret-free Rust `check-cet`
   cross-check (whole setup re-derived and verified, row and
   actual outputs) runs before the oracle nonce burns, for every
   outcome; 301/302 and the grid floor settle through the real
   binary offline, a tampered setup refuses unburned, a roll from
   a tail refuses by name. No tail was broadcast by that driver on
   any network. The 301 redeem fee is one rule in one source:
   nobody pays on 301, the user pays 10 bp on the grid and 302,
   conservation asserted, the bounded 10 bp floor step declared.
   **Still open:** the router backstop refuses out-of-band quotes
   (admitting 302 needs a versioned quote decision).
6. **Refund builder minimum grace — closed 2026-12-17
   (DECISIONS 40).** The builder floor is the drivers' 86,400 s;
   +1 s, +3,601 s (past the tier-window check, so threshold and
   cohort had the same hole) and +86,399 s refuse by name in Rust
   and at Python keeper registration. The two regtest rehearsals
   that built +3,600 s refunds were updated, not re-run here.
7. **Audit catalogue lag:** `ADVERSARIAL_AUDIT_2026-12-17.md` still
   lists closed slices as open against its own update rule; the
   Joint-Feldman DKG bias limit and vetted Noise_XX stay real limits.
   B8 time-to-fund also includes swap revenue from a pool Tier 1 does
   not have (declared scenario, now said in the ruler).
8. **The closing council on this ruler has not been held.** C8 is the
   adversarial pass plus that council; a pass alone does not close it.

### Attacks that failed (solidity, with evidence)

Conservation at all 301 grid steps, 2x and 1.5x, no exception (and
now all 303 outcomes and all 5,501 cohort buckets); who-pays is not
provider-profit-by-construction — the opposite, the provider loses
161 bp/year on a flat price at the stated terms, payer named per
line; the oracle 6-of-7 3,600 s window is real in code and its limit
declared precisely; cohort roll refused by name; class-B pause, cap
ladder, 1.5x, economics wiring, keeper 84 targeted tests OK, AMM 18
OK (no own AMM invariant exhaustion — a stated limit of the pass);
counts exact by collection at `c65e835`; no progress "100%" outside
the mandatory label. The defect was the tail, not the middle.

## 2. C7 hidden rigorous clients — executed in part, gate open

Grades as delivered: **rigorous technician 7.5/10, hurried user
6/10.** The manual-only front left run outputs but **no graded report
reached integration, so no manual-only grade is claimed here** —
inventing one would be exactly what the clients exist to catch; that
report is itself a C7 remainder.

What they verified on `c65e835`: every declared count exact (1,115
prototype with the WP5 binary gate and zero skips run in full by the
technician, Rust 137 lib + 1 bin, root 93, docs-sync 114, currency
audit 167, `simulate.py` byte-identical across hash seeds); economic
numbers reproduce to the basis point; integer discipline real; 0
broken links; no secrets, personal data or tracked junk. The hurried
user's measurements: first command at 84.3% of the README, 677 lines
of output with no verdict, and "Guaranteed" printed for a capped
forward.

Fixed and re-verified in this round:

- `simulate.py`: no "Guaranteed" for the capped forward (strike value
  inside the band, NOT guaranteed, payoff caps beyond it); laboratory
  banner first, `OK:` verdict last; `--help` is real help and unknown
  arguments exit non-zero; every AMM saving line says model, no live
  AMM/liquidity; USD/EUR/BRL ruler named, the rest labelled
  later-currency design. Locked by `tests/test_gate_surface_claims.py`.
- README EN/PT-BR: quickstart right after the laboratory paragraph,
  stale two-rulers sentence and 1.5x contradiction gone, the tail
  told in both halves (historical cliff and built tails with their
  evidence boundary), roll per path, 94.6% without a rounded-up 95%.
- A **dated superseding note** at the top of the whitepaper (EN/PT-BR)
  and architecture: body is v0.3.0 text, the ruler and DECISIONS
  govern. A note is not the rewrite.
- Versions aligned (section 4) and counts re-measured (section 3);
  ruler bottlenecks, B10 limits and grid deviation corrected.

### C7 remainders, exactly

1. **No hosted CI, and no complete run recorded on the new head.**
   The oracle's complete **501/501 run was on the pre-tail head
   `c65e835`** (2026-12-17, documented command, 0 failures, 0 skips) —
   real evidence for that tree, not proof of this one. On the merged
   tree the counts are 1,128 prototype / 507 oracle / 142 Rust
   `#[test]` / 98 root, re-measured by collection, and the complete
   1,128/507 suites and the regtest rehearsals have **not** been
   re-run complete on the new head. Rust full release at integration:
   141 lib + 1 bin passed, 0 failed (full `cargo test --offline --release` on the merged tree; the first full run caught one stale cohort assertion -- bucket 3071 expected absent, now the clamped tail -- corrected to assert the exact tail split and refusal past the pinned table, then the full suite re-run green).
2. **Whitepaper/architecture rewrite** (v0.3.0 body, zero cohort
   buckets, no tails) — dated note added, rewrite open.
3. **The graded manual-only client report** (above), and the manual
   itself: it barely covers the cohort and does not cover the tails;
   `prototype/README.md` is still dated 2026-12-10 in substance
   (faucet blocker, old counts and layout). Neither was fixed here.
4. Named open, not fixed here: a dedicated record with output for the
   A15 regtest 26/26; real company/venue names remaining in older
   public documents and feed code, against the author's convention
   (names not reproduced here; the sweep is its own item); docs-sync
   still checks no version string; `tx.rs` at 13,807 lines before the
   tails; eight root documents English-only, including `DECISIONS.md`
   and `ARCHITECTURE.md`; no `rust-toolchain` pin; verification cost
   (tens of minutes, debug cohort setups about 293 CPU-seconds each,
   no parallelism or CI); acronym density on the README's first screen.

## 3. Tests run and not run, exactly

On `c65e835`, by the fronts: prototype 1,115 OK in full (zero skips,
WP5 gate on), Rust 137+1 OK, root 93 OK, docs-sync 114/114, currency
audit 167, oracle cohort modules 33 OK, **oracle complete 501/501 OK**
(pre-tail head, section 2), adversarial targeted 84+16+18 OK.
Tail fronts: per-vault regtest tails 19/19, cohort cliff regression
and transaction-layer tail tests in emulation. At integration on the
merged tree: counts re-measured by collection (1,128 / 507 / 142 Rust
/ 98 root), root 98 OK, targeted tail/lifecycle/engine 76 OK, cohort
Python 26 OK, docs-sync and the gate-surface tests re-run after the
documentation pass; Rust full release: 141 lib + 1 bin passed, 0 failed (full `cargo test --offline --release` on the merged tree; the first full run caught one stale cohort assertion -- bucket 3071 expected absent, now the clamped tail -- corrected to assert the exact tail split and refusal past the pinned table, then the full suite re-run green).

**Not run, named:** the complete 1,128 prototype and 507 oracle suites
on the new head, the regtest rehearsals re-run on the new head (the
19/19 tail rehearsal is the tail front's, on its tree), any cohort
tail regtest spend, Signet anything. The WP6 Signet roll maturing
2026-12-22 is a dated observation, not a result.

## 4. Version

**0.10.0, a minor** by the recorded rule: no slice closed, but the
design changed by decision — tail outcomes per vault (DECISIONS 37)
and full-table cohort enumeration (DECISIONS 38) are a different
settlement design from 0.9.0, so a patch number would understate it.
The Rust crate moves 0.4.0 → 0.10.0 because the changelog's own 0.4.0
entry declared the crate version follows the design version and then
missed five bumps. The whitepaper/architecture body stays labelled
v0.3.0 text under its dated superseding note until the rewrite —
renumbering an unrewritten body would be the lie the clients flagged.

Design, motor and simulations on the closed ruler in `V1_RULER.md`,
**NOT a product** — adoption zero, no live liquidity, real
stability/peg unproven, mainnet only on the owner's new express
decision.

## 5. Dated addendum — hard14/15 integration (2026-12-17)

**Neither gate closes. 35/37 v1.0 slices = 94.6%, beside 40.8% of
the full vision; design version stays 0.10.0 (the version decision
belongs to the final integration). Design, motor and simulations,
NOT a product.** Ten parallel fronts on `8036f00` were merged; this
addendum supersedes the remainder lists above where they differ, and
those lists stand as their day's record. DECISIONS numbering at
integration: 39 grid v2/deductible, 40 C8 code remainders, 41
unilateral early settlement.

### Closed in this cycle, with evidence

- **C8 remainder 1 — tail regtest, both halves.** Cohort tails
  **47/47** (`docs/cohort-tails-regtest-2026-12-17.md`): lower tail,
  upper tail, both floor boundaries (2x and the 1.5x dust bucket),
  each from the complete 5,501-bucket table pre-signed in release,
  actual 5-of-7/6-of-7 DKG shares, consensus refusing the
  neighbour-bucket secret. Threshold tails **49/49**
  (`docs/threshold-tail-regtest-2026-12-17.md`): 301/302 in both
  tiers plus boundary controls, actual DKG shares. Honest edges kept:
  one process held the operators, mocktime, chosen buckets, USD,
  only the spent buckets are chain evidence.
- **C8 remainder 6 and two of 5 (DECISIONS 40).** 86,400 s refund
  builder floor on all three paths; nobody pays the redeem fee on
  301, one rule in one source; WP5 tail completion pre-checked
  secret-free before the oracle nonce burns (offline, fake UTXOs; no
  tail broadcast by that driver).
- **C8 remainder 7, catalogue half.** The audit catalogue was
  re-checked row by row at `8036f00`; closed slices no longer list as
  open, the C8 critical stands as a dated addendum. The
  Joint-Feldman bias limit and vetted Noise_XX stay real limits.
- **C7 rewrite and manual.** Whitepaper and architecture rewritten
  EN+PT-BR (tails, cohort, per-path trust, evidence boundaries);
  manual and `prototype/README.md` EN+PT-BR current; short glossary
  on both READMEs. A note is no longer doing a rewrite's job.
- **C7 sweeps, as far as code can** (`docs/c7-sweeps-and-closings-2026-12-17.md`):
  379 company/venue occurrences genericized in 17 files, endpoints
  configurable; docs-sync checks the version string (123 checks);
  `rust-toolchain.toml` pins 1.100.1; the A15 regtest 26/26 was
  re-run with its complete output recorded
  (`docs/a15-regtest-record-2026-12-17.md`); `scripts/verify.py`
  removes the debug and serial multipliers; SECURITY, CONTRIBUTING
  and RISKS gained Portuguese pairs.
- **CI workflows exist** (`.github/workflows/ci.yml`, `regtest.yml`
  — twelve rehearsals, the three hard15 ones added at integration —,
  `properties.yml`; `docs/ci-and-verification.md`). Workflows in the
  tree are **not** green hosted CI: no hosted run exists yet.

### Decided or mechanism-proved, not closed

- **Grid v2 (DECISIONS 39):** deductible is gap-only first loss;
  constant-ratio grid, same 301 CETs, worst 23.2/30.0 bp in
  emulation, adopted. **Not wired** — interim tolerance 50.4/83.0 bp,
  bilateral.
- **Unilateral early settlement (DECISIONS 41):** first-passage event
  per vault, six-hourly cohort checkpoints; threshold path
  consensus-proved in regtest **11/11**. It removes the counterparty
  from the exit, never the oracle.

### Exact remainder

C8: **(2)** early-settlement sessions/encoding, driver/keeper/
autoroll wiring and a cohort checkpoint regtest spend; **(3)** the
insurance fund, protocol fees and the cap still have no L1 carrier
between bilateral strangers; **(4)** grid v2 wiring (versioned terms,
Python/oracle/Rust/threshold/WP5, vectors, regtest near the 1.5x
floor); **(5)** the router backstop still refuses out-of-band quotes
(302 needs a versioned quote decision); **(8)** the closing council
on this ruler has not been held.

C7: the complete run on the final head plus green hosted CI; the
hidden rigorous clients again on that head, including the graded
manual-only report (still no grade invented); the signed-format name
residue, exactly as declared in the sweeps record (about 470
signed-wire venue labels whose rename is a signed-format v2, 47
Brazilian venue labels, 90 explorer domains as working defaults, 11
code comments, 27 dated bank fee-schedule citations); the large
translations remaining (`DECISIONS.md`, `ROADMAP.md`, the dated audit
and review, and the new English-only records of this cycle —
threshold-tail regtest, early-settlement council, sweeps, CI, A15
record); `tx.rs` at 14,056 lines, 54% its own tests, split assessed
and deliberately not done mid-cycle. Also recorded, undecided on
purpose: the funding parameters disagree in three places and the
docs-sync 1–8%/3% needle still pins the old parameter until the
council text and the needle move together (sweeps record, section 7).

### Counts and runs at this integration, exactly

Counts by collection on the merged tree: **1,132 prototype / 525
oracle / 107 root / 6 regtest-offline / 146 Rust `#[test]`**; docs-sync
123 checks. Run here: docs-sync 123/123, root 107 OK, regtest-offline
6 OK, currency audit 167, `simulate.py` exit 0, targeted oracle
early-settlement + threshold-tail 18 OK, targeted prototype tails +
keeper chain 28 OK, WP5 module with the binary gate on 40 OK (release binary at the gated path), workflow YAML parsed (twelve rehearsals),
and full Rust in release on the merged tree: 145 lib + 1 bin passed, 0 failed (761.92 s for the lib suite under heavy shared load). **Not run here, named:** the complete 1,132 prototype and
525 oracle suites, the regtest rehearsals re-run on the merged head
(47/47, 49/49, 11/11 and the A15 26/26 are their fronts' runs on
their trees), any hosted CI, Signet anything.
Those belong to the final integration; claiming them here would be
the false evidence these gates exist to catch. The WP6 Signet roll
maturing 2026-12-22 stays a dated observation.

## Dated addendum, 2026-12-17 — hard16 cycle-2 integration (C7/C8 still open)

Five fronts on base `29e147c` merged: documents round 2, router quote
v2 and funding, early-settlement wiring, the fund L1 carrier, grid v2.
Two conflicts, both real seams: `prototype/router.py` (quote v2 and the
pinned grid version in the same call — resolved by threading
`grid_version` through the grid, cap, floor and tail payout, the legacy
refusal byte for byte because the boundary cents are shared, and locked
by a new seam test: a v2 vault quotes its geometric row in band and 302
at the shared cap) and `lib.rs` (both new modules kept). **35/37 =
94.6% beside 40.8% full vision, design 0.10.0, C7 and C8 still open.**
Wiring does not move the ruler; the closing council judges.

### Built and evidenced this cycle

- **C8 (4) grid v2 wired** (DECISIONS 39 status): versioned terms/id,
  pinned ppm tables, exact-midpoint selector, announcements, sessions,
  ledger/engine/keeper/router/insurance, Rust and WP5; v1 bit for bit
  and still every default. Worst **23.2/30.0 bp** every US$ 1 against
  v1 50.4/83.0, bilateral, mean absolute unchanged.
- **C8 (5) router quote v2** (DECISIONS 42): 302 flat at the cap (0 sats
  to grind), 301 refused by name before booking, version-1 journals
  byte for byte. Funding reconciled: one capped kinked curve, the
  [100, 800] bp legacy bound named, docs-sync needle built from params.
- **C8 (2) early settlement wired** (DECISIONS 44): cohort checkpoint
  spent **15/15** in regtest (in-band completes nothing, tail prefix),
  `SFDE` sessions/encoding, keeper naming the cooperative successor,
  padding, runbook.
- **C8 (3) the fund's carrier, and the impossibility proof** (DECISIONS
  43): closed insured cohort epoch fund, members n-of-n, fees on chain
  in insured terms v2, enumerated draws with the haircut in the signed
  outputs, cap at enrollment; regtest **24/24**, the whole 3,071-bucket
  table pre-signed and recomputed secret-free. A global cap, a
  compulsory fee and any carrier between uninsured strangers are
  **proved impossible** in Bitcoin today — an issuer or a covenant, not
  a slice.
- **C7 documents:** `ROADMAP.pt-BR.md` complete, `DECISIONS.pt-BR.md` an
  index locked by test (sections 42-45 indexed in the same commit),
  translation policy and signed-format **v3** residue registered as
  **proposed to the council, not decided** (DECISIONS 45). CI matrix:
  `rehearse_cohort_early.py` on push; `rehearse_fund_l1.py`
  **dispatch-only, 350 minutes**, declared (3,071 buckets in pure
  Python; a first dispatch measures it hosted).

### Exact remainder

C8: **(2)** per-operator transport for early settlement (specified, not
built; shares in one process, sessions library-proved, not driven over a
wire in regtest), board polling/mempool/CPFP firing, the autoroll
successor named, not executed; **(3)** the Rust builder and drivers do
not emit the fund's v2 fee output or carry its setup session, no fund
setup transport, the normal-tier draw table not chain-spent, the
Portuguese pair of the fund record — and the council's choice on the
proved boundary; **(4)** grid v2 early settlement (refuses by name; the
trigger edge is a council choice) and no v2 regtest settlement; **(5)**
a routed 301 (gap settlement plus draw into a fresh mint) is not built;
**(8)** the closing council has not been held. The integrator did not
wire the Rust fee output or v2 early settlement in the stitch: the first
needs versioned terms/id, drivers and a setup session across the
consensus-facing layer, the second is explicitly a council choice —
neither is small and safe here; both are cycle-3 candidates if the
council demands them.

C7: the complete run on the final head; green hosted CI (no hosted run
exists); the hidden rigorous clients again, including the graded
manual-only report (still no grade invented); dated translations and the
translation policy itself (proposed, section 45); the signed-format v3
name residue, exactly as priced; `tx.rs` still unsplit, deliberately.

### Counts and runs at this integration, exactly

Counts by collection on the merged tree: **1,201 prototype / 525 oracle /
111 root / 6 regtest-offline / 153 Rust `#[test]`**; docs-sync 133 checks.
Run here: docs-sync 133/133, root 111 OK (one gate-surface test first
failed on the old "no L1 carrier" needle and was moved to the new truth,
both halves locked), regtest-offline 6 OK, currency audit 167,
`simulate.py` exit 0, targeted prototype router-quote-v2 + funding SSOT +
funding curve + grid v2 + early keeper + fund L1 81 OK, the new
grid-v2/quote-v2 seam test 1 OK, router + tail CETs 29 OK, Rust release
targeted (early_wire, early_settle, cet, grid_v2, oracle_set) 33 passed,
119 filtered out, workflow YAML parsed (fourteen rehearsals). **Not run
here, named:** the complete 1,201 prototype and 525 oracle suites, the
full Rust suite, any regtest rehearsal re-run on the merged head (15/15
and 24/24 are their fronts' runs on their trees), any hosted CI, Signet
anything. Those are their own fronts, after this stitch; claiming them
here would be the false evidence these gates exist to catch. The WP6
Signet roll maturing 2026-12-22 stays a dated observation.

Design, motor and simulations, NOT a product — adoption zero, no live
liquidity, real stability/peg unproven, mainnet only on the owner's new
express decision.

## Dated addendum, 2026-12-17 — hard17 cycle-3 integration (C7/C8 still open)

Four fronts on base `5cb3f21` merged: exit-only 301 route, early
per-operator transport, grid v2 early edge, Rust fund fee output. No textual
conflicts (`lib.rs`, `tx.rs` and `wp5.py` auto-merged), so the seams were
judged instead of trusted: a new seam test locks the transport to the signed
grid (step 73 admits on a v2 announcement, 74 and the v1 twin refuse -- no
transport-side step table) and insured v2 against grid v2 (insurance without
a cohort pin refuses before any chain read, whatever the grid). **35/37 =
94.6% beside 40.8% full vision, design 0.10.0, C7 and C8 still open.** No
gate closes here; the closing council judges.

### Built and evidenced this cycle

- **C8 (2) early transport per operator** (DECISIONS 46): separate processes
  over loopback, own observation only, burn fsynced before any share is on a
  wire and refused again after SIGKILL, shares encrypted pairwise, aggregation
  atomic with the board's write-once slot, board keeper with party-only CPFP
  (10 + 6 tests). Local emulation, one machine.
- **C8 (4) grid v2 early edge** (47): the price zone, 170/200 outcomes, one
  representative 6.02 bp of P0 inside the line declared, hole and +37.7 bp
  clamp counted and rejected; signed grid field, roll builders judging the
  step set, both v2 settlements regtest-spent **12/12**.
- **C8 (3) Rust fund fee output v2** (48): ledger-exact premium, insured id,
  one shared builder, v1 PSBT byte-identical to the base vector, drivers
  re-pricing satoshi for satoshi, regtest **18/18** with a normal-tier draw
  chain-spent. **84 sats of dust at WP5 scale** -- shipped WP5 vaults refuse
  insurance by name, stated everywhere the wiring is claimed.
- **C8 (5) routed 301 counted** (49): gap+draw+fresh mint refused four times
  with numbers (unfundable same-face, escrow is not proceeds, draw/breaker
  pauses, first-come thin fund); exit-only route built, mint only at zero
  shortfall, 0 sats over manual, versioned fail-closed replay, 11 tests. The
  **28,614-sat boundary cliff is measured, not removed**; 301 is not flat.
  Dated correction 2026-12-18 (M5): the zero-shortfall mint leg above
  was removed -- the band re-levered 99.9% of face one cent above a
  1-satoshi pause trigger; the cliff is ledger-only, flat on L1 gross,
  priced in `docs/m5-cliff-and-relever-council-2026-12-18.md`.
- **C7:** DECISIONS 46-49, Portuguese index in the same commit; CI matrix
  sixteen scripts -- fifteen rehearsals plus one probe (`rehearse_grid_v2.py` and `rehearse_insured_funding.py`
  on push, 180 minutes as a ceiling with room, hosted times unmeasured; the
  fund rehearsal still dispatch-only); the early runbook's "specified, not
  built" replaced by what exists and what it still owes.

### Exact remainder for the closing council

Inside "us and code", not built: the DKG digit-nonce batches (84 a day,
transcripts per digit, a day signed only when the whole day verifies) and a
fallback proposer over the operator processes -- provisioning is not the DKG
ceremony, one designated proposer can waste a nonce by equivocating; the
chunked fund-setup protocol, priced (over 390 KB a member, over 25 MB and
over 384,000 adaptor verifications a member at the 64-member cap, fast
signing first, no subset demo); the roll transaction's v2 fee output (and its
withdrawal twin); the autoroll successor named, not executed; the whole
normal-tier draw table enumerated, not re-signed; the binary 2x only;
`tx.rs` still unsplit, deliberately.

Decisions, not slices: the 28,614-sat 301 cliff (removing it revisits the fee
waiver or the unpaid payable) and the first-come, single-use, final ledger
draw outside a cohort (plus the manual `draw()` recording no pause of its
own, and escrow not payable per holder); the translation policy and
signed-format v3, proposed in section 45 and still not decided; dated
translations. Proved impossible, not remainders: a global cap, a compulsory
fee and any carrier between uninsured strangers (section 43). Declared
limits: vetted Noise_XX, the Joint-Feldman selective-abort DKG bias,
prototype-grade pure-Python envelopes. Post-v1.0 by nature: independent
operators, a live network and public board, peer discovery, spam defences,
real price sources, liquidity, a real peg. Evidence still ahead: the complete
run on the final head, green hosted CI (no hosted run exists), the hidden
rigorous clients again including the graded manual-only report, and the
closing council itself (C8-8). The WP6 Signet roll maturing 2026-12-22 stays
a dated observation.

### Counts and runs at this integration, exactly

Counts by collection on the merged tree: **1,237 prototype / 535 oracle /
111 root / 6 regtest-offline / 163 Rust `#[test]`**; docs-sync 133 checks.
Run here: docs-sync 133/133, root 111 OK (the gate-surface needle moved from
"a routed 301 is not built" to the exit-only route and the 28,614-sat cliff,
both locked), regtest-offline 6 OK, currency audit 167, `simulate.py` exit 0,
targeted new fronts with the binary gate on (route 301, board keeper, grid v2
early, fund fee wiring, the two seam tests) 36 OK, early transport 10 OK,
conflict neighbours (router quote v2, early keeper, early settlement) 27 OK,
Rust release targeted (fund_fee, early_settle) 14 passed, 148 filtered out,
workflow YAML parsed (fifteen rehearsals plus one probe). **Not run here, named:** the
complete 1,237 prototype and 535 oracle suites, the full Rust suite, any
regtest rehearsal re-run on the merged head (12/12 and 18/18 are their fronts'
runs on their trees), any hosted CI, Signet anything. Those are their own
fronts, after this stitch.

## Final-corrections addendum, 2026-12-18 (DECISIONS 50-52; C7/C8 still open)

The final adversarial at `d79223f` (`docs/final-adversarial-2026-12-18.md`)
and the hidden rigorous clients at the same head
(`docs/hidden-clients-2026-12-18.md`: manual-only **7.0/10**, rigorous
technician **7.8/10**, hurried user **7.0/10**, graded before the fixes)
were answered in three parallel fronts and merged here. **No gate closes
and no version bumps in this addendum** -- the closing council judges
after the complete evidence, and the design version bump the technician
named as a major truthfulness defect (0.10.0 heading a tree with
DECISIONS 39-52) is that council's dated act, not a stitch's.
35/37 = 94.6% beside 40.8% full vision, unchanged.

- **H1/M4 board and clock (50):** pinned announcements verified before
  any slot, author/payload-bound slots, per-entry quarantine, a refusal
  never counted as success; ceiling at maturity plus one TWAP hour
  (next checkpoint for checkpoints), no new burn past it; poison
  proposals as persisted candidates with verified selection; inbox,
  observations, shares and equivocation persisted across restart;
  private reveal corrected to **one signer** in the module, the
  transport record, the runbook, DECISIONS 46 and the early council.
- **H2-H5, M1/M2/M3/M6 fund (51):** ghosts bound by derived premiums,
  consolidation, cap, currency and maturity in `verify_epoch_package`;
  7-day dissolution grace past the normal draw; pre-signed remainder
  dissolutions; **base cover maturity-only, printed in the terms and in
  README, whitepaper, architecture and manual, both languages**, beside
  the opt-in parametric early checkpoint tranche; dust reallocated so
  the deepest crash draws; curve band to 1,200 bp in Python and Rust;
  n-of-n derived from member keys; risk-priced surcharge with numbers.
  A short regtest run confirmed the changed shapes in consensus; the
  full 3,071-bucket rehearsal was not re-run to completion.
- **M5 cliff (52) and the C7 surface:** every routed mint leg refuses by
  name, zero shortfall included, historical replay kept; the cliff
  priced ledger-only (12.9 bp at a week, about 160 bp at a year, flat on
  L1 gross). `simulate.py` citations current and IOF never a saving,
  `--short`, the manual replay inline and executed, a missing ledger
  refused by name, glossary extended, fifteen rehearsals plus one probe
  said exactly. Left of the clients' majors: the version bump, above.

### Exact remainder, restated whole

Inside "us and code", not built: the DKG digit-nonce batches (84 a day,
transcripts per digit, a day signed only when the whole day verifies)
and a fallback proposer over the operator processes -- provisioning is
not the DKG ceremony, two viable signer sets at burn time can still
waste a nonce; the chunked fund-setup protocol, priced (over 390 KB a
member, over 25 MB and over 384,000 adaptor verifications a member at
the 64-member cap, fast signing first, no subset demo); the roll
transaction's v2 fee output and its withdrawal twin, so rollover and
insurance are still mutually exclusive in the driver; the rows bound
into the early announcement, without which `validate_outcome` accepts
any user/hp sats for a valid step and a misconfigured cohort can burn a
nonce on a reveal no CET spends (a shape change, the closing council's);
the parametric tranche wired into a driver and a setup session, its
funding consolidation still the caller's; the member keys wired through
the WP5 CLI, whose block still carries only the fund script hex, so the
Python terms are the gate; the linking code between the upfront L1
stability slice and the ledger funding accrual, without which both
motors on one vault double-count; the autoroll successor named, not
executed; the binary 2x only; `tx.rs` at 14,258 lines, still unsplit,
deliberately.

Decisions, not slices: the translation policy and signed-format v3,
proposed in DECISIONS 45 and still not decided, with the dated
translations and DECISIONS in Portuguese as index only; the ledger cliff
priced in 52, not removed; the first-come, single-use, final ledger
draw outside a cohort -- still the ledger's largest unfairness -- plus
the manual `draw()` recording no pause of its own and escrow not payable
per holder; bonded provider capacity uncomposed, the real defence
against re-levering through the normal path; the M6 surcharge level
(5%/yr of a stress proxy) a declared parameter, not calibrated
actuarial science. Proved impossible, not remainders: a global cap, a
compulsory fee, any carrier between uninsured strangers (43), and
indemnity cover at the member cap (51). Declared limits: vetted
Noise_XX, the Joint-Feldman selective-abort DKG bias, prototype-grade
pure-Python envelopes, `observed_at` as the signer's own claim.
Post-v1.0 by nature: independent operators, a live network and public
board, peer discovery, spam defences, real price sources, liquidity, a
real peg. Evidence still ahead: the complete suites on this head, the
full fund rehearsal re-run, green hosted CI (no hosted run exists), the
closing council itself (C8-8) with the version bump. The WP6 Signet roll
maturing 2026-12-22 stays a dated observation, not a gate.

### Counts and runs at this integration, exactly

Counts by collection on the merged tree: **1,265 prototype / 538 oracle /
113 root / 6 regtest-offline / 165 Rust `#[test]`**; docs-sync 133 checks.
**Zero `expectedFailure` tests remain** -- all seven reproduced-defect
markers retired, confirmed by grep and by the run. Run here, targeted:
docs-sync 133/133; the final adversarial whole, 11 OK; fund final fixes,
route 301 and board keeper 33 OK; fund L1 36 OK; early transport 13 OK;
hard17 seams and CLI properties 14 OK; Rust release `fund_fee` 10 passed,
154 filtered out; root 113 OK on the final tree (one index-drift
failure mid-stitch, the Portuguese index updated in this same commit). **Not run here, named:** the complete 1,265 prototype and 538
oracle suites and the full Rust suite (a parallel front owns the heavy
runs; this stitch did not duplicate them), any regtest rehearsal on the
merged head, any hosted CI, Signet anything.

Design, motor and simulations, NOT a product — adoption zero, no live
liquidity, real stability/peg unproven, mainnet only on the owner's new
express decision.

## Closing council, 2026-12-18 (DECISIONS 53): C8 closed, C7 conditional

The council sat on the merged evidence: complete runs at `d79223f` and
at the final head `8f54a14` (Rust release 165, prototype 1,265 with
the WP5 gate on, oracle 538, root 113, docs-sync 133, zero skips, zero
`expectedFailure`), the regtest matrix 15 of 16 green at `d79223f` and
the five code-affected or uncompleted rehearsals green at `8f54a14`
(fund whole table 24/24, insured 18/18, early 11/11, cohort early
15/15, cohort CET 26/26 labelled release; the other eleven touch no
changed module by import analysis and are not re-claimed on that head).

Criteria were fixed before judging, from the ruler as written
(DECISIONS 53, in full there): slice texts govern and remainders are
an evidence list, not new slices; emulation counts and says so; the
ruler's own post-v1.0 limits -- including the fund's L1 carrier -- are
never gates, and building beyond a limit does not convert its
unfinished depth into one; a defect that falsifies a counted claim
blocks, named depth does not; calendar and the outside world are
neither waited for nor faked (the A8/WP6 precedent); proved impossible
is not a remainder; grades as delivered.

**Verdict: 37/37 = 100% of the design/motor/simulations, conditional
on green hosted CI, beside 40.8% of the full vision, design 0.11.0.
NOT a product -- adoption zero, no live liquidity, real stability/peg
unproven, mainnet only on the owner's new express decision.** C7
remainders 1-4 and C8 remainders 1-8 are judged one by one in
DECISIONS 53. **The condition, exactly:** the first hosted push run of
`ci.yml` and `regtest.yml` on the published head must be green; red,
timed out or unrunnable reopens C7 automatically at 36/37 (97.3%) in
the next commit, closing again only on a green hosted run. The
dispatch-only fund rehearsal and property grids do not gate (fund run
whole locally, 24/24). Whoever publishes must check that run and
record it; until then no sentence may quote the 100% without its
condition. The WP6 Signet roll on 2026-12-22 stays a dated
observation whose failure reopens A8.

Named limits that remain, with triggers, none dropped: DKG
digit-nonce batches and fallback proposer, rows not bound into the
early announcement (both liveness of an early event, maturity intact;
trigger: real operators / next behavioural format change); chunked
fund-setup protocol, roll v2 fee output (rollover and insurance
mutually exclusive in the driver), parametric tranche driver, member
keys through the WP5 CLI, ledger/L1 linking (**both motors must not
run on one vault**); autoroll successor named, not executed; binary
2x only; ledger cliff and first-come single-use draw outside an
insured epoch, manual `draw()` pause, escrow not payable per holder,
bonded capacity uncomposed, M6 surcharge uncalibrated; `tx.rs` at
14,258 lines unsplit; signed-format name residue exactly as priced
(about 470 signed-wire labels, 47 Brazilian venue labels, 90 explorer
domains, 11 comments, 27 dated citations -- v3 plan written, owner
may order it, next behavioural format change must carry it);
DECISIONS in Portuguese as test-locked index, dated evidence English,
per the translation policy adopted in section 53. Post-v1.0 by nature,
unchanged: independent operators, live network and public board, peer
discovery, spam defences, vetted Noise_XX, DKG selective-abort bias,
real price sources, liquidity, a real peg, independent audit.

Full vision re-scored on the same table and unmoved: no partial
deliverable met its roadmap criterion, 10.00 + 11.25 + 8.33 + 5.00 +
5.00 + 1.25 = 40.83, printed 40.8%. Version 0.11.0, not 1.0.0: the
hosted run is still ahead of C7's gate, and 1.0.0 reads as a stable
product this is not at any percentage.

## The first hosted push, 2026-12-18: unrunnable, C7 reopened at 36/37

What happened, exactly. The closing head `d2e5d85` was published to
`main` and all three workflows came back in zero seconds as a
workflow-file issue, with no jobs and no check runs at all: `ci.yml`
run 50235374423, `regtest.yml` run 50235373192, `properties.yml` run
50235371641. No test ran, so this is evidence about the workflow
files and about nothing else -- neither a failure of the code nor a
pass, and the complete local runs section 53 judged are untouched by
it.

The defects, confirmed with `actionlint` 1.7.12 against the published
files (five findings, two root causes), both context-availability
errors of the hosted workflow language:

1. **`runner` in a job-level `env`** (`ci.yml` twice, `regtest.yml`,
   `properties.yml`): `TMPDIR: ${{ runner.temp }}/sfd-tmp`. The
   runner context does not exist while a job is being planned, so the
   whole file is rejected before anything runs.
2. **`matrix` in a job-level `if`** (`regtest.yml`): the dispatch-only
   fund rehearsal was filtered inside the matrix, but a job condition
   is evaluated before the matrix is applied, so `matrix` does not
   exist there either.

The correction changes no coverage and no timeout: the roomy `TMPDIR`
is now set from a first step (`$RUNNER_TEMP` into `$GITHUB_ENV`), and
the fund rehearsal is its own dispatch-only job (`fund_l1`, 350
minutes, showing as skipped on push) beside the fifteen-rehearsal
push matrix at 180 minutes each, steps duplicated on purpose because
the workflow language has no YAML anchors and a step-level skip inside
the matrix would report a green job that ran nothing. `properties.yml`
keeps its eighteen full grids, dispatch-only, 350 minutes.
`actionlint` is clean on the corrected files; that is a schema check,
not a green run, and it is not claimed as one.

**The ruling, from section 53's own words, not from convenience:**
"if `ci.yml` or `regtest.yml` on push comes back red, timed out or
unrunnable on the published head, C7 reopens automatically, the count
returns to 36/37 (97.3%) in the next commit, and it closes again only
on a green hosted run." Unrunnable is what happened, named in advance,
so this commit -- the next commit -- prints **36/37 = 97.3%, C7
reopened, beside 40.8% of the full vision, design 0.11.0, NOT a
product**, everywhere the living documents carry the count. Keeping
"100% conditional" by arguing the attempt did not count would be
exactly the relabelling these gates exist to refuse. C8 stays closed;
no slice other than C7 moves; the WP6 Signet roll on 2026-12-22 stays
a dated observation whose failure reopens A8. Whoever reads the
corrected push run records it here, job by job, with counts and skip
counts from the logs; green closes C7 again in that commit, and
anything else leaves 36/37 standing with the reason named.

## The corrected hosted push, 2026-12-18: green, C7 closed again at 37/37

Head `17d4fe4` (the reopening commit above), push to `main`. Both
gating workflows green; counts and skip counts below are from the run
logs, not from job colours. `properties.yml` is dispatch-only and was
not dispatched: it does not gate (section 53), its file passes the
same schema check, and no hosted property-grid run is claimed.

**`ci.yml`, run 50235736960, success, 4/4 jobs, zero skips:**

| Job | Log verdict | Wall |
|---|---|---|
| Surface | `simulate.py` OK; currency audit 167 checks, 0 failed; root 113 tests OK; regtest-offline 6 OK; docs-sync 133, 0 failed | 9 s |
| Rust | `cargo test --release --locked`: 164 + 1 passed, 0 failed, 0 ignored | 2 m 20 s |
| Prototype | WP5 gate on: 1,265 tests in 198.2 s, OK, no skip line | 4 m 02 s |
| Oracle | 538 tests in 234.4 s, OK, no skip line | 4 m 00 s |

**`regtest.yml`, run 50235737057, success, 15/15 push rehearsals,
fund job skipped visibly as dispatch-only** (whole table run locally,
24/24, section 53; a skip is never a pass and is not counted as one):
WP5 49 checks, tail CETs 19/19, threshold CET 21, cohort CET 26 in
474 s (the slow job, 8 m 45 s wall, debug grids and all), driver roll
33, keeper 34, SATBRL 23, fee market all verdicts hold, TRUC/P2A probe
all verdicts match, cohort tails 47/47 in 142 s, threshold tails
49/49, early settlement 11/11, cohort early 15/15, grid v2 12/12,
insured funding 18/18. Every other job finished inside about ninety
seconds, setup included -- the timeouts (180/300/350 minutes) turned
out to be ceilings with an order of magnitude of room on a clean
hosted runner, which is a measured fact now, dated, and no reason to
cut coverage or to claim the local shared-machine times were wrong.

**Ruling:** section 53 said C7 "closes again only on a green hosted
run". This is that run, for the exact head it checked out, so **C7 is
closed again: 37/37 = 100% of the design/motor/simulations on the
closed ruler, beside 40.8% of the full Phases 0-5 vision, design
0.11.0, NOT a product** -- adoption zero, no live liquidity, real
stability/peg unproven, mainnet only on the owner's new express
decision. The condition was met, not waived, and the reopening above
stays in the record: a gate that quietly forgets it reopened is worth
nothing. Green CI proves the laboratory code does what its tests say
on a clean machine; it proves nothing about operators, liquidity, a
peg or mainnet, and it moved the full vision by exactly nothing. The
WP6 Signet roll on 2026-12-22 stays a dated observation whose failure
reopens A8; a future red push run is a defect to fix and record, and
if it falsifies a counted claim the slice it falsifies reopens.
Version stays 0.11.0 in this commit: taking the design to 1.0.0 was
left by section 53 as a later decision, neither owed nor taken here.

## Addendum, 2026-12-18: the hosted dispatches, 0.11.1, 37/37 stands

Full record in `docs/ci-and-verification.md` section 3; this is the
gate note. Head `c642cb9`, by the owner's order: `regtest.yml` run
50314490280 green, 15/15 matrix plus the fund **24/24 hosted** (whole
3,071-bucket by 3-member table, 23.6 s sign + 40.7 s verify, 96 s of
job wall; cohort CET the slow job at 15 m 28 s) -- the fund is
measured now, never again "skipped, not counted" as a measurement,
and its job runs on push. `properties.yml` run 50314480850: 14/18
full grids green, every grid in seconds (slowest autoroll 23.8 s,
cap_ladder 1,613,004 checks in 14.3 s), 4 red. Three were stale
scripts predating decisions nobody had re-run them against
(lifecycle pre-40, CLI pre-53, policy pre-P3 floor), fixed at 29,650
/ 1,330 / 14,376 checks, 0 failures. One was a real, minor code
defect: WP5 `complete()` leaked a `KeyError 'user_pubkey'` on a
partial recording the tails made reachable; typed refusal by name
before anything burns, unit regression (prototype 1,266 by
collection), grid 5,288 / 237 / 0. Judgement: it falsified no counted
v1.0 claim -- no slice counted that refusal, the grids were expressly
outside section 53's condition and unclaimed, the counted tail
behaviour was right -- so no slice reopens and **37/37 = 100% of the
laboratory, beside 40.8% of the full vision, NOT a product** stands,
with the defect named rather than hidden. The mechanism is fixed
too: `properties.yml` runs on push to main as well as on demand,
because a dispatch-only grid does not follow a decision if nobody
dispatches it; the four corrected grids are green locally and their
hosted re-run is the next push run, not claimed until it lands.
Version 0.11.1, and the version question section 53 left open was
**decided 2026-12-18: stay 0.11.x**, 1.0.0 reserved for independent
operators, WP6 observed, and real liquidity. The WP6 Signet roll on
2026-12-22 stays a dated observation whose failure reopens A8.
