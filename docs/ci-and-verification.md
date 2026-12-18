# Hosted CI and the canonical verification commands

Gate C7, remainder 1 (`GATES_C7_C8.md`): "No hosted CI, and no
complete run recorded on the new head." This document is the hosted
half and the exact commands, in one place. It changes no test and no
count: `prototype/runbook.md` section 6 and `MANUAL.md` section 4.3
remain the documented suite, `scripts/check_docs_sync.py` remains the
mechanism that keeps declared counts honest, and a discovery count is
still not a pass. **Design, motor and simulations, NOT a product** --
a green hosted run is evidence that the laboratory code does what its
tests say on a clean machine, and nothing about adoption, liquidity,
a peg, or mainnet, which stays behind the owner's new express
decision.

## 1. The canonical complete run, locally

From the repository root, in this order. Order matters, and the
explicit build line is not optional: from-zero acceptance (C6) proved
`cargo test` alone does not leave `target/debug/wp5_setup` in a clean
tree, so the suite failed its own binary gate.

```bash
export TMPDIR="$HOME/sfd-tmp"
mkdir -p "$TMPDIR"
python3 simulate.py
python3 scripts/audit_currency_math.py
(cd prototype && cargo test --offline)
(cd prototype && cargo build --offline --bin wp5_setup)
SFD_REQUIRE_WP5_BIN=1 python3 -m unittest discover -s prototype/tests
python3 -m unittest discover -s prototype/oracle/tests
python3 -m unittest discover -s tests
python3 scripts/check_docs_sync.py
```

The gates inside those lines, named so nobody "fixes" a slow run by
removing one:

- `SFD_REQUIRE_WP5_BIN=1` -- the WP5 binary gate. Without it, a
  missing or stale (older than the Rust sources) `wp5_setup` binary
  skips the round-trip tests with the reason named; with it, either
  is a loud failure. `prototype/wp5.py` looks at exactly one path,
  `prototype/target/debug/wp5_setup`. A complete run without this
  variable is not a complete run.
- A roomy `TMPDIR` -- the WP5 round trips each build a full CET grid;
  a 512 MB tmpfs `/tmp` filled and failed them on 2026-12-17. That is
  an environment limit, not a pass.
- Repository root for every Python suite -- several oracle tests
  import `prototype.*`; discovery from inside `prototype/` is not the
  documented invocation.
- `--offline` after the first fetch -- the first cargo build needs
  the crates in `prototype/Cargo.lock` already cached or network to
  fetch them once; offline afterwards proves no further network.
- Read the skips. Any skip should name its reason; a skip is never a
  pass, and a suite you did not actually run, with its exit code, is
  not evidence.

Reference toolchain: Python 3.12.3 (standard library only -- there is
nothing to pip-install), Rust 1.100.1, Bitcoin Core 32.1.0 for
regtest (`prototype/WP1_ENVIRONMENT.md`, `MANUAL.md` section 3). The
crate is edition 2021 with dependencies pinned in
`prototype/Cargo.lock`.

### Regtest rehearsals, locally

With `bitcoind`/`bitcoin-cli` on `PATH` or in `~/.local/bin` (two
scripts, `rehearse_fee_market.py` and `probe_truc_p2a.py`, look only
in `~/.local/bin`), cargo available, and the WP5 binary built as
above, each from the repository root:

```bash
python3 prototype/regtest/rehearse_wp5.py
python3 prototype/regtest/rehearse_tail_cets.py
python3 prototype/regtest/rehearse_threshold_cet.py
python3 prototype/regtest/rehearse_cohort_cet.py
python3 prototype/regtest/rehearse_driver_roll.py
python3 prototype/regtest/rehearse_keeper.py
python3 prototype/regtest/rehearse_satbrl.py
python3 prototype/regtest/rehearse_fee_market.py
python3 prototype/regtest/probe_truc_p2a.py
python3 prototype/regtest/rehearse_cohort_tails.py
python3 prototype/regtest/rehearse_threshold_tail_cets.py
python3 prototype/regtest/rehearse_early_settlement.py
python3 prototype/regtest/rehearse_cohort_early.py
python3 prototype/regtest/rehearse_fund_l1.py
python3 prototype/regtest/rehearse_grid_v2.py
python3 prototype/regtest/rehearse_insured_funding.py
```

The last three landed in the hard14/15 integration (2026-12-17;
47/47, 49/49 and 11/11 on their fronts' trees, records in
`docs/cohort-tails-regtest-2026-12-17.md`,
`docs/threshold-tail-regtest-2026-12-17.md` and
`docs/early-settlement-council.md`) and were added to the regtest
matrix at integration; all three invoke cargo `--release` themselves,
two with `--offline`, so the workflow pre-builds `early_cet` beside
`regtest_cet`. Cycle 2 (2026-12-17) added the last two:
`rehearse_cohort_early.py` (15/15 on its front's tree, the same release
`early_cet` example) joins the push matrix, and `rehearse_fund_l1.py`
(24/24) started **dispatch-only with a 350-minute timeout**, because
it pre-signs and secret-free recomputes a whole 3,071-bucket draw
table in pure Python (288.6 s sign + 425.3 s verify locally under
heavy shared load, one of its two cohorts). That was a decision,
declared: a first dispatch would measure it hosted, and only then
would the push path be an honest question. It was measured on
2026-12-18 (section 3: 24/24 hosted, 96 s of job wall), so it runs
on push too and is no longer skipped there; the timeout stays a
ceiling. Locally, budget accordingly and do not call a timeout a
pass.
Cycle 3 (2026-12-17) added the last two, both on push:
`rehearse_grid_v2.py` (12/12 on its front's tree; cargo
`--offline --release --example grid_v2_cet`, pre-built) and
`rehearse_insured_funding.py` (18/18; the WP5 binary at the gated
path, one normal-tier draw and not the whole 3,071-bucket table,
which is exactly why it never needed the fund rehearsal's
dispatch-only start). 180 minutes is a ceiling with room -- the
2026-12-18 hosted runs measured these jobs in section 3 -- and a
timeout is never a pass.

Each starts its own throwaway regtest node and exits 0 only if every
check it prints passes; the printed count is the authority, not a
number copied into a document. Read the sibling document in
`prototype/regtest/` before quoting a result. Local consensus, free
coins, a movable clock: transaction shapes proven, live fees, peers,
liquidity and a peg not.

### Full property grids, locally

The unit suites wrap the property scripts at reduced grids. The full
deterministic grids are the 18 `scripts/verify_*_properties.py`
scripts, each runnable alone from the root, for example
`python3 scripts/verify_engine_properties.py`. Property verification
over a grid is not a formal proof and not an independent audit, as
every one of those headers says.

## 2. What the hosted CI runs

Three workflows, no secrets, read-only token, no deployment. The only
network use is fetching the pinned toolchain, the crates in the
committed lockfile, and (regtest only) the pinned node tarball.

### `.github/workflows/ci.yml` -- push to main, pull requests, on demand

Four parallel jobs, because the suites are slow by design and cutting
them down to fit one job would be the false evidence the gates exist
to catch:

| Job | Runs, complete | Timeout |
|---|---|---|
| Surface | `simulate.py`, currency audit, root tests, docs-sync | 60 min |
| Rust | `cargo test --release --locked` in `prototype/` | 180 min |
| Prototype | WP5 binary built, then `SFD_REQUIRE_WP5_BIN=1 python3 -m unittest discover -s prototype/tests` | 300 min |
| Oracle | `python3 -m unittest discover -s prototype/oracle/tests` | 180 min |

Python is pinned to 3.12 and Rust to 1.100.1 (installed with rustup
in the job, so the log names the toolchain instead of drifting with
the runner image; there is still no `rust-toolchain` file in the tree
-- that C7 remainder is not closed by a workflow variable). Cargo
registry and `prototype/target` are cached on the lockfile hash.

Two deliberate, labelled deviations from the local commands, both
about build profile, neither about what is tested:

1. **Rust in `--release`, `--locked`, not `--offline`.** The runbook
   itself says cohort-heavy suites belong in release: a debug cohort
   setup is about 293 CPU-seconds against 38.5 in release
   (DECISIONS 38), and the Rust suite builds several. `--locked`
   makes the committed `Cargo.lock` the dependency set -- a lockfile
   that would have to change fails instead of drifting. Not
   `--offline`, because a fresh runner has a cold crate cache and
   fetching the locked crates once is the documented first step.
2. **The WP5 binary is the release build, copied to
   `prototype/target/debug/wp5_setup`.** That is the one path
   `prototype/wp5.py` gates on. Same sources, same lockfile, fresh
   mtime, so `SFD_REQUIRE_WP5_BIN=1` is exercised at full strength;
   only the optimization level differs from a local debug build, and
   it is the difference between about 293 and 38.5 CPU-seconds for
   every cohort setup the prototype suite builds. Debug-profile
   evidence remains a local run, and the workflow says so in its
   header.

Runs on main are never cancelled by a newer push (a run is evidence
for a head); superseded pull-request runs are.

### `.github/workflows/regtest.yml` -- push to main, on demand

One job per rehearsal from section 1, fifteen in the push matrix
plus the fund rehearsal as its own job, on push too since the
2026-12-18 dispatch measured it (sections 1 and 3),
`fail-fast: false` so one failure cannot hide the other verdicts,
180 minutes each, 350 for the fund. The node is Bitcoin Core 32.1, the reference
version, downloaded from the project's official site and refused
unless its SHA-256 equals the value pinned in the workflow -- the
same digest verified against the signed `SHA256SUMS` when the
reference machine installed it. The hash pin is what CI checks;
re-verifying the release signatures is a human step and CI does not
claim it. The binaries are installed into `~/.local/bin` because two
scripts look nowhere else.

The scripts invoke Rust themselves and CI does not rewrite that:
most call `cargo run --example regtest_cet` in debug,
`rehearse_tail_cets.py` calls it `--release`, and
`rehearse_driver_roll.py` needs the WP5 binary (the release build at
the gated path, as above). All three are pre-built so the rehearsal
step is the rehearsal, not the compile. The cohort rehearsal is the
slow one by arithmetic: four `cohort-cet-external` calls, each
pre-signing both full 5,501-bucket tier grids in debug at about 293
CPU-seconds a setup, plus the pure-Python threshold DKG -- tens of
minutes, inside the timeout, and the reason this workflow is
evidence for a head on main rather than a toll on every pull request.

### `.github/workflows/properties.yml` -- push to main, on demand

The 18 full property grids, one runner each, 350 minutes kept as a
ceiling. They were on demand only while their hosted runtimes were
unmeasured; the first dispatch (2026-12-18, section 3) measured
every grid in seconds and caught three stale scripts and one real
minor defect, so the grids now run on every push to main as well: a
dispatch-only grid does not follow a decision if nobody dispatches
it. Not on pull requests, like the regtest matrix -- evidence for a
head on main, not a toll on every proposed change.

## 3. Measured times, and what is not measured

Local, shared machine, from-zero acceptance C6 (`ACCEPTANCE_C6.md`,
2026-12-17, pre-tail counts) -- a floor for expectations, not a
promise about a hosted runner:

| Suite | Measured | Tree |
|---|---|---|
| `simulate.py` | 2 s | C6 |
| Root tests | 5.7 s (93 tests) | C6 |
| `cargo test --offline` debug, clean build | 665 s (130 + 1) | C6, pre-tail |
| Prototype suite | 431 s, plus 263 s for the WP5 module with the gate on (24 round trips) | C6, pre-tail |
| Oracle suite | 712 s (483 tests) | C6, pre-tail |
| `rehearse_wp5.py` | 122 s, 49 checks | C6 |
| One cohort setup | about 293 CPU-s debug, 38.5 CPU-s release | DECISIONS 38 |

The surface job's exact commands were run locally when these
workflows were written (2026-12-17, head `8036f00` plus the workflows,
shared machine under heavy parallel load): `simulate.py` exit 0 in
3 s, currency audit 167 checks passed, root suite 98 tests OK in
31 s, docs-sync 114 checks passed; discovery on that tree counted
1,128 prototype / 507 oracle / 98 root and 142 Rust `#[test]`
functions. The heavy suites were not re-run complete in that front --
that is the integration run and then the hosted run, not a claim made
here. Integration note, 2026-12-17 (hard14/15): counts on the merged
tree are 1,132 prototype / 525 oracle / 107 root / 6 regtest-offline
and 146 Rust `#[test]` functions, docs-sync 123 checks; the exact
local runs are in the dated addendum of `GATES_C7_C8.md`. Cycle-2
integration note, 2026-12-17: counts on the merged tree are 1,201
prototype / 525 oracle / 111 root / 6 regtest-offline and 153 Rust
`#[test]` functions, docs-sync 133 checks, fourteen regtest rehearsals
in the matrix (fund dispatch-only). Cycle-3 integration note,
2026-12-17: counts on the merged tree are 1,237 prototype / 535
oracle / 111 root / 6 regtest-offline and 163 Rust `#[test]`
functions, docs-sync 133 checks, fifteen regtest rehearsals plus one probe in the
matrix (fund still dispatch-only; grid v2 and insured funding on
push, hosted times unmeasured). Final-corrections note, 2026-12-18: counts on the merged tree are 1,265
prototype / 538 oracle / 113 root / 6 regtest-offline and 165 Rust
`#[test]` functions, docs-sync 133 checks; the matrix is unchanged
(fifteen rehearsals plus one probe, fund dispatch-only, and the full
3,071-bucket fund rehearsal was not re-run to completion after the
H2-H4 shape changes -- a short regtest run confirmed them). No hosted
run exists yet -- workflows in the tree are not green CI.

Correction, 2026-12-18: the first hosted push (`d2e5d85`) was
unrunnable in zero seconds, all three workflows, zero jobs -- a
workflow-file defect, not a run. Two root causes, confirmed with
`actionlint` 1.7.12: the `runner` context in a job-level `env`
(`TMPDIR`, all three files) and the `matrix` context in a job-level
`if` (the dispatch-only fund filter in `regtest.yml`); neither
context exists where it was used. Fixed with no coverage or timeout
change: `TMPDIR` set from a first step, the fund rehearsal as its own
dispatch-only job at 350 minutes (skipped, visibly, on push) beside
the fifteen-rehearsal matrix at 180. By DECISIONS 53's own words
unrunnable reopens C7, so the count is 36/37 = 97.3% until a green
hosted push run (`GATES_C7_C8.md`, last section). Hosted runtimes are
still unmeasured; no green hosted run exists yet.

Green, 2026-12-18, same day: the corrected push at `17d4fe4` passed
`ci.yml` (run 50235736960, 4/4 jobs, zero skips -- surface 9 s, Rust
release 164+1 in 2 m 20 s, prototype 1,265 with the WP5 gate on in
4 m 02 s, oracle 538 in 4 m) and `regtest.yml` (run 50235737057, 15/15
push rehearsals, fund skipped as dispatch-only; slowest cohort CET
8 m 45 s wall, everything else about ninety seconds or less, setup
included). Those are the first measured hosted times; the timeouts
have an order of magnitude of room and stay as ceilings, not as
estimates. C7 closed again on that run (`GATES_C7_C8.md`, last
section). At that moment `properties.yml` had still never been
dispatched; the dispatch below, the same day, supersedes that.

### The hosted dispatches, 2026-12-18: fund measured, grids measured, four reds

By the owner's order, head `c642cb9`, both dispatch-only workflows
were dispatched and read from their logs.

**`regtest.yml`, run 50314490280, green: 15/15 matrix rehearsals
plus the fund.** `fund_l1` passed **24/24 hosted**: the whole draw
table, 3,071 buckets by 3 members, 23.6 s sign + 40.7 s secret-free
verify in pure Python, **96 s of job wall**. The slow job was cohort
CET at 15 m 28 s, not the fund. The fund is therefore never again
"skipped, not counted" as a measurement: it was measured hosted,
and from this date its job runs on push too (section 2). The earlier
push run's visible skip stays in the record above as that run's fact.

**`properties.yml`, run 50314480850: 14/18 grids green, 4 red, and
every grid finished in seconds** -- the slowest autoroll at 23.8 s.
The green fourteen, checks as printed: cap_ladder 1,613,004 (14.3 s),
cadence 523,382, forwards 277,027, payout 243,106, insurance 240,845,
router 212,658, amm 190,102, engine 41,304, stress_twap 17,078,
chainview 13,961, bound_amm 9,796, bip340 2,917, preflight 2,753,
autoroll 1,199. The four reds, causes and fixes, all fixed in the
tree that carries this note (design 0.11.1):

1. **lifecycle** (`bd32968`): a stale script, predating DECISIONS 40
   -- it still demanded a redeem fee on tail 301, where nobody pays.
   The grid now proves that rule across all 303 outcomes: 29,650
   checks, 414 refusals, 0 failures.
2. **CLI** (`22f6fca`): a stale script, predating DECISIONS 53 -- it
   demanded the old empty success over a missing ledger, where a
   missing ledger is now a named code-1 refusal. 1,330 checks, 0
   failures.
3. **policy** (`d084c65`): a stale script, predating the audit P3
   floor it helped find -- the 25 bp effective half-width floor, hard
   override minimum 18.75 bp, hold ending at the 15 bp trigger.
   14,376 checks, 571 refusals, 0 failures.
4. **WP5** (`2f033f3`): a **real, minor code defect**, not a stale
   script. `complete()` leaked a `KeyError 'user_pubkey'` on a
   partial recording that the tails had made reachable; it now
   refuses typed, by name, before anything runs or burns, with a new
   unit regression (prototype 1,265 to 1,266 tests by collection).
   Grid: 5,288 checks, 237 refusals, 0 failures. The integrator's
   judgement, recorded rather than hidden: this falsified no counted
   v1.0 claim -- no slice counted "a partial recording refuses typed
   in `complete()` on the tails", the full grids were expressly
   outside DECISIONS 53's condition and unclaimed, and the counted
   tail behaviour was right -- so **37/37 stands**, beside 40.8% of
   the full vision, NOT a product. A real defect fixed and named is
   still a real defect; that is why the version is 0.11.1.

The mechanism the reds exposed matters more than any one of them: a
dispatch-only grid does not follow a decision if nobody dispatches
it, and three of the four were exactly that. Since everything
measured in seconds or a few minutes, `properties.yml` now runs on
push to main as well as on demand, and `fund_l1` is no longer
dispatch-only (section 2); no coverage was cut and the timeouts stay
ceilings.

**What is claimed from this, and only this:** the fund rehearsal
24/24 and fourteen full grids green, hosted, at `c642cb9`, with the
times above; the four corrected grids green locally at the counts
above. That hosted re-run then landed the same day: the push of
0.11.1 (`af356ab`) ran all three workflows green -- properties run
50319708746, 18/18 grids, the four corrected ones included; CI run
50319708680, 4/4; regtest run 50319708656, 16/16, the fund job now
on push and green in two minutes. So the hosted green is claimed
for that head, from those runs, and for no later head in advance.
Property verification over a grid is still not a formal proof and
not an independent audit, regtest still proves transaction shapes
and nothing about live fees, peers, liquidity or a peg, and green
workflows move no ruler: 37/37 of the laboratory, beside 40.8%,
NOT a product.

Since C6 the tails landed (303 CETs a tier, 5,501 cohort buckets), so
every cohort-touching suite is slower than its C6 line and the debug
numbers especially so; that is measured per setup above. Hosted
runtimes are the dated job durations in this section, never an
invented number; the timeouts in section 2 stay ceilings with room.

## 4. What CI does not cover, exactly

- **Debug-profile Rust tests and a debug WP5 binary** (section 2).
  The regtest example builds are the scripts' own profiles, debug
  included; the cargo test suite in debug is a local run.
- **Signet.** Track D has real calendar time, a faucet and an
  operator in it (`MANUAL.md` section 4.6). No hosted job touches a
  live network, a faucet, or anyone's coins.
- **The dry-run ledger procedure** (runbook section 4) as a human
  following the manual, and from-zero acceptance itself: CI is a
  clean machine running commands, not a reader. C6 stays a human
  (or hidden-client) exercise.
- **Studies and councils** -- `scripts/*_study.py`, the council and
  ABM scripts, `check_signet_env.py`, the liveness harness. They
  produce dated numbers for documents; re-running them per push
  would prove determinism at best, and several read live or dated
  inputs. Not in CI, on purpose.
- **Release-signature verification** of the node tarball (hash pin
  only, section 2), and any supply-chain claim beyond the committed
  `Cargo.lock` and the pinned toolchain versions.
- **Other platforms.** One hosted Linux image. The code is
  standard-library Python and edition-2021 Rust, and no Windows or
  macOS run is claimed.
- **Everything a test cannot prove**: independent operators, live
  liquidity, a real gap, real stability or a peg, external audit.
  Green CI moves no ruler by itself; it is the evidence half of C7
  remainder 1, and the gate closes only when its other remainders do.

## 5. Reading a run as evidence

A run counts for the exact head it checked out, and only for the
jobs that finished. Quote it as: workflow, head SHA, job, the count
and skip count the log printed, exit verdict. `unittest` prints
`Ran N tests` and `OK` or `OK (skipped=K)` -- a skip is never a pass,
and with the WP5 gate on there should be no WP5 skip at all. A
cancelled or timed-out job is no evidence, not a failure of the code
and not a pass. On demand:

```bash
gh workflow run ci.yml
gh workflow run regtest.yml
gh workflow run properties.yml
gh run list --limit 10
```
