# SFD prototype — what is in this directory, and how to check it

[Português brasileiro](README.pt-BR.md) · [Manual](../MANUAL.md) ·
[Operator runbook](runbook.md) · [v1.0 ruler](../V1_RULER.md) ·
[Gates C7/C8](../GATES_C7_C8.md)

This directory holds the working prototype of SFD, the Satoshi Forex
DEX: bilateral, non-fungible Taproot DLC vaults for USD, EUR and BRL,
the oracles that attest their prices, and an emulated engine and
market around them. It is a laboratory, **NOT a product** — adoption
zero, no live liquidity, no token, real stability/peg unproven, and
mainnet or real money only on the author's new express decision.
Offline, regtest and Signet test coins only. **Never send funds to any
address claiming to be SATX.**

This edition replaces one whose substance was dated 2026-12-10 (a
faucet blocker that no longer blocks, old counts, an old layout).
The dated history it carried is not lost: it lives in
[`../DECISIONS.md`](../DECISIONS.md), [`../PHASE1_PLAN.md`](../PHASE1_PLAN.md),
[`WP1_ENVIRONMENT.md`](WP1_ENVIRONMENT.md) and the git history. This
file describes the tree as it stands, and says plainly which commands
were re-run for this edition and which were not.

Status, on the two rulers that are always reported together
(2026-12-18, [`../V1_RULER.md`](../V1_RULER.md) governs):
**37/37 v1.0 slices closed = 100%**
(DECISIONS 53 condition met: the first hosted push was unrunnable and
C7 reopened at 36/37; the corrected push at `17d4fe4` was green in
both workflows), beside
**40.8% of the full Phases 0–5 vision**. Design version 0.11.1
(2026-12-18: the hosted dispatches measured the fund 24/24 and the
full property grids, four reds fixed including one real minor WP5
defect, both workflows on push now, prototype 1,266 tests by
collection; `../docs/ci-and-verification.md` section 3. 0.11.x on
purpose -- 1.0.0 reserved for independent operators, WP6 observed,
and real liquidity). The
named limits that remain are in
[`../GATES_C7_C8.md`](../GATES_C7_C8.md), not dropped here.

## Start here

If you are new, read [`../MANUAL.md`](../MANUAL.md) first: it explains
the design in plain language, with worked numbers, and its tracks tell
you what you need for each level of checking. This file is the map of
the code. The operator procedure — preflight, the Signet run, the
dry-run ledger, the full test suite in order — is
[`runbook.md`](runbook.md), and is pointed to rather than duplicated,
so the two can never drift apart.

Working-directory rule, learned from a real defect: `scripts/...`
paths and all Python test discovery run **from the repository root**;
`cli.py`, `wp5.py` and `preflight.py` run **from `prototype/`**.

## The three settlement paths, precisely

Do not mix these up; their evidence is different, and no number from
one path is evidence for another.

1. **Per-vault, single oracle.** One signed announcement per vault,
   a fresh nonce per vault, **303 CETs** pre-signed before funding:
   the 301-step grid over [0.5x, 2.0x] of `P0` at 2x (the 1.5x class
   reaches [P0/3, 2.0x]), plus two tail outcomes (DECISIONS 37) —
   step **301** below the floor pays the whole vault to the user,
   step **302** above the cap pays exactly the cap split — plus a
   timelocked refund for oracle silence. USD and EUR vaults were
   funded and settled on **Signet** under one oracle round on
   2026-12-15, both CETs confirmed in block **335268**; that run
   predates the tails. Both tails are **regtest-confirmed** on this
   path (19/19 checks, `regtest/rehearse_tail_cets.py`), with
   consensus itself refusing the floor/cap secret on the tail.
2. **Per-vault, threshold tiers.** The same 303 CETs a tier under two
   FROST group keys (normal 5-of-7, stress 6-of-7). Actual DKG shares
   completed both tier CETs on regtest, consensus rejecting the
   cross-tier secret — **one process held the operators, so
   independence is not proved**. Both threshold tails spent in both
   tiers on regtest, **49/49** (`regtest/rehearse_threshold_tail_cets.py`,
   actual DKG shares, mocktime).
3. **Cohort.** One announcement per (currency, daily maturity), with
   no vault id: the tiers attest which global 50 bp geometric bucket
   the settlement price fell into, and every vault pre-signs the
   **whole table, 5,501 buckets a tier** (DECISIONS 38) — its band
   at the bucket representatives, below the floor the whole total to
   the user, above the cap the cap split, the same clamp as the
   per-vault tails. Cohort band and cushion CETs were spent in
   regtest from threshold shares (26/26 checks, DECISIONS 36), and
   the whole-table tails since spent in regtest **47/47**
   (`regtest/rehearse_cohort_tails.py`: lower, upper, both floor
   boundaries, full tables; only those buckets, one process, USD).

A tail is a capped split, not a peg. Below the floor the whole vault
is still worth less than face, the insurance fund in the model is
finite, and **the fund has an L1 carrier only inside a closed insured
cohort epoch** (DECISIONS 43, regtest 24/24; between uninsured strangers
one is proved impossible, as are a global cap and a compulsory fee). The refund
is the exit for oracle silence, not a settlement.

Rolls, per path: on the single-oracle path the attested CET can be
settled alone if a co-signature is refused, and driver and keeper
rolls are closed on regtest; on the threshold and cohort paths the
tier CETs carry `lock_time = maturity` (stress) or +3,600 s (normal),
so an early ±30% roll is **cooperative only**. Unilateral early
settlement (DECISIONS 41) is built at the oracle/transaction layers
and regtest-proved on the threshold path (11/11), since wired with
sessions/encoding, keeper and padding and the cohort checkpoint spent
15/15 (DECISIONS 44); per-operator transport is built in local emulation
(46: separate processes, durable burn, board-first reveal), grid v2 early
settlement regtest-spent 12/12 (47); DKG batches and a fallback proposer
over those processes are not. A roll from a tail is refused by name everywhere:
the actual price is unknown, only the boundary, so the tail settles
and a successor opens on fresh terms. The WP6 Signet roll maturing
**2026-12-22** is a dated observation, not a result.

## Layout

```text
prototype/
  sfd-vault/        Rust crate (edition 2021): the L1 transaction layer
    src/terms.rs    VaultTerms, currencies, 2x / 1.5x classes
    src/cet.rs      CET grid and tail payouts, integer satoshis
    src/tx.rs       Taproot DLC transactions: funding, 303 CETs, refund,
                    rolls, two-party MuSig2 setup, secret-free verifiers
    src/cohort.rs   cohort bucket table (0..=5500) and whole-table plan
    src/cohort_tx.rs cohort pre-signing, encoding, receiving gates
    src/keys.rs  src/adaptor.rs  src/oracle_set.rs
    src/bin/wp5_setup.rs   the WP5 setup binary the Python driver calls
    examples/       regtest_cet.rs, cohort_tail_bench.rs
  oracle/           oracle rounds and attestation (Python, stdlib only)
                    single-oracle TWAP rounds with halt rules, DLC
                    announcement/attestation, BRL leg, threshold/FROST
                    shares, DKG, cohort attestation and transport,
                    recorded rounds in runs/; see oracle/README.md
  cli.py lifecycle.py chainview.py
                    dry-run mint/settle/roll ledger (hash-chained,
                    re-derived on replay) and corroborated read-only
                    chain view. Broadcasts nothing; --broadcast refused
  wp5.py preflight.py
                    Signet acceptance driver (plan, setup, funding and
                    CET confirmation gates, roll, cohort pinning) and
                    the read-only preflight gate
  *.py              the emulated engine and market, one process, ledger
                    numbers: engine, AMM and bound AMM, router,
                    insurance and claim policies, forwards, auto-roll
                    and keeper, fee market, cap ladder, funding curve,
                    economics wiring, cohort driver, and their policies
  regtest/          local consensus rehearsals and their documents:
                    WP5/WP6, tail CETs, cohort CET, threshold CET,
                    SATBRL, keeper, driver roll, fee market
  tests/  oracle/tests/   the prototype and oracle suites
  runbook.md        operator procedure, EN/PT-BR; section 6 is the suite
  WP1_ENVIRONMENT.md reference environment record (tool versions, wallets)
```

Emulation says emulation: the engine, AMM, router, insurance and
forwards move no coins and prove no liquidity, peg or solvency. The
threshold and cohort operators are logical operators in one physical
process. Regtest is real consensus rules on a chain only you are
running, with free coins and a clock you can move.

## Commands, and what was actually re-run for this edition

Re-run and confirmed on 2026-12-17 against tree `8036f00`, from the
repository root unless stated. A count is a collection, not a pass,
and counts move as slices close — `check_docs_sync.py` is the
mechanism that keeps declared counts honest.

```bash
python3 simulate.py                    # exit 0; laboratory banner first, OK verdict last
python3 simulate.py --help             # exit 0; real help, unknown arguments exit non-zero
python3 scripts/audit_currency_math.py # 167 checks passed, 0 failed
python3 scripts/check_docs_sync.py     # 114 checks passed, 0 failed
(cd prototype && python3 cli.py --help)       # mint, pin-oracle, status, cross-check,
                                              # chain-status, chain-utxos, chain-tx, settle, roll
(cd prototype && python3 wp5.py --help)       # plan, setup, funding/CET/refund/roll gates,
                                              # pin-cohort, verify-cohort-setup, status, ...
(cd prototype && python3 preflight.py --help) # read-only; --offline skips the public-API check
```

Test counts collected by discovery on that tree, not run in full for
this edition: **1,128** prototype (`prototype/tests`), **507** oracle
(`prototype/oracle/tests`), **98** root (`tests`), and **142** Rust
`#[test]` functions counted in source. [`../GATES_C7_C8.md`](../GATES_C7_C8.md)
section 3 states exactly which suites ran complete on which head —
including that the complete prototype and oracle suites and the
regtest rehearsals have **not** been re-run complete on the merged
tail tree. Do not read this file as claiming otherwise.

The full suite, in order, is [`runbook.md`](runbook.md) section 6 —
run it from there, because order matters: `cargo test --offline`
alone does **not** leave `target/debug/wp5_setup` in a clean tree
(from-zero acceptance, [`../ACCEPTANCE_C6.md`](../ACCEPTANCE_C6.md),
proved it), so the explicit
`(cd prototype && cargo build --offline --bin wp5_setup)` line and
`SFD_REQUIRE_WP5_BIN=1` are not optional. Practical warnings, all of
which really happened:

- Give the suite a roomy `TMPDIR` on a real disk, outside a small
  tmpfs: a 512 MB `/tmp` filled and failed the WP5 round trips with a
  real `No space left on device`. That is an environment limit, not a
  pass and not a code verdict.
- Cohort-heavy suites belong in **release**: a debug cohort setup is
  about 293 CPU-seconds against about 38.5 in release (DECISIONS 38).
  Whole-table pre-signing stores 759,340 bytes a vault; that measured
  price is part of the design record, not a surprise to discover.
- The first cargo build needs the crates in `Cargo.lock` already in
  your local cargo cache or network access to fetch them; `--offline`
  afterwards proves no further network is used. Python is standard
  library only — if a step seems to ask you to install a Python
  package, stop and re-read.
- A skip is never a pass, a discovery count is not a run, and a
  broadcast is not a confirmation.

Regtest rehearsals live in `regtest/`, each with its own document and
limits — read the document before running the script. They need
`bitcoind`/`bitcoin-cli` on `PATH` and a throwaway local chain; none
of them touches Signet, mainnet or real funds.

## Numbers you can check

Every figure comes from code in this tree, never from a document
copying another document. The Rust layer uses integer satoshis;
`../simulate.py` is the whitepaper arithmetic on illustrative rates,
and the root `tests/` re-derive its numbers independently, from
published literals, without importing it.

The per-vault tails, on the README's own example (US$ 10,000 face,
`P0` US$ 90,000, 11,111,111 sats a side at 2x, before fund and fees;
DECISIONS 37): at −50.1% tail 301 pays 22,222,222 sats, 99.80% of
face, where the refund used to pay 49.90%; at −60% it pays the same
22,222,222 sats = US$ 8,000 = 80% of face, where the refund paid
40%; at +100.1% tail 302 pays the cap split 5,555,556 / 16,666,666.
On the US$ 100 prototype vault in regtest, 301 confirmed as one
222,022-sat output after the 200-sat fee and 302 as 55,556 / 166,466.
Cohort numbers are emulation numbers: 5,501 buckets a tier, the cap
split 55,556 / 166,666 sats on the 2x prototype (55,556 / 277,777 at
1.5x), every bucket settling and conserving, no one-bucket jump
reaching 1% of the total (DECISIONS 38); four tail/boundary buckets
are chain evidence (47/47 above), the rest library regression.

## Honest limits of this directory

Summarised; the authorities are [`../V1_RULER.md`](../V1_RULER.md)
(limits, with triggers) and [`../GATES_C7_C8.md`](../GATES_C7_C8.md)
(open gate remainders — not post-v1.0 limits, and not relabelled to
close a percentage):

- Early-settlement transport runs separate local processes (DECISIONS 46),
  but provisioning is not the DKG ceremony: the 84-a-day digit-nonce batches
  and a fallback proposer are not driven over them, the chunked fund-setup
  protocol is priced, not built, and the autoroll successor is named, not
  executed. No operator is independent.
- The closed insured cohort epoch fund exists (DECISIONS 43, regtest
  24/24) with the Rust v2 fee output and drivers (48, 18/18, one normal-tier
  draw chain-spent, the whole normal table not re-signed; 84 sats of dust at
  WP5 scale), but the roll transaction carries no v2 fee output, and between
  uninsured strangers a carrier, global cap and compulsory fee are
  proved impossible.
- Grid v2 (DECISIONS 39) is wired and versioned: legacy linear v1
  worst 50.4/83.0 bp, constant-ratio v2 worst 23.2/30.0 bp, both
  swept every US$ 1 on the wired code; the deviation stays bilateral,
  the deductible gap-only. V2 early settlement is wired on the
  price-zone edge (docs/early-v2-edge-council.md: the outcome set
  is the selector's image of the trigger prices, one outcome
  priced 6.02 bp of P0 inside the line, declared), and both v2
  settlements are regtest-spent 12/12 (early step 73 at the line,
  1.5x maturity step 1 near the floor).
- Router quote v2 admits 302 flat at the cap and refuses 301 by name
  (DECISIONS 42); the exit-only 301 route is built, the fresh-mint leg
  refused with numbers (49: 28,614-sat cliff, first-come ledger draw). WP5
  tail pre-checks, the 301 fee rule and the 86,400 s refund floor closed
  in DECISIONS 40.
- One oracle on Signet; threshold and cohort operators in one
  process; no independent operators, real network, commercial feed,
  green hosted CI yet (workflows exist, no hosted run recorded), independent audit or formal proof. Property grids and
  adversarial passes are evidence, not an audit.
- Fungible SATX, omnibus vaults, rollup mint/redeem, live liquidity,
  adoption and a real peg are post-v1.0 limits. Nothing here is a step
  towards deploying real funds.

No secrets in the tree, ever: oracle keys, nonce secrets, wallet
files and registries live outside the repo. If a step fails for you,
that is a first-class defect — report it as
[`../MANUAL.md`](../MANUAL.md) section 11 describes, instead of
assuming you made a mistake.

Design, motor and simulations on the closed ruler in
[`../V1_RULER.md`](../V1_RULER.md), **NOT a product** — adoption zero,
no live liquidity, real stability/peg unproven, mainnet only on the
author's new express decision.
