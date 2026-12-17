# C6 — from-zero acceptance, manual only (2026-12-17)

[Português brasileiro](ACCEPTANCE_C6.pt-BR.md) · [Manual](MANUAL.md) ·
[v1.0 ruler](V1_RULER.md)

Slice C6 executed as written: a clean clone, only `README.md` /
`MANUAL.md` (and the runbook sections the manual points to), tracks
in the manual's order, commands copied as written. Real defects were
found, fixed with regressions, and re-verified. This report is the
evidence; it claims nothing about a peg, liquidity, adoption or
mainnet. Design, motor and simulations — not a product.

## Tree and environment

- Tested commit: `4b92ccc` (= `origin/main` at start; clean tree,
  Rust `target/` and `__pycache__` removed first, so the cargo build
  was genuinely clean). Fixes land on top of it.
- Linux x86_64, shared machine (other work was running; durations
  are measured, not benchmarks). Python 3.12.3, cargo/rustc 1.100.1,
  Bitcoin Core v32.1.0 — exactly the manual's reference versions.
- `cargo`/`bitcoind` were installed but not on the default `PATH`;
  the manual requires them on `PATH` for tracks B/C, so that is an
  environment step, not a defect. Cargo cache was warm, so
  `--offline` worked; the manual already says a cold cache needs one
  fetch. `TMPDIR` pointed at a roomy disk, as the manual orders.

## What ran, with real numbers

| Track | Command (as documented) | Result |
|---|---|---|
| A | `python3 simulate.py` | exit 0, 2 s |
| A | `python3 scripts/check_docs_sync.py` | exit 0, 106 checks, 0 failed (before C6 regressions) |
| A | `python3 -m unittest discover -s tests` | 93 tests, OK, 5.7 s |
| B | `python3 scripts/audit_currency_math.py` | 167 checks passed, 0 failed |
| B | `(cd prototype && cargo test --offline)` | exit 0, 665 s clean build; 130 + 1 tests passed, 0 failed |
| B | `SFD_REQUIRE_WP5_BIN=1 python3 -m unittest discover -s prototype/tests` | **FAILED as documented: 1,096 tests, 1 failure, 24 skipped, 431 s** — defect 1 below |
| B | `python3 -m unittest discover -s prototype/oracle/tests` | 483 tests, OK, 712 s |
| B | root tests + docs-sync again | 93 OK; 106/106 |
| B fix | `(cd prototype && cargo build --offline --bin wp5_setup)` then the WP5 module with the gate on | build exit 0 (5 s); **38 tests OK, 263 s, 0 skipped** — the 24 round trips and the gate all ran |
| C | `python3 prototype/regtest/rehearse_wp5.py` | exit 0, 122 s, **all 49 checks passed** (wrong-step secret rejected by consensus, refund 119,900/119,900, top-up roll 342,856, withdrawal 54,986, floor 222,022) — local regtest consensus, free coins, movable clock |
| 4.5 | dry-run ledger per runbook section 4 | **not runnable as written** — defect 2; fixed replay verified: EUR 240,588 sats/side, USD 224,165 sats/side, both settled CET step 103 (user net 236,796 / 220,633 sats), cross-check 0 bps within 50 |

Honest arithmetic on the prototype suite: 1,096 documented-run tests
with 1 gate failure + 24 skips, then the 38-test WP5 module green
with 0 skips after the build fix. The full 1,096 were not re-run as
one block after the doc fix (the other 1,071 had just passed
unchanged; no code they cover changed). The integrator's full-suite
run is the final block evidence.

## Defects found and fixed

1. **The documented suite failed its own gate (critical for a new
   reader).** Manual and runbook claimed the cargo test line "also
   builds" `wp5_setup`. In a clean tree it does not leave
   `target/debug/wp5_setup`, so the next line failed loudly (the gate
   did its job) and 24 round trips skipped. Fix: explicit
   `(cd prototype && cargo build --offline --bin wp5_setup)` line in
   both manuals and both runbooks; docs-sync regression requires it
   in all four (8 new checks failed before the fixes, 114/114 pass
   after).
2. **Dry-run ledger had no runnable example.** Placeholders only; a
   recorded round is refused as stale without `--now` (measured:
   "twap_end is 225226s old"); `cross-check` refuses without one USD
   **and** one EUR closed vault (the documented EUR-only sequence
   fails it); settle-then-roll on one vault and an undue roll are
   refused, unstated. Fix: runbook section 4.1, a labelled historical
   replay from rounds already in the tree, test-only public keys,
   measured numbers, roll refusal explained. Locked by docs-sync.
3. **Stale status in the manual diagram:** "driver-level roll open"
   after A8/A13 closed on regtest. Fixed EN/PT-BR, regression-locked.
4. **Stale regtest script output:** "WP5/WP6 on Signet still need
   faucet coins" after WP5 ran on Signet 2026-12-15. Fixed to name
   block 335268 and the 2026-12-22 dated observation.
5. **No time budget:** track B took ~33 minutes measured on a shared
   machine; the manual only said "a while". Measured durations added.

No motor defect was found: every suite that ran passed at full
strength, no assertion was weakened, and the refusals above are
correct code with undocumented edges.

## Not executed, and why

- **Track D (Signet operator):** not repeated. It needs faucet test
  coins, corroborated public APIs and calendar time (the WP6 roll
  matures 2026-12-22); repeating it is an operator procedure, and
  the manual itself says so. C6 does not claim it.
- **Sibling regtest rehearsals** (SATBRL, keeper, threshold,
  fee-market): the manual presents them as optional reading with
  their own documents, not as track C steps; not run here.
- **Cold cargo cache / other platforms:** cache was warm; only the
  reference Linux environment is claimed, as in the manual.
- **Clone step itself:** the copy was already at `origin/main`;
  `git clone` from the public URL was not re-executed.

## Verdict

**C6 closes**: tracks A, B (after the fixed build line), C and the
dry-run ledger (after the fixed replay) were executed from a clean
tree following only the manual, defects fixed with regressions and
re-verified, non-executed parts named above. **C4 can close with
it**, since its ruler line said C6 alone remained. Percentage totals
are deliberately left to the integrator; this slice changes only the
C4/C6 lines. The honest label stands: design/motor/simulations on
the closed ruler, NOT a product — adoption zero, no live liquidity,
real stability/peg unproven, mainnet only on the author's new
express decision.
