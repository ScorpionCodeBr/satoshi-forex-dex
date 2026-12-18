# Regtest rehearsals re-run at the merged head, 2026-12-18

Final-evidence re-run of the regtest matrix at one exact head, instead of
assembling verdicts recorded on parallel fronts at earlier bases.

- Head: `d79223f11714c9252fc2ef162ecdafa8baec4963` (hard17 cycle-3
  integration stitch), checked at the start of every batch; no code was
  edited for this re-run.
- Environment: Python 3.12.3, Bitcoin Core v32.1.0 (regtest, mocktime,
  test keys, free coins), rustc 1.100.1. Shared 4-core machine; rehearsals
  ran strictly sequentially, and 1-minute load at script starts ranged
  from 0.74 to 19.47, so wall times below measure this loaded machine,
  not the scripts' intrinsic cost.
- Build, exactly as `.github/workflows/regtest.yml` prescribes, offline
  and locked: debug `regtest_cet` example (3m24s), release `regtest_cet`,
  `early_cet`, `grid_v2_cet` examples and `wp5_setup` (6m59s), with the
  release `wp5_setup` installed at `prototype/target/debug/wp5_setup`,
  the one path the scripts gate on — the same labelled profile deviation
  CI documents; only the optimization level differs. A roomy `TMPDIR`
  outside the small tmpfs was used, as the runbook warns.
- Invocation: the documented one, `python3 prototype/regtest/<script>`
  from the repository root, exit code and elapsed wall time recorded per
  script. A check count below is the script's own printed verdict.

## Result: 15 of 16 completed, all green; 1 not completed

No failure was observed in any completed rehearsal. The one rehearsal
not run to completion is named last, with the exact point it reached;
it is not counted as a pass.

### Prioritized: the new and tail rehearsals (all 8 green)

| Script | Verdict printed by the script | Exit | Wall |
| --- | --- | --- | --- |
| `rehearse_grid_v2.py` | 12/12 checks passed (regtest, mocktime, test keys only) | 0 | 146 s |
| `rehearse_early_settlement.py` | 11/11 checks passed (regtest, mocktime, test keys only) | 0 | 125 s |
| `rehearse_cohort_early.py` | 15/15 checks passed (regtest, mocktime, test keys only) | 0 | 334 s |
| `rehearse_insured_funding.py` | 18/18 checks passed | 0 | 180 s |
| `rehearse_tail_cets.py` | All 19/19 checks passed | 0 | 150 s |
| `rehearse_threshold_tail_cets.py` | All 49/49 checks passed | 0 | 419 s |
| `rehearse_cohort_tails.py` | All 47/47 checks passed in 1400 s | 0 | 1403 s |
| `rehearse_wp5.py` | All 49 checks passed | 0 | 432 s |

One interruption, told plainly: the machine restarted mid-run during the
first attempt at `rehearse_threshold_tail_cets.py` (started
03:30:48 UTC; its log ends mid-script with only PASS lines, no verdict).
That attempt is discarded as evidence. The script was re-run from scratch
after the restart (03:36:45 UTC) and the 49/49 above is that clean,
complete run.

### The fund rehearsal, run whole at this head

`rehearse_fund_l1.py` — **24/24 checks passed, exit 0, 623 s**
(04:14:30–04:24:53 UTC), including the whole 3,071-bucket draw table
pre-signed and secret-free recomputed in pure Python.

This re-run was necessary, not decorative: the earlier 24/24 came from
the front at `18cc952`, and the code it exercises did change between
there and this head. `prototype/fund_l1.py` gained a comment correction
and the new `insured_vault_id` function (which the rehearsal does not
call), but transitive imports changed substantively —
`prototype/oracle/dlc.py`, `prototype/lifecycle.py` and
`prototype/insurance.py` together differ by 305 insertions and
73 deletions. So the old verdict did not transfer by diff; the 24/24
above is measured at `d79223f` itself.

### The rest of the matrix (6 more green)

| Script | Verdict printed by the script | Exit | Wall |
| --- | --- | --- | --- |
| `probe_truc_p2a.py` | All TRUC/P2A probe verdicts match the recorded decision (no numeric count printed) | 0 | 99 s |
| `rehearse_fee_market.py` | All fee-market rehearsal verdicts hold (no numeric count printed) | 0 | 147 s |
| `rehearse_keeper.py` | All 34 checks passed | 0 | 197 s |
| `rehearse_satbrl.py` | All 23 checks passed | 0 | 255 s |
| `rehearse_threshold_cet.py` | All 21 checks passed | 0 | 557 s |
| `rehearse_driver_roll.py` | All 33 checks passed | 0 | 222 s |

### Not completed: `rehearse_cohort_cet.py`

Started 04:49:37 UTC at load 16.68 and stopped by the operator at about
05:14:38 UTC, roughly 25 minutes in, to keep this evidence round inside
a shared machine's budget. It had printed 13 PASS lines and no failure —
both independent 5,501-CET plans, Rust `cohort-info` equality, both
cohort announcements and funding UTXOs on chain, below-threshold refusals,
per-tier/per-bucket aggregate verification and the wire-reveal gate — and
was still inside the first of its four `cohort-cet-external` calls
(`usd 1.5x normal`, 5m05s of CPU at 05:14:26 UTC). Those calls pre-sign
both full 5,501-bucket tier grids per call through the script's own
**debug** `cargo run` (about 293 CPU-seconds a setup, DECISIONS 38), so
four calls under this load meant well over another hour of wall time for
the one rehearsal that is neither new nor a tail case. Its verdict at
this head is therefore **unmeasured**, not green and not red; earlier
records of it stand at their own bases, and hosted CI runs it per head
on its own runner. Nothing in the 13 checks it did print suggests a
defect, and that sentence is an observation, not a pass.

## What this proves, and what it does not

At `d79223f`, fifteen of the sixteen matrix rehearsals — every new
cycle rehearsal, every tail rehearsal, the whole fund table and WP5 —
spend their transaction shapes under real Bitcoin Core 32.1.0 regtest
consensus, with the refusals (neighbour-bucket, cross-tier,
below-threshold, non-final, theft, double-draw) refused by consensus
itself where each script claims that. Regtest is a chain only this
machine was running, with a movable clock, synthetic prices and test
keys, and in the threshold/cohort scripts one process held the
operators. Nothing here proves operator independence, live fees or fee
markets beyond the emulated rehearsal, peers, transport liveness,
liquidity, Signet behavior, or a peg. The 2026-12-22 Signet roll stays a
dated observation. Laboratory code only: no mainnet, no real funds.
