# Gates C7 and C8 — hidden clients and final adversarial pass (2026-12-17)

[Português](GATES_C7_C8.pt-BR.md)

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
