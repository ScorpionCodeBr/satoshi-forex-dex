# Complete local run, 2026-12-18, head `d79223f`

The complete documented suite, actually run, on the exact head
`d79223f11714c9252fc2ef162ecdafa8baec4963` (branch `hard18-suites`,
tree clean before this record was added). Commands are the canonical
ones from `docs/ci-and-verification.md`, executed through
`scripts/verify.py` exactly as that document and the script's own
header describe, plus the regtest-offline locks, which `verify.py`
does not include. **Design, motor and simulations, NOT a product** --
a green complete run is evidence that the laboratory code does what
its tests say on this machine, and nothing about adoption (zero),
live liquidity, real stability or a peg (unproven), or mainnet,
which stays behind the owner's new express decision. It moves no
ruler by itself: 35/37 stands, and the gate that wants this run
closes only when its other remainders do.

## Environment and labelled deviations

- Shared machine, other fronts running throughout (load average
  7.53 at start, 3.41-6.14 during the resumed stages), 4 CPUs.
  Timings below are what this loaded machine took, not benchmarks.
- Python 3.12.3, cargo 1.100.1, rustc 1.100.1 -- the reference
  toolchain of `docs/ci-and-verification.md`.
- `--jobs 2` (not the CPU count), `CARGO_BUILD_JOBS=2`,
  `RUST_TEST_THREADS=2`: parallelism with judgement on a shared,
  memory-tight machine. No test removed, reordered inside its file,
  or given a weaker gate; only how many files run at once changed.
- Roomy `TMPDIR` on disk, not the 512 MB tmpfs `/tmp` that filled on
  2026-12-17.
- **Release profile, and the release `wp5_setup` binary installed at
  `prototype/target/debug/wp5_setup`** -- the `verify.py` / hosted-CI
  arrangement, named in the output, never silent. Same sources, same
  lockfile, fresh mtime, so `SFD_REQUIRE_WP5_BIN=1` (set by
  `verify.py` for every Python test file) was exercised at full
  strength; only the optimization level differs from a local debug
  build. **Debug-profile Rust tests and a debug WP5 binary were not
  run here**, exactly as `docs/ci-and-verification.md` section 4
  says of CI.
- Cargo `--offline` throughout; no network, no node, no real funds.

## The interruption, declared

The first attempt started 2026-12-18T03:04:52Z and the host rebooted
under it: the Rust stage had already finished PASS, the prototype
stage was killed mid-run by SIGTERM (uptime read 1 minute when
checked at 03:36Z). A killed stage is no evidence, so nothing from
that partial prototype run is quoted. The run resumed at
2026-12-18T03:36:49Z on the same head, with the same release
`wp5_setup` binary the Rust stage had built and gated (still fresh
against the sources), each remaining stage invoked separately so a
second reboot could lose at most one stage. Every number below is
from a stage that ran to its own exit code.

## Results, stage by stage

| Suite | Command (via `verify.py` unless noted) | Count | Failed | Skipped | Time |
|---|---|---|---|---|---|
| Rust, complete, release | `cargo test --offline --release` in `prototype/` | **163 passed** (162 + 1 + 0 doc) | 0 | 0 ignored | 1,180.0 s cargo (harness 665.30 s + 0.01 s), stage 1,212.0 s incl. 32.0 s `wp5_setup` build |
| Prototype | 72 files, file-parallel, `SFD_REQUIRE_WP5_BIN=1` | **1,237 tests** | 0 files | **0** | 1,230.7 s |
| Oracle | 40 files, file-parallel | **535 tests** | 0 files | **0** | 1,478.4 s |
| Root | 10 files, file-parallel | **111 tests** | 0 files | **0** | 10.4 s |
| `simulate.py` | `python3 simulate.py` | exit 0 | -- | -- | 0.9 s |
| Currency audit | `python3 scripts/audit_currency_math.py` | **167 checks passed** | 0 | -- | 0.3 s |
| Docs-sync | `python3 scripts/check_docs_sync.py` | **133 checks passed** | 0 | -- | 7.2 s |
| Regtest-offline | `python3 -m unittest prototype.regtest.test_rehearse_cohort_tails -v` | **6 tests, OK** | 0 | **0** | 7.212 s |

Every stage exit code 0. **No skip anywhere**: with the WP5 binary
gate on there was no WP5 skip, and no other file skipped either --
`verify.py` prints skips by file name when they exist, and printed
none. Counts match the declared counts on this head exactly
(1,237 / 535 / 111 / 6 / 163 Rust `#[test]`, docs-sync 133), so the
declared numbers are now run numbers, not only collection numbers.

Verbatim verdict lines:

```
[rust] jobs=2
  cargo test --release: 1180.0s
    test result: ok. 162 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 665.30s
    test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.01s
    test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s
  wp5_setup release binary installed at the driver's debug path (32.0s build)
[rust] PASS in 1212.0s
[prototype] jobs=2
  72 files, 1237 tests, 0 skipped, 0 files failed; slowest: test_cohort_wp5_setup.py 781s, test_fund_fee_wiring.py 256s, test_wp5.py 145s
[prototype] PASS in 1230.7s
[oracle] jobs=2
  40 files, 535 tests, 0 skipped, 0 files failed; slowest: test_cohort_operator.py 718s, test_tier_operator_reshare.py 262s, test_tier_operator.py 245s
[oracle] PASS in 1478.4s
[root] jobs=2
  10 files, 111 tests, 0 skipped, 0 files failed; slowest: test_simulate_output_independent.py 4s, test_gate_surface_claims.py 3s, test_docs_sync_version_and_feed_config.py 3s
[root] PASS in 10.4s
[docs] jobs=2
  simulate.py: exit 0, 0.9s -- OK: arithmetic checks passed (emulation only; no peg, liquidity, solvency or payment proved).
  audit_currency_math: exit 0, 0.3s -- audit_currency_math: 167 checks passed, 0 failed
  check_docs_sync: exit 0, 7.2s -- check_docs_sync: 133 checks passed, 0 failed
[docs] PASS in 8.4s
Ran 6 tests in 7.212s
OK
```

The six regtest-offline tests, named: the independent plan is the
production plan; legs cover both tails, both boundaries, both tiers;
pinned legs are exact rows and shapes; the fee shape conserves and
never pays dust; the dust leg is the one effective fee above agreed;
the control neighbour is the same row, a different message.

No failure, no flaky test, nothing to reproduce or re-run isolated,
and no product code was touched by this front. The slowest files are
the cohort ones, as the arithmetic in `docs/ci-and-verification.md`
predicts (full CET grids, release binary, shared machine).

## What this run is not

- **Not the regtest rehearsals.** The sixteen rehearsals need a node
  and are their own front; only the six offline arithmetic locks ran
  here. Local consensus shapes are not re-proven by this document.
- **Not hosted CI.** One local Linux machine, warm crate cache, no
  clean runner. No hosted run is claimed.
- **Not the full property grids.** The 18
  `scripts/verify_*_properties.py` scripts at full grids are
  dispatch-only territory; the unit suites wrap them at reduced
  grids, and that reduced form is what ran.
- **Not debug profile** (above), not Signet, not from-zero
  acceptance, not an independent audit, and not evidence about
  anything a test cannot prove: independent operators, live
  liquidity, a real gap, real stability or a peg.

The docs-sync line above is the run before this record was added to
the tree; the record itself changes no declared count.
