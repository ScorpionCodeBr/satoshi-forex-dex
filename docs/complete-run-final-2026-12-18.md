# Complete suites on the final head — 2026-12-18, head `8f54a14`

The complete documented suites, run on the head that integrates the
final corrections (H1–H5 and the rest of the stitch recorded in
`GATES_C7_C8.md`, DECISIONS 50/51/52). The earlier green run at
`d79223f` does not prove this head, so nothing below is carried over
from it: every number here was measured in this run, on this tree.

**Design, motor and simulations, NOT a product** — adoption zero, no
live liquidity, real stability/peg unproven, mainnet only on the
owner's new express decision. A green suite says the laboratory code
does what its tests say; it proves nothing about a peg, liquidity,
solvency, payment, independent operators, or a live network.

## What ran, exactly

Head `8f54a143c8565344219e038b271fc416a34cfaab`, clean tree,
`prototype/target/` absent before the run (so the Rust stage includes
a from-scratch release compile), repository root as the working
directory throughout:

```bash
export TMPDIR="$HOME/sfd-tmp-hard20"   # on disk, not the 512 MB tmpfs
export CARGO_BUILD_JOBS=2
python3 -u scripts/verify.py --jobs 2
python3 -m unittest prototype.regtest.test_rehearse_cohort_tails -v
```

`scripts/verify.py` is the canonical complete run of
`docs/ci-and-verification.md` / MANUAL track B in one command, with
its gates intact: Rust `cargo test --offline --release`, the release
`wp5_setup` binary installed (named in its output, never silent) at
the `target/debug/wp5_setup` path the WP5 driver hardcodes, the three
Python suites file-parallel with `SFD_REQUIRE_WP5_BIN=1` on every
file (a missing or stale binary is a loud failure, not a skip), then
`simulate.py`, the currency audit and docs-sync. Skips are counted
and printed by name; there were none to print. The regtest-offline
locks are not a `verify.py` stage, so they ran as their own documented
command right after.

Jobs were held to 2 (and cargo build jobs to 2) because the machine is
shared: load average 9.75/6.43/6.58 at the start, 2.83/7.02/7.27 at
the end, about 1 GiB of memory available at the start. The times
below are therefore wall times under heavy shared load, recorded so
the run is checkable — they are not a performance claim about the
code or about a quiet machine.

Toolchain, as printed by the run: Python 3.12.3, cargo 1.100.1,
rustc 1.100.1. Started 2026-12-18T04:23:49Z, ended
2026-12-18T05:25:52Z. Offline throughout (`cargo --offline`; the
crate cache was already present); no network, no real funds, no node.

## Results

| Stage | Count | Failed | Skipped | Wall time | Exit |
|---|---|---|---|---|---|
| Rust release (`cargo test --offline --release`) | 165 passed (164 + 1 + 0 doc) | 0 | 0 ignored | 959.7 s cargo test; 987.0 s stage incl. 27.3 s `wp5_setup` release build | 0 |
| Prototype (`prototype/tests`, 74 files, `SFD_REQUIRE_WP5_BIN=1`) | 1,265 tests | 0 files | 0 | 1,227.5 s | 0 |
| Oracle (`prototype/oracle/tests`, 40 files) | 538 tests | 0 files | 0 | 1,486.7 s | 0 |
| Root (`tests`, 10 files) | 113 tests | 0 files | 0 | 7.7 s | 0 |
| `simulate.py` | arithmetic checks passed | — | — | 0.7 s | 0 |
| Currency audit (`scripts/audit_currency_math.py`) | 167 checks passed | 0 | — | 0.2 s | 0 |
| Docs-sync (`scripts/check_docs_sync.py`) | 133 checks passed | 0 | — | 5.7 s | 0 |
| Regtest-offline (`prototype.regtest.test_rehearse_cohort_tails`) | 6 tests, OK | 0 | 0 | 4.802 s tests (5 s wall) | 0 |

`verify.py` verdict, verbatim: `verify: rust=PASS, prototype=PASS,
oracle=PASS, root=PASS, docs=PASS -- total 3715.5s`, exit 0. The
regtest-offline command exited 0 separately.

Counts match the collection counts declared at this head in
`GATES_C7_C8.md` (1,265 prototype / 538 oracle / 113 root / 6
regtest-offline / 165 Rust `#[test]`, docs-sync 133) — now as runs,
not only as collection. Zero skips anywhere, and no
`expectedFailure` marker remains in the suites (the only occurrences
of the word are comments in `prototype/tests/test_final_adversarial.py`
recording that the markers were retired), so no pass above is a
renamed known defect.

Slowest files, as printed (shared load, see above): prototype
`test_cohort_wp5_setup.py` 731 s, `test_fund_fee_wiring.py` 242 s,
`test_cohort_driver_transport.py` 142 s; oracle
`test_tier_operator_reshare.py` 472 s, `test_cohort_operator.py`
373 s, `test_tier_operator.py` 354 s; root's slowest files 3 s each.
The Rust test binary itself reported `164 passed; 0 failed;
0 ignored; finished in 688.92s`, the remainder of its 959.7 s being
the from-scratch release compile.

`simulate.py` printed its own boundary and it stands: "OK: arithmetic
checks passed (emulation only; no peg, liquidity, solvency or payment
proved)."

## What this run does not cover, named

- **No regtest node rehearsal.** The 6 regtest-offline tests are the
  offline arithmetic locks for `rehearse_cohort_tails.py` — no
  `bitcoind`, no consensus, no spent transaction in this run. The
  rehearsals of `docs/ci-and-verification.md` section 1 (including
  the full fund rehearsal re-run the gates still list as evidence
  ahead) were not run here.
- **No hosted CI.** This is a local run on a shared machine; no
  hosted run exists, and this record does not substitute for one.
- **No Signet anything**, and the WP6 Signet roll maturing 2026-12-22
  remains a dated observation, not a gate.
- **Release profile only for Rust**, as `verify.py` declares: same
  sources, same lockfile, only the optimization level differs from a
  debug build; debug-profile evidence is not claimed here.
- **File-parallel Python** (one unittest discovery process per test
  file, 2 at a time): no test skipped, reordered inside its file, or
  given a weaker gate, but cross-file ordering effects a single serial
  discovery might expose are not what this run exercised.
- The 18 full property grids (`scripts/verify_*_properties.py`) ran
  only as the unit suites wrap them at reduced grids; the full
  deterministic grids were not run here.
- C7/C8 status is not decided by this document: it supplies the
  complete-run evidence on this head and changes no ruler, no
  percentage and no version. The closing council still owns those.

After this record was written, docs-sync (133/133) and the root suite
(113, OK) were re-run on the tree containing it, so the record itself
breaks no surface check.
