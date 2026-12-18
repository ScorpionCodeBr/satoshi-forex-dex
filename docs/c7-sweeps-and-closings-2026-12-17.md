# C7 remainder 4 — sweeps and closings, with the residue declared

2026-12-17 · Gate C7, remainder 4 of `GATES_C7_C8.md` ("named open,
not fixed here") · Design, motor and simulations, NOT a product —
adoption zero, no live liquidity, real stability/peg unproven,
mainnet only on the owner's new express decision. Offline, regtest
and labelled emulation only; no real money anywhere below.

Seven items were named. Four close with proof, one closes as far as
code can take it and declares an exact residue, and two are assessed
with numbers instead of being faked shut. A funding-parameter
divergence found along the way is recorded at the end, undecided on
purpose.

## 1. Real company/venue names — swept, residue declared exactly

The sweep covered the whole tracked tree (295 files) against a list
of about 190 exchange, venue, price-provider, explorer, AMM,
stablecoin, rollup-candidate, bank and infrastructure names, plus
every `http(s)://` host in the tree. Names are not reproduced in this
record; categories and counts are.

**Genericized: 379 occurrences in 17 files**, plus the venue-B
contexts and internal identifiers that followed them (a consumer-FX
variable family in `simulate.py`, a staking-candidate variable, the
rollup reference in `spec/params.json` and both runbooks, and the
three docs-sync needles that used to *require* the rollup company's
name — they now pin the decision reference, DECISIONS section 1).
By category: explorers 158, venues 48, Brazilian venues 28,
AMM designs 29, consumer FX service 27, faucets 23, rate aggregators
23, staking candidate 17, infrastructure 10, competitors 9,
commercial FX feeds 4, rollup 2, banks 1. Files: both PHASE1_PLANs
(94 each), `prototype/WP1_ENVIRONMENT.md` (44), `simulate.py` (51),
both runbooks (14 each), `ROADMAP.md` (13), the oracle README and
RUNBOOK (11, 13), the 2026-12-09 adversarial review (8), both
decision-history documents, both manifestos, `SECURITY.md`,
`CONTRIBUTING.md`, `prototype/amm.py`. The vocabulary is one mapping
everywhere — venue A–I, explorer A–C, faucet A/B — so a reader can
still tell that the venue that timed out on 2026-12-14 is the same
venue named in the runbook, without the repository naming a company.

**Endpoints are now configurable, defaults deliberately real.**
`SFD_ORACLE_URL_<KEY>` and `SFD_ORACLE_CANDLE_URL_<VENUE>`
(`prototype/oracle/oracle.py`), `SFD_BRL_FEED_URL_<VENUE>`
(`btc_brl_feed.py`), and `SFD_CHAINVIEW_ENDPOINTS="label=https://…"`
(`prototype/chainview.py`, malformed or duplicate sets refuse loudly
instead of silently corroborating against the defaults). Proven by
`tests/test_docs_sync_version_and_feed_config.py`.

**The residue, exactly, and why each part stays:**

| Residue | Count | Where | Why it stays |
|---|---|---|---|
| Signed-wire venue labels (lowercase) | about 470 | `oracle.py` (36), 5 recorded signed rounds (40), test fixtures and property scripts that must speak the wire format | The labels are inside the signed v1 round format. The five recorded rounds verify against the known-label sets; renaming the labels makes that evidence fail verification, and editing the records falsifies signed artifacts. A rename is a signed-format version change (v2 labels + a legacy verifier), a design decision, not a sweep. |
| Brazilian venue labels/names | 47 | `btc_brl_feed.py` and its test | Same wire-label logic for the BRL leg's source lists, plus the dated live-verification record in the header (which book stopped existing, and when, is evidence). |
| Explorer domains | 90 | `chainview.py` (19), its tests, preflight, `check_signet_env.py` | The defaults are the real public Signet explorers the documented WP6 roll reads. A placeholder default breaks working tooling to satisfy a naming convention; the environment override above is the honest version of the fix. |
| Venue names in code comments | 11 | `oracle.py`, `btc_brl_feed.py` | Comments explaining wire labels that stay (above); generic prose over real labels would be incoherent. |
| Bank fee-schedule citations | 27 | `simulate.py` | Dated, sourced inputs to the savings tables (which bank, which margin, which day). Removing the source makes the number unverifiable — the opposite of this project's evidence rule. |
| Documents owned by parallel fronts | whitepaper EN/PT-BR 21 AMM/competitor + 20 bank + 9 feed + 4 venue + 2 rollup each; ARCHITECTURE 5; DECISIONS 10; the 2026-12-17 audit 2; `prototype/README.md` 3 | not edited here | The whitepaper/architecture rewrite front already genericized the rollup target; the rest is listed for the integrator with these counts. DECISIONS is the one place the decided rollup target is named on purpose. |
| Platform and open-source protocol names | the code host, the Bitcoin node software, the explorer API shape, the wallet merkle-proof format | throughout | Not companies being endorsed: where the repository lives, what consensus implementation the regtest runs, and wire formats. Removing them removes meaning. |
| The word for a block's first transaction | hundreds | chain view, tests, plans | A Bitcoin protocol term that happens to share a name with a venue. Not a company mention; the sweep disambiguated it by context. |

Verdict: the prose sweep is closed; the wire labels and operational
defaults are a declared residue with a named reopening path (a
signed-format v2), not an oversight. Whether the convention should
override signed evidence and working defaults is the owner's call,
and this record is what that call needs.

## 2. Docs-sync checks the version string — closed

`scripts/check_docs_sync.py` now carries `version_checks()`: the
"Current design version" line of `CHANGELOG.md` is canonical, and
the top changelog entry (EN and PT-BR), the PT-BR current-version
line, both READMEs, the Rust crate `Cargo.toml` and the `Cargo.lock`
entry must each equal it exactly — equality of the declared surface,
not "contains", because changelogs legitimately contain every older
version. The manifesto's own dated version and archived snapshots
stay unchecked on purpose. 8 new checks; docs-sync went from 114 to
**123 checks, 0 failed** (the rollup needles also changed shape).
`tests/test_docs_sync_version_and_feed_config.py` mutates each
surface one at a time in a temporary copy and shows every divergence
caught, plus the missing-canonical-line case failing cleanly. This
is the check whose absence let five crate bumps be missed before
0.10.0.

## 3. Rust toolchain pinned — closed

`rust-toolchain.toml` at the repository root pins **1.100.1**, the
toolchain the reference environment actually runs
(`rustc 1.100.1 (20ddd0171 2026-11-25)`,
`cargo 1.100.1 (3acc79c0c 2026-11-05)`, the same install
`prototype/WP1_ENVIRONMENT.md` records) and the one every recorded
Rust result was measured with. Edition 2021, committed `Cargo.lock`.
Bumping the pin is a deliberate commit that re-runs the full release
suite. Honest note: on a machine where 1.100.1 is installed only as
"stable", rustup will fetch the named toolchain once; in CI it is
simply the toolchain that gets installed.

## 4. The A15 regtest record — closed, by re-running it

The original 26/26 output was not in the repository, only its count.
The rehearsal (`prototype/regtest/rehearse_cohort_cet.py`) was run
again on the post-tail head `8036f00`, in release, and **all 26
checks passed** (exit 0, 1,544 s wall under contention): the 1.5x
cushion bucket 3000 confirmed paying 316,760 / 16,373 sats after
the 200-sat fee, the EUR 2x bucket 3150 paying 149,907 / 89,893,
consensus refusing the non-final normal CETs and the
neighbour-bucket secret. Stronger than the missing record: this run
pre-signs the full 5,501-bucket grids the original predated. No
tail bucket was spent (3000/3150 are in-band) — that C8 remainder
stands. Complete verbatim output and method:
`docs/a15-regtest-record-2026-12-17.md`.

## 5. Verification cost — reduced where code can, declared where it cannot

`scripts/verify.py` is the one command, local or CI:
`python3 scripts/verify.py [--jobs N] [--only rust,prototype,oracle,root,docs]`.
It removes both multipliers the clients measured without removing a
test: Rust in **release** (a debug cohort setup is about 293
CPU-seconds against 38.5 in release, DECISIONS 38 — 7.6x), the
release `wp5_setup` installed, named in the output, at the debug
path the driver hardcodes so Python cohort grids run optimized too,
and the three Python suites **file-parallel** with
`SFD_REQUIRE_WP5_BIN=1` still on, skips counted and named per file,
failures reported with their own output, timings per stage.

Measured on the shared reference machine, under contention from
parallel fronts (wall clock, so read the ratio, not the absolute):
the root suite through this script took **61.1 s at `--jobs 1` and
15.5 s at `--jobs 4`** (8 files, 103 tests, 0 skipped, same
verdict) -- 3.9x on the one suite measured both ways this round.
The full-suite before number is C6's (665 + 431 + 263 + 717 s
serial debug, about 35 minutes before docs); a full after number
was **not** measured in this round, because the machine was running
several cohort pre-signings at once and a wall clock taken then
would be a contention measurement dressed as a result. The first
uncontended or CI run of `scripts/verify.py` prints its own stage
timings; that is the number to record, and this paragraph says so
instead of inventing one. Suite shapes: 62 prototype test files,
37 oracle, 8 root.

What code cannot remove, with numbers: the cohort pre-signing itself
(5,501 buckets a tier, about 38.5 CPU-seconds a vault in release,
759,340 bytes stored) is the decided design's measured price, not
test overhead; the slowest single test files bound the parallel wall
clock; and a clean release build of the crate on the shared reference
machine took 6m18s wall (1m25s user) under contention. Hosted CI is
a parallel front; this script is what it should call.

## 6. `tx.rs`, English-only documents, acronym density — assessed

**`tx.rs` is 14,056 lines, and 7,617 of them (54%) are its own
tests** (`#[cfg(test)]` from line 6,439; 82 of the crate's 142
`#[test]` functions). Production is 6,438 lines with 129 top-level
items, beside `cohort_tx.rs` (2,460), `cohort.rs` (1,276),
`oracle_set.rs` (951), `cet.rs` (927), `terms.rs` (880),
`adaptor.rs` (771). Not refactored in this round, deliberately: it
is the consensus-facing transaction layer, three parallel fronts are
touching settlement paths, and a file split with no behavior change
is exactly the kind of large diff that hides one. The cheap, safe
first cut when someone does it: move the test module to `tx/tests.rs`
(54% of the file, zero production change, the suite itself is the
proof), then split production by the seams that already exist
(terms/encoding, funding, CET/refund, roll, gates). Until then this
is a defensible limit, not a defect: nothing measured says the file
is wrong, only that it is long.

**English-only root documents: eight named, three closed here.**
`SECURITY.pt-BR.md`, `CONTRIBUTING.pt-BR.md` and `RISKS.pt-BR.md` now
exist (the three short ones, 2.7–4.5 KB). The exact remainder:

| Document | Lines | Bytes | Note |
|---|---|---|---|
| `DECISIONS.md` | 3,898 | 198,725 | The decision record; translating it creates a second source of truth that must never drift — a governance choice, not typing. |
| `ROADMAP.md` | 751 | 43,516 | Feasible; needs the same dated-update discipline as the EN text. |
| `ADVERSARIAL_AUDIT_2026-12-17.md` | 704 | 49,134 | A dated audit artifact; translation is a courtesy copy, the EN text stays the record. |
| `ARCHITECTURE.md` | 199 | 9,124 | Being rewritten by a parallel front; translate the new text, not this one. |
| `ADVERSARIAL_REVIEW_2026-12-09.md` | 169 | 32,038 | Dated review artifact, same note as the audit. |

**Acronym density on the README's first screen:** the first 80 lines
carry DLC, CET, HP (x2), BULL2, SATX (x3), L1 (x2), WP5, WP6, A15,
B10 — twelve undefined terms before a hurried reader reaches the
status table's end. The README is the integrator's surface; proposed
text, to sit right after the laboratory paragraph:

> **The short glossary.** A **vault** is bitcoin locked by two keys —
> yours and a hedge provider's (**HP**, the party taking the other
> side). A **DLC** (discreet log contract) is the Bitcoin construction
> that pays the vault out by a price an oracle attests, without the
> oracle ever holding funds. A **CET** (contract execution
> transaction) is one pre-signed payout, one per price step. **SATX**
> is the unit that should be worth one unit of currency X; **BULL2**
> is the leveraged other side. **L1** is Bitcoin itself. **WP**, **A**,
> **B** and **C** numbers are work packages and ruler slices in
> `V1_RULER.md` — bookkeeping, safe to skip on a first read.

## 7. Found along the way: the funding parameters disagree in three places

Recorded, not decided here — parameters are a council matter.

- `spec/params.json` (sourced to the whitepaper section 7) and
  `RISKS.md` R4 still carry the old stability fee: **1–8% a year,
  default 3%** (`stability_min/max/default_bps_per_year` 100/800/300;
  R4: "stability fee rises to 8% APY automatically").
- DECISIONS 21–22 replaced it: a kinked funding curve, 3% up to 80%
  utilisation, linear to a **hard cap of 12%** at 100%, mint pausing
  past it; DECISIONS 34 wired that curve in its own journaled
  `funding_accrual` shape.
- The insurance governance rate is separately capped at **800 bp** in
  code and replay, deliberately never widened to 1,200 (DECISIONS
  34: 985 bp still refuses on the governance path, tested) — so
  "800" in the tree now means two different things, one of them
  superseded.

Docs-sync currently *requires* the old 1–8%/3% needle in both
whitepapers, so the checker itself holds the stale parameter in
place until the council text and the needle move together. The fix is
one coordinated commit (params.json, RISKS EN/PT-BR, whitepaper
section 7, the docs-sync needle), after the council confirms the
12% curve is the only current parameter and says what happens to the
1% floor.
