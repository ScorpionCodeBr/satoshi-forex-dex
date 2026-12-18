# C7 hidden rigorous clients — 2026-12-18, head `d79223f`

Three personas, executed as users, each graded. State throughout:
**35/37 v1.0 slices = 94.6%, beside 40.8% of the full vision;
design, motor and simulations, NOT a product** — adoption zero, no
live liquidity, real stability/peg unproven, mainnet only on the
author's new express decision. Heavy complete suites were a separate
front and were not re-run here; collection, surface and targeted runs
were. This report fixes nothing; it grades.

| Persona | Grade | Previous C7 |
|---|---:|---|
| Manual-only | **7.0/10** | no graded report reached integration |
| Rigorous technician | **7.8/10** | 7.5/10 |
| Hurried user | **7.0/10** | 6/10 |

No blocking defect was found on the executed surface. Two major
truthfulness defects were: the versioning rule is currently violated
in the open, and `simulate.py` still cites whitepaper sections that
the rewrite renumbered (technician, below). Neither moves the ruler.

## 1. Manual-only — 7.0/10

Only `MANUAL.md`/`README.md` (and the runbook section the manual
itself sends the reader to), no code reading.

What worked, executed: Track A end to end — `python3 simulate.py`
exit 0 in 2.9 s with a laboratory banner first and an `OK:` verdict
last; `scripts/check_docs_sync.py` 133 checks, 0 failed (12.8 s);
root tests 111 OK (23 s). The dry-run ledger replay (runbook 4.1,
reached from manual 4.5) ran as written: pin, EUR mint 240,588
sats/side, USD mint 224,165 sats/side, status, both settlements at
CET step 103, cross-check deviation 0 bps within 50 — exactly the
measured values the runbook promises. Refusals are good: duplicate
mint refused by name, unknown vault refused, `--broadcast` refused
with the reason, re-pin idempotent. A reader who follows the manual
does run the laboratory and is never told it is a product. That is
why this is a 7 and not lower.

Flaws:

- **Major — the manual does not contain its own ledger procedure.**
  Section 4.5 defers to runbook section 4, whose first block is the
  unrunnable operator shape (placeholders `<attested BTC/EUR cents>`,
  `<66 hex>`); the runnable replay is 4.1, after it. A manual-only
  reader must discover, mid-runbook, that the first thing shown
  cannot be run. Put the replay first, or inline it.
- **Major — no expected output for the first command.** `simulate.py`
  prints 682 lines across 30 sections; the manual says it "prints
  the whitepaper arithmetic … and exits 0" but gives no anchor (last
  line, section count, what to ignore). The reader cannot tell a
  correct run from a merely long one except by scrolling to the end.
- **Minor — manual-copy steps.** The replay requires copying two
  64-hex `vault_id`s out of JSON by hand; the default mint size
  (10,000 cents = 100 units) is never stated, so 240,588 sats/side
  arrives unexplained; `--now 1797313668` is an unexplained epoch.
- **Minor — a typo'd ledger path succeeds silently.** `status` on a
  nonexistent ledger exits 0 with an empty vault set — for an
  operator tool, a wrong path should not look like an empty book.
- **Minor — the replay leaves untracked `prototype/ledger/`** and
  `.gitignore` does not cover it; the manual elsewhere warns, rightly,
  never to commit ledger/key material.
- **Minor — time claims disagree.** Track A is "the ten-minute check"
  in 4.2 and "under a minute" in 4.3; measured here about 40 seconds
  total. Harmless, but this tree is pedantic about numbers.
- **Minor — scale.** 822 lines / about 7,400 words, POSIX-only, native
  Windows explicitly untested; Track B is honestly hours. The tracks
  table saves the reader, but "manual" still means an afternoon of
  reading before Track B/C.

Improved since the ungraded previous pass: tails and cohort are now
covered (6.4–6.6, with the cliff history), the replay exists and
works, prerequisites and proof boundaries are explicit, common
errors are real ones. The grade is held down by deferral and volume,
not by breakage.

## 2. Rigorous technician — 7.8/10 (was 7.5)

Verified: collection exact — **1,237 prototype / 535 oracle / 111
root / 163 Rust `#[test]`**, docs-sync 133/133, currency audit
167/167, **0 broken relative links** in any Markdown, no secrets,
private keys, seed material or personal data found in the sweep;
venue API hostnames remain in feed code (functional endpoints, still
residue against the no-company-names convention, already named in
the gate record). Economic numbers re-derived independently: the
README US$ 10,000 table to the sat (11,111,111/side; 15,873,016 at
-30%; 22,222,222 = US$ 8,000 at -60%), manual 6.1/6.2 (103,256 and
54,986 sats), 35/37 = 94.59%, vision 40.83% from the printed weights,
and "a 5% fund covers only to about -51.5%" — correct, because the
BTC-denominated fund falls with the gap (the README does not say so;
one clause would stop a reader computing -52.5% and distrusting it).
CI matrix really lists sixteen scripts (fifteen rehearsals plus one
probe — "sixteen rehearsals" is a small overstatement). No
"guaranteed/trustless/always get face" overclaim survives outside
explicit negations.

Flaws:

- **Major — the versioning rule is violated, in the open.**
  `CHANGELOG.md` says "never a different design under the same
  version; minor for a decided design change", yet design **0.10.0**
  still heads a tree that has since taken DECISIONS 39-49: grid v2,
  early settlement and per-operator transport, the fund carrier and
  Rust fee output, router v2 and the exit-only 301. The 0.10.0 entry
  itself now states things false of this tree ("threshold
  library-tested only", "No cohort tail CET spent in regtest",
  counts 1,128/507). A reader citing "0.10.0" cannot know which
  design they mean. This is exactly the defect class C7 exists to
  catch, and docs-sync still checks no version string.
- **Major — `simulate.py` cites the pre-rewrite whitepaper.** Its
  output sends swaps to "WHITEPAPER.md section 4.2" (now the
  threshold oracle), the forward to 4.4 (now the trust model), costs
  to section 6, and concludes "All rows match WHITEPAPER.md sections
  3.3, 4.2, 4.4, 6 and 7" — no longer true as cited. Worse, the cost
  block still prints "Saving, AMM vs bank: US$ 545.00" against a bank
  cost that includes 3.5% IOF, while the rewritten whitepaper says
  swapping on-chain would not remove tax duties. The banner labels
  it a model; the arithmetic still implies a tax saving nobody
  established. 133 docs-sync checks did not catch either.
- **Minor — stale manual row, both languages.** MANUAL section 9:
  "closed cohort fund: regtest 24/24, Rust fee output and transport
  open" — the Rust v2 fee output is built (DECISIONS 48, 18/18) and
  early transport is built in emulation (46); README, whitepaper and
  architecture say so. One row contradicts three documents.
- **Minor — Portuguese DECISIONS index header is stale:** it declares
  "4,240 lines, sections 1-45" above a table that now indexes 46-49
  of a 4,387-line record. The rows are right; the header a careful
  reader trusts first is not.
- **Known, not new, still gating:** no hosted CI run, no complete
  heavy run recorded on this head (separate fronts), `tx.rs` at
  14,258 lines, signed-format name residue, DECISIONS in Portuguese
  as index only.

Improved since 7.5: whitepaper and architecture rewritten and
consistent with the tails/cohort/fund, prototype README current,
manual current bar one row, workflows in tree, counts and links
still exact under much more code. Not 8+: a project this careful
cannot leave its own version rule and its first script's citations
wrong.

## 3. Hurried user — 7.0/10 (was 6)

First screen, measured: vision in two lines, "a laboratory, not that
product" immediately, a short glossary, and **Run it in 30 seconds**
at about line 25 — previously the first command sat at 84.3% of the
README. The command works; the banner says no token, no funds,
nothing guaranteed before any number. Time to verdict: 2.9 s of
compute, but the verdict is line 682 of 682.

Flaws:

- **Major — 682 lines to say OK.** Thirty sections, most of them
  later-currency designs and council arithmetic (haircut allocation,
  claim cadence) a first reader never asked for; no `--short`, no
  summary at the top. The hurried user scrolls, or assumes the wall
  of text is the product.
- **Major — the status wall.** "Cycles 2-3" is one 258-word paragraph
  of 301/302, DKG, escrow, dust and 28,614 sats, placed before "How
  it works". Accurate, and unreadable at speed; the glossary defines
  DLC/CET/HP but not DKG, TWAP, CPFP, AMM, bp or tail numbers, which
  the diagram and that paragraph use freely.
- **Minor — "30 seconds"** is clone-dependent and POSIX-only; a
  native-Windows reader learns only that they are untested.
- **Minor — two rulers, three percentages and a design version** in
  the first screenful is honest and still a lot; one plain sentence
  ("the laboratory is nearly closed; the vision is not") exists, but
  after the table.

Improved since 6: quickstart at the top, glossary, banner and
verdict, real `--help`, "Guaranteed" gone, tail told plainly with
dollars. Held at 7 by output volume and the status paragraph.

## What would raise each grade

Manual-only: replay first and inline, expected last line, ledger in
`.gitignore`, missing-ledger refusal. Technician: bump the design
version with a dated entry covering DECISIONS 39-49, fix
`simulate.py` citations and the IOF saving line, correct the manual
row and PT index header, teach docs-sync version and citation checks.
Hurried: `simulate.py --short` (or verdict-first), move the cycles
paragraph below "How it works", extend the glossary by six terms.

None of this closes C7 by itself, and nothing here is a product:
35/37 = 94.6% beside 40.8%, adoption zero, no live liquidity, real
stability/peg unproven.
