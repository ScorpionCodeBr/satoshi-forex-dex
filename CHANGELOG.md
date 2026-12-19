# Changelog

[Português](CHANGELOG.pt-BR.md)

**Current design version: 0.11.3 (2026-12-18).**

> **Honest label, every version:** this is the design, motor and
> simulations on the closed ruler in `V1_RULER.md`, **NOT a product**
> — adoption zero, no live liquidity, real stability/peg unproven,
> no token, no mainnet deployment, no independent audit, no real
> funds. Mainnet only on the owner's new express decision. Test
> networks (regtest/Signet) and labelled emulation only.

## Versioning rule (from 0.2.0)

Successive versions, never a different design under the same
version: **major** for a breaking design change (v1.0.0 only when
every slice of `V1_RULER.md` is closed through its gates —
adversarial pass, hidden rigorous clients, from-zero acceptance,
closing council; a false 100% is prohibited), **minor** for a
closed slice or a decided design change, **patch** for fixes and
documentation that change no design. Each bump gets a dated entry
here, in English and Portuguese in the same commit, grounded in the
commits it covers. The manifesto keeps its own dated version (0.1,
2026-12-07) because its text has not changed; archived snapshots
(`spec/archived_snapshots.toml`) keep the version they were written
under, because history is not edited in place. Decided 2026-12-18,
after the ruler closed: the design **stays 0.11.x on purpose** --
1.0.0 is reserved until there are independent operators, the WP6
Signet roll has been observed, and real liquidity exists. It is not
an open later decision any more, and no percentage earns it early.

## 0.11.3 — 2026-12-18

Patch: the speed round's named queue, closed where the design was
clear and left honest where it is not. No design change, no slice
moved: **37/37 v1.0 slices = 100% of the
design/motor/simulations, beside 40.8% of the full Phases 0-5
vision. NOT a product** -- adoption zero, no live liquidity, real
stability/peg unproven, mainnet only on the author's new express
decision. The WP6 Signet roll remains a dated observation on
2026-12-22, unchanged. Dated amendment in
`docs/speed-round-2026-12-18.md`.

- **The ledger loads streaming and fail-fast.** Binary lines,
  decoded, parsed and chain-verified one at a time, so the first
  defect in file order is the one reported (error precedence
  changes on purpose; every refusal and message is unchanged when
  its defect is first). 50,000 lines with the chain broken at
  entry 0: 0.886-0.918 s CPU before, 0.000 s now; 50,000 valid
  lines equal (about 1.84-1.88 s CPU either way -- no regression,
  and none claimed as a gain). Per-line ceiling
  `MAX_LEDGER_LINE_BYTES = 131072`, about 127x the largest writer
  line measured (1,033 bytes, a roll), deliberately no total
  ceiling: a legitimate ledger grows without bound, one writer
  line does not. A 50 MB single line refuses in 0.001 s; `append`
  refuses to write a line load would refuse. Deterministic
  fail-fast regressions (+7 tests).
- **`verify_cap_ladder` declares its expected scale and prints
  progress.** 1,613,004 checks in 14.3 s on the hosted runner
  (2026-12-18, dated measurement, not a promise) declared up
  front; stage and sequence progress with elapsed time on stderr
  only, stdout and exit code unchanged. A/B reduced run identical:
  49,901 checks, 0 failures (+4 tests).
- **Previous head confirmed green:** `ebe9502` (0.11.2) passed all
  three hosted workflows -- CI run 50358861873, Properties run
  50358861869, Regtest run 50358861774 -- claimed for that head
  only.
- Honest limits kept: `Ledger.append` stays O(n) per append on
  purpose (the re-read is what catches a stale instance, an
  on-disk tamper and a mutated in-memory list in one comparison),
  entries stay in memory O(n), a CR-only file past the per-line
  ceiling is now one overlong physical line, and a hand-tampered
  over-ceiling entry refuses at load. Remaining queue:
  `verify_autoroll` progress (slowest hosted grid, 23.8 s) and the
  other silent `verify_*` scripts; size ceilings for the other
  local files, still not bolted on without a measured shape.

## 0.11.2 — 2026-12-18

Patch: the first speed round (response speed is quality, the
author's standing rule of this day). Main paths and hostile costs
measured on a loaded machine -- noisy ceilings, not a clean
benchmark; Rust/regtest not measured. No design change, no slice
moved: **37/37 v1.0 slices = 100% of the
design/motor/simulations, beside 40.8% of the full Phases 0-5
vision. NOT a product** -- adoption zero, no live liquidity, real
stability/peg unproven, mainnet only on the author's new express
decision. Full numbers, conditions and limits in
`docs/speed-round-2026-12-18.md`.

- **Deep JSON nesting no longer leaks `RecursionError` anywhere
  with a refusal contract.** `chainview.py` already refused it; a
  60,001-byte frame nested 10,000 deep fits inside `MAX_FRAME` and
  killed the socket thread silently, and quarantine parsers
  crashed instead of quarantining. Reproduced on six boundaries,
  fixed as a class (socket carrier, DKG/tier payloads, lifecycle,
  oracle, PTAX, DLC registry, early transport, operator state,
  WP5 files), regressions pinning the boundaries. Internals with
  no refusal contract deliberately stay unwrapped.
- **The mint audit is no longer quadratic:** `rolled_from in
  (None, *seen)` built a tuple of every seen id per mint (20,000
  ids: 108.6 s for the expression alone vs 0.017 s as a set
  lookup), unhashable values mismatching exactly as before.
- **`cli._short` truncates before sanitizing** (5 MB echo was
  ~1,252 ms), byte-identical output pinned against the old code.
- Measured clean: no ReDoS, no exponential path, network caps
  already in place; CLI ~0.6-1.4 s/command, `simulate.py` 0.8 s,
  CET grid (303) 5.88-12.06 ms. Honest limits kept as named queue,
  not bolted on: local files unbounded and the ledger parses
  before verifying (50,000 lines, 2.5 s, chain broken at entry 0),
  `Ledger.append` O(n), `verify_cap_ladder` with no declared
  expected time.

## 0.11.1 — 2026-12-18

Patch: one real code fix, three stale property grids caught up, and
the dispatch-only workflows measured and put on push. No design
change, no slice moved: **37/37 v1.0 slices = 100% of the
design/motor/simulations, beside 40.8% of the full Phases 0-5 vision.
NOT a product** -- adoption zero, no live liquidity, real
stability/peg unproven, mainnet only on the owner's new express
decision. Record with runs, counts and times in
`docs/ci-and-verification.md` section 3; gate addendum in
`GATES_C7_C8.md`.

- **The hosted dispatches (head `c642cb9`).** `regtest.yml` run
  50314490280 green, 15/15 matrix plus the fund **24/24 hosted** --
  the whole 3,071-bucket by 3-member table, 23.6 s sign + 40.7 s
  verify in pure Python, 96 s of job wall (cohort CET was the slow
  job, 15 m 28 s). `properties.yml` run 50314480850: 14/18 full grids
  green, every grid in seconds (slowest autoroll 23.8 s;
  cap_ladder 1,613,004 checks in 14.3 s), 4 red.
- **Three reds were stale scripts**, each predating a decision nobody
  had re-run it against: lifecycle pre-DECISIONS 40 (nobody pays the
  redeem fee on 301; now 29,650 checks / 414 refusals / 0, the rule
  across all 303 outcomes), CLI pre-DECISIONS 53 (a missing ledger is
  a named code-1 refusal, not an empty success; 1,330 / 0), policy
  pre-audit-P3 floor (25 bp half-width floor, hard minimum 18.75 bp,
  hold ends at the 15 bp trigger; 14,376 / 571 / 0).
- **One red was a real, minor code defect:** WP5 `complete()` leaked a
  `KeyError 'user_pubkey'` on a partial recording the tails made
  reachable. It now refuses typed, by name, before anything runs or
  burns; new unit regression (prototype 1,266 tests by collection),
  grid 5,288 / 237 / 0. It falsified no counted v1.0 claim -- no
  slice counted that refusal, the grids were outside DECISIONS 53's
  condition and unclaimed, the counted tail behaviour was right --
  so 37/37 stands, and the defect is named here instead of hidden.
- **The mechanism, fixed:** a dispatch-only grid does not follow a
  decision if nobody dispatches it. Everything measured in seconds
  or a few minutes, so `properties.yml` now runs on push to main as
  well as on demand and `fund_l1` is no longer dispatch-only; no
  coverage cut, timeouts stay ceilings. The four corrected grids are
  green locally; their hosted re-run is the next push run, and no
  hosted green is claimed for them until it lands.
- **Version decided, not left open:** stay 0.11.x; 1.0.0 reserved
  for independent operators, WP6 observed, and real liquidity (see
  the versioning rule above). Parameters are unchanged in this patch.

## Correction — 2026-12-18 (no design change; version stays 0.11.0)

The first hosted push run was unrunnable (workflow-file defect, zero
jobs), so by DECISIONS 53's own trigger C7 reopened automatically:
**36/37 = 97.3%, beside 40.8%, NOT a product**, until a green hosted
push run. Workflows corrected with no coverage or timeout change;
record in `GATES_C7_C8.md`, last section. The 0.11.0 entry below stands
as written on its day.

Green the same day: corrected push `17d4fe4` passed both gating
workflows (CI 4/4, regtest 15/15 push rehearsals), so C7 is closed
again -- **37/37 = 100%, beside 40.8%, NOT a product**; version stays
0.11.0, 1.0.0 then still the later decision section 53 left open --
decided the same day, see 0.11.1 above: stay 0.11.x.

## 0.11.0 — 2026-12-18

Minor bump: decided design changes DECISIONS 39-52, which 0.10.0 was
left heading in the open (the hidden technician's major), plus the
closing council, section 53. State: **37/37 v1.0 slices = 100% of the
design/motor/simulations, conditional on green hosted CI, beside
40.8% of the full Phases 0-5 vision. NOT a product** — adoption zero,
no live liquidity, real stability/peg unproven, mainnet only on the
owner's new express decision. Not 1.0.0: C7's hosted run is still
ahead of its gate, and 1.0.0 reads as a stable product.

- **39, grid v2.** The 50 bp deductible is gap-only first loss, never
  in-band grid noise; constant-ratio grid v2, same 301 CETs, worst
  deviation 23.2/30.0 bp against v1 50.4/83.0, wired versioned
  through Python, oracle, Rust, threshold and WP5; v1 bit for bit.
- **40, C8 code remainders.** 86,400 s refund grace floor on all three
  paths; nobody pays the redeem fee on 301, one rule one source; WP5
  tail completion pre-checked secret-free before the oracle nonce
  burns.
- **41 + 44 + 46 + 47, unilateral early settlement.** First-passage
  event per vault, six-hourly cohort checkpoints (threshold 11/11,
  cohort 15/15 in regtest), `SFDE` sessions, keeper, per-operator
  transport in separate processes with durable burn and board-first
  reveal, grid v2 price-zone edge with both v2 settlements spent
  12/12. It removes the counterparty from the exit, never the oracle.
- **42, router quote v2 and funding.** 302 flat at the cap, 301 refused
  by name before booking; funding reconciled to one capped kinked
  curve with the legacy bound named.
- **43 + 48, the fund's L1 carrier.** Closed insured cohort epoch fund:
  members n-of-n, fees on chain in insured terms v2, enumerated draws
  with the haircut in the signed outputs, cap at enrollment, whole
  3,071-bucket table pre-signed and recomputed secret-free, regtest
  24/24; Rust v2 fee output and drivers 18/18 (84 sats of dust at WP5
  scale, refused by name). A global cap, a compulsory fee and any
  carrier between uninsured strangers proved impossible in Bitcoin
  today.
- **45, proposed then decided in 53.** Translation policy adopted
  (living documents paired same-commit, decisions as test-locked
  Portuguese index, dated evidence English); signed-format name
  residue a named limit with the v3 plan written.
- **49 + 52, routed 301.** Gap plus draw plus fresh mint counted and
  refused; exit-only route built, then its zero-shortfall mint leg
  removed without exception after M5 showed 99.9% re-levering. The
  28,614-sat cliff is ledger-only, flat on L1 gross, priced.
- **50, board and clock (H1/M4).** Pinned announcements verified before
  any slot, author/payload-bound slots, per-entry quarantine, clock
  ceiling at maturity plus one TWAP hour, poison proposals as
  persisted candidates, state persisted across restart, private
  reveal corrected to one signer.
- **51, the fund answers H2-H5 and M1/M2/M3/M6.** Ghosts bound by
  derived premiums, consolidation, cap, currency and maturity;
  dissolution grace and pre-signed remainder dissolutions; **base
  cover maturity-only, printed everywhere**, beside the opt-in
  parametric early tranche; dust reallocated so the deepest crash
  draws; curve band to 1,200 bp; n-of-n derived from member keys;
  risk-priced surcharge, declared parameter, not actuarial science.
- **Evidence and clients.** Cohort tails 47/47 and threshold tails
  49/49 in regtest; whitepaper/architecture/manual rewritten EN+PT-BR;
  CI workflows in tree; hidden clients graded manual-only 7.0/10,
  technician 7.8/10, hurried 7.0/10 before the fixes, their majors
  fixed; complete suites whole at the final head `8f54a14` (Rust 165,
  prototype 1,265, oracle 538, root 113, docs-sync 133, zero skips,
  zero `expectedFailure`), regtest matrix and affected rehearsals
  green. No hosted CI run exists yet — that is the condition.
- **53, the closing council.** Criteria fixed before judging, from the
  ruler as written; C7 1-4 and C8 1-8 judged one by one; C8 closed,
  C7 conditional on the first hosted push run of `ci.yml`/`regtest.yml`
  being green (red reopens at 36/37); named limits kept in
  `GATES_C7_C8.md` (DKG batches, chunked fund setup, roll fee v2,
  both motors must not run on one vault, first-come ledger draw,
  `tx.rs`, name residue); full vision re-scored unmoved, 40.8%. WP6
  Signet roll 2026-12-22 a dated observation; failure reopens A8.

## 0.10.0 — 2026-12-17

Minor bump: a decided design change, no slice closed. State: 35/37
v1.0 slices closed (94.6%; A 15/15, B 13/13, C 7/9) beside 40.8% of
the full Phases 0-5 vision, both unchanged — the missing tails were a
defect inside already-closed slices and the C8 gate, not a new slice,
and correctness inside already-partial roadmap deliverables
(`GATES_C7_C8.md`). Open exactly: C7 and C8, remainders named there.
Not 100%, not a product.

- **C8 adversarial pass executed; critical reproduced.** No
  out-of-band L1 settlement existed in any path: 49.9% of face by
  refund at -50.1% against 100% at -50.0%, US$ 4,000 (40%) at -60%
  where the README printed the intended US$ 8,000, 200.1% to the user
  at +100.1%. Grid deviation corrected to 50.4 bp (2x) / 83.0 bp
  (1.5x) against the fund's 50 bp deductible.
- **Per-vault tail CETs built (DECISIONS 37).** 303 CETs a tier, step
  301 whole vault to the user below the floor, step 302 the cap split
  above the cap, single-oracle and threshold; regtest-confirmed
  single-oracle 19/19 (222,022-sat single output; 55,556/166,466;
  consensus refused the wrong secret), threshold library-tested only.
  Limits: WP5 completion not wired to tails, router backstop refuses
  out-of-band quotes, lifecycle-vs-engine fee gap on 301, early roll
  cooperative only on threshold/cohort, fund without an L1 carrier.
- **Cohort tails decided and built in emulation (DECISIONS 38,
  `docs/cohort-tail-council.md`).** Full enumeration, 5,501 buckets a
  tier, same clamp, cliff regression passing; about 38.5 CPU-seconds
  a vault in release, 759,340 bytes, about 293 debug CPU-seconds a
  setup. **No cohort tail CET spent in regtest** — named C8 remainder.
- **C7 hidden clients, in part.** Rigorous technician 7.5/10, hurried
  user 6/10; no graded manual-only report reached integration, so no
  grade is claimed. `simulate.py` no longer prints "Guaranteed" for
  the capped forward, banner/verdict/`--help` fixed and
  regression-locked; README quickstart and truthful tail surface
  EN/PT-BR; dated superseding note on the v0.3.0 whitepaper and
  architecture (rewrite still open). Oracle complete 501/501 was on
  the pre-tail head `c65e835`, not this tree; no hosted CI, no complete
  run on the new head.
- Counts re-measured by collection on the merged tree: 1,128
  prototype, 507 oracle, 142 Rust `#[test]`, 98 root. Run at
  integration: root 98 OK, targeted tail/lifecycle/engine 76 OK,
  cohort Python 26 OK, docs-sync and gate-surface tests after the
  documentation pass; Rust full release: 141 lib + 1 bin passed, 0 failed (full `cargo test --offline --release` on the merged tree; the first full run caught one stale cohort assertion -- bucket 3071 expected absent, now the clamped tail -- corrected to assert the exact tail split and refusal past the pinned table, then the full suite re-run green). Not run
  complete on the new head: the 1,128/507 suites and the regtest
  rehearsals. Rust crate 0.4.0 to 0.10.0 (the 0.4.0 entry declared the
  crate follows the design version; five bumps had been missed).

## 0.9.0 — 2026-12-17

Minor bump: three closed slices. State: 35/37 v1.0 slices closed
(95%, 94.6%; A 15/15, B 13/13, C 7/9) beside 40.8% of the full
Phases 0-5 vision (`V1_RULER.md`), unchanged: cohort buckets closed
in emulation (logical operators in one physical process, no
independent operators, live network or commercial feed) stay inside
the already-partial threshold deliverable, and the manual plus its
from-zero acceptance are v1.0 gates, not roadmap deliverables. Open
exactly: C7 hidden rigorous clients and C8 final adversarial pass
with closing council. This is not 100% and not a product.

- **A15 closed (emulation, DECISIONS 36).** Variable-length cohort
  pre-signing in Rust (real two-party MuSig2 exchange, secret-free
  gates, own `SFDC` v1 encoding; the 301-step per-vault path
  untouched), regtest cohort CET spends from real threshold shares
  (26/26 checks, including the 1.5x cushion bucket outside the 2x
  band), driver cohort choice pinning `cohort_set_id` in a
  hash-chained journal and WP5 setup consuming the pin,
  per-operator leaderless transport with dealerless Joint-Feldman
  DKG, and the 1.5x cohort band [P0/3, 2.0x] with identical Rust and
  Python vectors. Limits named in the ruler: emulation, in-memory
  cohort operator, WP5 cohort complete/roll refuse by name, driver
  2x only, no live oracle, liquidity or peg proved. Privacy
  precisely: non-singling-out by the oracle, not anonymity.
- **C6 closed, and C4 with it.** The manual was executed from zero
  in a clean clone against `4b92ccc`, manual only
  (`ACCEPTANCE_C6.md`): the documented suite failed its own WP5
  gate because `cargo test` does not leave `wp5_setup` — explicit
  build line fixed in both manuals and runbooks, WP5 module 38/38,
  0 skipped — the dry-run ledger became a labelled, verified
  replay, stale status was fixed, and 8 docs-sync regressions
  failed before and pass after. Not executed, named there: track D
  Signet repetition (faucet plus calendar), sibling rehearsals,
  cold cache, the clone step itself.
- Integration checks run on the merged tree: full
  `cargo test --offline` 137 lib + 1 bin passed, targeted Python
  oracle cohort 33 OK, prototype cohort 19 OK, WP5 38 OK with the
  binary gate, root 93 OK, docs-sync re-run clean after
  re-measuring counts (1115 prototype/tests, 501 oracle, Rust 138).
  No full heavy Python suite as one block and no regtest rehearsal
  re-run are claimed at integration; the fronts' regtest evidence
  (A15 26/26, C6 track C 49/49) stands as recorded. The WP6 Signet
  roll maturing 2026-12-22 remains a dated observation, not a
  result.

## 0.8.0 — 2026-12-17

Minor bump: two closed slices and the manual as product inside a
slice that stays partial. State: 32/37 v1.0 slices closed (86%,
86.5%; A 14/15, B 13/13, C 5/9) beside 40.8% of the full Phases
0-5 vision (`V1_RULER.md`), unchanged: the driver-level regtest
roll sits inside the already-partial Phase-1 manual-roll
deliverable (on-chain criterion: the dated 2026-12-22 Signet
roll), and the 1.5x class is library terms/grid plus one-process
journal emulation inside the already-partial economics
deliverable. Open exactly: A15, C4 (only C6 remains), C6, C7, C8.

- **A8 closed (regtest).** The driver's own functions in runbook
  order against a throwaway regtest node (33 checks): setup, real
  wallet PSBT signing, bound chain reads, exact top-up 95,738
  sats at -30% and withdrawal 50,782 sats at +30%, who-pays exact
  from bound prevouts, reopened grid settled and reopened refund
  confirmed (`prototype/regtest/DRIVER_ROLL.md`). One local node,
  test oracle, exact steps, no interactive MuSig2 session; the
  Signet roll on 2026-12-22 is a dated observation and failure
  reopens A8.
- **B10 closed (emulation).** The 1.5x class (HP 2C, total 3C,
  floor P0/3) across Rust L1 terms/vault id, per-vault 301-CET
  grid, oracle sets, transactions and the Python lifecycle,
  engine journal, keepers and economics wiring; legacy journals
  load as 2x, tampering fails replay. At -60% the 1.5x CET still
  pays 100.00% vs 82.00% gap recovery at 2x. Limits named: WP5
  driver still 2x only, A15 cohort band refuses 1.5x by name, no
  1.5x regtest spend, no live HP capital or peg proved.
- **C4 partial, only C6 remains.** Bilingual manual and runbook
  as product, documented commands locked by docs-sync; nobody
  has yet executed it from zero following only the manual, so C4
  does not close.
- Integration checks run by the integrator: targeted Python
  45 + 190 OK, full `cargo test --offline` 130 lib + 1 bin
  passed, docs-sync re-run clean after re-measuring counts
  (1096 prototype/tests); no full heavy Python suite or regtest
  rehearsal re-run claimed.

## 0.7.0 — 2026-12-17

Minor bump: one closed slice and two decided designs inside slices
that stay partial. State: 30/37 v1.0 slices closed (81%, 81.1%;
A 13/15, B 12/13, C 5/9) beside 40.8% of the full Phases 0-5
vision (`V1_RULER.md`), unchanged: the keeper's regtest roll is
evidence inside the already-partial Phase-2 auto-roll deliverable
(whose criterion is the threshold/rollup testnet), cohort buckets
stay inside the already-partial threshold deliverable, and the B10
wiring is one-process emulation, 1.5x still missing.

- **A13 closed (regtest, DECISIONS 35).** The auto-roll keeper
  drives co-signed top-up and withdrawal rolls confirmed in regtest
  (34 checks); co-sign refusal/timeout settles the attested CET
  alone — correcting "refusal → refund", which would pay the
  refusing party 47,719 sats at -30% — and the pre-signed refund
  runs only under oracle silence. HP-refusal settlement is not
  fee-free in v1.0; reopening trigger: a signed refusal over an
  authenticated co-sign transport. Test oracle, caller-supplied
  co-sign status, exact grid steps; limits in
  `prototype/regtest/KEEPER.md`.
- **A15 partial (DECISIONS 33).** Literal digit decomposition
  rejected with numbers (2,932+ CETs/tier); vault-id-free cohort
  buckets built (~278 CETs/tier, 2 nonce DKGs per cohort), both
  threshold tiers and the Rust grid wired. Remaining:
  variable-length cohort pre-signing in the transaction layer,
  regtest cohort spend, driver cohort choice, per-operator
  transport.
- **B10 partial, 3 of 4 (DECISIONS 34).** Journaled funding
  accrual without widening the 800 bp governance bound,
  registry-checked replay, capped mining pass-through, signed spot
  pair, 10% mint pause, M8 to the fund. Remaining alone: the 1.5x
  class across L1 and the engine journal.
- Counts re-measured by discovery at integration: 1066 prototype
  tests (1038 + 13 + 15), 483 oracle (461 + 22), 116 Rust
  `#[test]` in source, 93 root. Targeted runs only (28 + 22 OK)
  plus docs-sync; no full heavy suite or regtest re-run claimed.

## 0.6.0 — 2026-12-17

Minor bump per the rule above: one closed slice and one decided
economics design inside a slice that stays partial. State at this
version: 29/37 v1.0 slices closed (78%, 78.4%; A 12/15, B 12/13,
C 5/9) beside 40.8% of the full Phases 0-5 vision (`V1_RULER.md`),
unchanged: B9 is correctness inside the already-closed Phase-0
simulation deliverable, and the B10 registry/pass-through are
emulation and a council decision inside an already-partial
deliverable, still unwired from the engine journal.

- **B9 closed.** All 14 `simulate.py` defects isolated by the
  independent, non-circular validation are fixed (keeper carve on
  the swap stack only, cadence counts from the printed run, each
  currency's own fall, range widths, exact scenario prices,
  largest-remainder aggregate exactness); the 14 expected failures
  are now passing regressions at full strength and the document
  numbers they moved are updated EN/PT-BR. Root suite 93 OK.
- **B10 sub-slice, still partial (DECISIONS 32).** Bonded HP
  capacity registry (BIP340-signed commitments, bond UTXO checked
  at registration and reservation, utilisation per currency/class,
  post-reservation capped kink, pause beyond capacity) and capped
  mining-fee pass-through decided with measured numbers; hard
  minimum and longer cycle rejected. A bond UTXO is proof of funds
  at check time, not a slashable lock. Remaining exactly:
  engine/insurance journal wiring, signed v2 spot plus M8, 1.5x
  across L1/journal, wiring regressions. Integration found and
  fixed an import defect that made the new test module fail only in
  full discovery; counts are 1038 prototype tests (1018 + 20),
  docs-sync green.

## 0.5.0 — 2026-12-17

Minor bump per the rule above: two closed slices, one decided
transport design, and a validation that deliberately did not close
its slice. State at this version: 28/37 v1.0 slices closed (76%)
beside 40.8% of the full Phases 0-5 vision (`V1_RULER.md`) — the
threshold roadmap deliverable stays partial (one process, loopback
and emulated carriers, no independent operators or real network),
and independent validation is evidence inside the already-closed
Phase-0 simulation deliverable.

- **A10 (emulation).** Per-operator FROST signing session for the v2
  price round in `tier_operator` over transport (5/5 new tests):
  session binds tier, epoch, pubkey, pinned set, round hash, signer
  set and attempt; attempt durable before any envelope leaves;
  identifiable abort and fail-closed refusals; a loopback round is
  consumed by the real engine and the stress tier redeems. Limits:
  one test process holds the operators, the unsigned round is
  caller-supplied, signing-session liveness under fault unproven.
- **A14 / DECISIONS 31 (emulation).** Leaderless signed-evidence
  flood (6+6 phases, no leader, no board in the critical path) with
  a partition/drop/delay/crash harness (11/11): exhaustive crash
  boundaries and all 63 bipartitions, equivocation excluded, forged
  ballot rejected, fail-closed outside the stated bound, never two
  prices. Limits: virtual clock, caller-chosen faults, not full
  Byzantine liveness (a late adaptive injection can cost a round,
  measured fail-closed).
- **B9, still partial on purpose.** All 30 inline `simulate.py`
  sections independently validated (subprocess output re-derived
  from published literals; root suite 93 tests OK), isolating 14
  real defects as named expected-failure regressions. The slice
  closes only when those defects and the document numbers they move
  are fixed by council decision.
- **WP5 binary gate.** `SFD_REQUIRE_WP5_BIN=1` turns a missing or
  stale `wp5_setup` binary into a loud failure instead of 24 quiet
  skips or old Rust tested as the tree; root independent tests added
  to the documented suite; DECISIONS count unpinned in the README.

## 0.4.0 — 2026-12-17

Minor bump per the rule above: three closed slices and two decided
design changes. State at this version: 26/37 v1.0 slices closed
(70%) beside 40.8% of the full Phases 0-5 vision (`V1_RULER.md`) —
none of the three moved the roadmap ruler: SATBRL on regtest with
a test oracle stays the already-partial Phase-2 SATBRL deliverable,
and the fee-market builder and who-pays ABM are evidence inside
already-partial deliverables, not roadmap bullets.

- **A11 (regtest).** The pinned SATBRL vault funded, settled and
  rolled in both shapes (top-up at -30%, withdrawal at +30%),
  23/23, synthetic labelled PTAX-midpoint fixes through the real
  `brl_leg`, consensus rejecting the wrong-step attestation.
  Limits: test oracle, synthetic exact-step fixes, one miner-paid
  funding output, mocktime; nothing about Signet or a real peg.
- **A12 / DECISIONS 29.** Plain v2 CPFP bump builder with a
  mandatory fee cap and who-pays per line (21/21 tests); a planned
  roll is priced as the CPFP child itself and the HP pays it in
  both shapes; refund-deadline assessment; regtest congestion
  rehearsal with real mempool/RBF/miner selection at emulated
  scale. Limits: no live auto-bump driver (unsigned transaction,
  caller-observed state/market/clock), not wired into Rust/CLI,
  integer sat/vB, and exact-input funding or a top-up roll has no
  unilateral bump path.
- **B8 / DECISIONS 30 (emulation).** Who-pays stress ABM with L1
  mining fees from the real transaction vsizes and whole-journey
  costs (12 tests, conservation asserts); churn fixed one-way
  (fund 60% of mint/redeem, not 50%); a 5% fund covers a 2x gap
  only to -51.46% (-60% recovery 82.00%) and is disclosed as
  deductible-plus-a-little, never gap insurance. Hard finding: a
  10,000 vault at 20 sat/vB and 3% funding loses the HP 161 bp on
  a flat price (breakeven notional 16,701); minimum notional,
  fee pass-through or a longer cycle is an open council item
  inside B10, not decided silently.
- The Rust crate version follows the design version (it had stayed
  0.2.0 through 0.3.0); no code changed by that alignment.
- From-zero acceptance (C6) is still pending; nothing here claims
  it.

## 0.3.0 — 2026-12-17

Minor bump per the rule above: two closed slices and two decided
design changes. State at this version: 23/37 v1.0 slices closed
(62%) beside 40.8% of the full Phases 0-5 vision (`V1_RULER.md`) —
neither slice moved the roadmap ruler: B11 is unbound emulation
inside the already-partial Phase-2 pool/AMM deliverable, B12 a
decision rejecting a mechanism.

- **B11 / DECISIONS 27 (SOL-04, C4/G4/M3).** Class-B (daily-fixing
  only) pools are born wide or refused (CL >= 200 bps, A <= 10),
  pause swaps and deposits fail-closed in the weekend window and
  whenever the centre fixing is over 30 h old, charge a
  sqrt-age staleness fee on weekdays, and never pause withdrawals
  or claims (8/8 tests). Temporal CL widening rejected with
  numbers. Limit named: unbound emulation — no bound class-B
  pool, signed class-B round or fixing feed exists, so clock and
  fixing time are caller-asserted until oracle wiring.
- **B12 / DECISIONS 28 (SOL-03).** The global corrected R factor
  is rejected for Tier-1 bilateral with council numbers (no
  atomic carrier over independent CETs, the cut would pay the
  safe vault's hedge provider, the run is manufactured, par
  breaks); the corrected candidate stays built, tested and
  pinned disabled (5/5 tests), with a four-part reopening gate.
- From-zero acceptance (C6) is still pending; nothing here claims
  it.

## 0.2.0 — 2026-12-17

Why a minor bump, plainly: the design changed greatly under "v0.1"
and nobody bumped it. This entry does not invent backdated versions
for the days in between; it records, from `git log`, what actually
changed, and starts the discipline above. State at this version:
21/37 v1.0 slices closed (57%) beside 40.8% of the full Phases 0-5
vision (`V1_RULER.md`) — a version bump is bookkeeping, not progress.
0.2.0 was set in this same integration, so it covers the slices below
rather than churning to a second minor on the same day.

- **2026-12-17 — closed ruler, audit remediation, Tier-1 decision.**
  Adversarial audit published in full, 34 findings (`d657a92`), and
  remediated/integrated (`fd2b258`): single source of truth
  `spec/params.json`, docs-sync checker, relayable floor CET,
  derived supply, capped kinked funding and 1.5x class decided,
  BTC subordinated tranche rejected with numbers (DECISIONS 21-22).
  SOL-09 decided (`998df87`, DECISIONS 23): Tier-1 bilateral,
  non-fungible; fungible Tier-2 SATX a post-v1.0 limit with gates.
  Closed v1.0 ruler (`bf43ec0`); showcase README with reproducible
  phase weights (`c5d7d5f`); fund-gated mint cap wired and
  supply-shrink priced (`78986da`, DECISIONS 24-25); actual DKG
  5-of-7/6-of-7 shares completed both tier CETs on regtest
  (`6d72560`); v2 price round signed by actual threshold shares,
  producer side (`ec791b0`); integration `eb9f9a0`.
- **2026-12-17, same integration — A10 consumer, B13, C5, C9.** The
  engine mints/redeems/roll-checks FROST-signed v2 rounds fail-closed
  (`5135f01`; transport signing session still missing, A10 partial);
  fractional routing by denomination ladder + exact subset selection,
  no buffer pool (`e0d6916`, DECISIONS 26, emulation, limits in the
  ruler); short pending list and this versioning (`e940f74`).
- **2026-12-16 — pool and claims economics decided and implemented
  in emulation.** Pool parameters revised (A = 25, 50 bps
  vol-scaled, 80/20/0; `715a83d`), genesis reserves 50/50
  (`9208f08`), breaker swap pause (`bdde814`), 1 bp protocol roll
  fee (`0c3fe65`), insurance/LP claim payouts, in-kind crediting and
  draw, re-centring cadence (`294c426`), in-kind counts zero
  (`ca3a781`), LP attribution (`50c0aab`), cap ladder wired opt-in
  (`519481e`), forwards composed (`8c5fa90`). DECISIONS 5, 8-19.
- **2026-12-15 — Signet settlement and the emulated engine.** USD
  and EUR vaults funded and settled on Signet, both CETs confirmed
  in block 335268 (dated on-chain record; WP6 top-up confirmed in
  block 335277, `4bbfa8f`). Threshold oracle: FROST DKG/signing
  (`a597710`), per-tier CET grids, transport (`2cdf138`). Emulated
  mint/redeem engine (`b1287c7`), hybrid AMM (`4f88055`), bound AMM
  rate, auto-roll keeper (`d68510d`).
- **2026-12-13 to 2026-12-14 — L1 prototype hardened.** Phase 1
  prototype batch (`1f5154f`), funding PSBT, timelocked refund,
  whole 301-CET grid pre-signed, secret-free verifiers, regtest
  consensus rehearsal (wrong step rejected, refund, both roll
  shapes), strict parsing at every boundary, chain view and
  broadcast preflight.
- **2026-12-08 to 2026-12-10 — currency designs.** SATBRL, SATJPY,
  SATGBP, SATCHF, SATAUD, SATCAD, SATNZD, SATSEK, SATNOK, SATMXN
  fixing/cost designs (v1.0 later scoped to USD/EUR/BRL; the rest is
  full-vision material), Phase 1 Signet plan, Schnorr
  adaptor-signature prototype (`7fa8e9e`), adversarial review of
  design v0.1 (archived snapshot, 2026-12-09).

## 0.1 — 2026-12-07

First design (`85df9f5`): manifesto, whitepaper, simulation;
AMM shoot-out and hybrid AMM decision the same day (`aeb1690`).
Design only — no prototype, no test-network vault, no engine.
Everything after this date shipped, wrongly, still calling itself
v0.1; 0.2.0 above is the correction, not a claim that the work in
between was one release.
