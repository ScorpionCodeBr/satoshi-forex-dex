# The v2 early-settlement edge — council (2026-12-17, cycle 3)

Offline, labelled emulation and regtest only; no real funds,
mainnet or token. Design, motor and simulations — not a product.
Numbers are asserted in `prototype/tests/test_early_v2.py` and
`sfd-vault/src/early_settle.rs`; consensus in
`prototype/regtest/rehearse_grid_v2.py` (12/12).

## The edge, exactly

The ±30% trigger has always been judged on the observed price
(`lifecycle.roll_due`, the hourly TWAP close), and on v1 nobody
had to notice: both classes' trigger representatives sit exactly
on 0.7/1.3 of P0, so "steps at or past the line" and "steps a
trigger price selects" are one set. Grid v2 separates them at
exactly **one edge of four**:

| edge | selector at the line | representative | representative edge |
|---|---|---|---|
| 2x down | **73** | 700,602 ppm (6.02 bp of P0 inside) | 72 (697,372) |
| 2x up | 207 | 1,301,342 ppm | 207 |
| 1.5x down | 124 | 698,903 ppm | 124 |
| 1.5x up | 228 | 1,300,720 ppm | 228 |

Step 73's selector interval is (698,987, 702,224.5] ppm: 1,013 ppm
of it is trigger prices, 2,224.5 ppm in band. Every grid has
intervals crossing the line — v1 step 40's reaches 7,025 bps —
so interval spill is not the question; only the representative
sitting inside is new, and only here.

## Criteria, fixed before counting

E1 no hole: every trigger price names an announced outcome.
E2 holder deviation inside the declared v2 tolerance (23.2 bp of
face at 2x, 30.0 at 1.5x), no systematic unpriced transfer.
E3 one split a price: the early CET is the maturity CET of that
price, so timing is never an option on the split. E4 no new rows,
trust or message shapes. E5 any in-band-priced outcome declared,
bounded, and provably false to attest without a trigger close.
E6 legacy v1 bit for bit.

## Every option counted

- **A representative zone, refuse the rest — rejected, E1.**
  Trigger prices in (698,987, 700,000] ppm (10.13 bp of P0 wide)
  name nothing. An hourly close at exactly −30% that rebounds
  never settles early at all: the cooperative roll is due, the
  unilateral exit has a hole precisely where a refusing
  counterparty matters.
- **A′ representative zone, clamp to 72 — rejected, E2+E3.** At
  0.7x P0 the clamp pays the holder **+37.7 bp of face** past the
  nearest split (tolerance 23.2), systematically, at the
  provider's expense, and the same price settles two ways
  depending on when it is attested.
- **C move the trigger to the midpoint (698,987 ppm) — rejected,
  E1 in substance.** The printed ±30% becomes −30.1013% on one
  side of one class, `roll_due` and the early event disagree by
  10.13 bp of P0, and the dead zone A leaves is renamed, not
  closed.
- **D a special CET at exactly 700,000 ppm — rejected, E3+E4.**
  A row no maturity grid carries, a new outcome id and label in
  both languages, to save 8.6 bp of face at one price; the same
  price still settles two ways by timing.
- **B price zone — adopted.** The outcome set is the selector's
  image of the trigger prices: 73/207 (2x, **170 outcomes** with
  tails, 14 fewer CETs than v1), 124/228 (1.5x, **200**, 4 more).
  No hole, deviation at the line **−8.6 bp of face**, worst
  early-zone deviation the grid's own 23.2/30.0, the maturity row
  itself, no new shape. Declared cost, E5: one outcome in the
  whole system is priced 6.02 bp of P0 inside the line. Honestly
  it is attestable only on a close at or past the line, so a
  reveal without one is provably false against the signed rounds
  — the same detectability every trigger reveal carries — and
  the marginal power over step 72, which a colluding threshold
  already holds, is a split *closer* to fair at the line, not a
  larger one. Six colluding operators can already attest the
  tail; B grants no new maximum.

Edges are P0-stable: the smallest midpoint-to-line gap is 996 ppm
(1.5x down), past one cent of rounding for any P0 over about
1,004 cents and growing; exhaustive below that, every P0 past
100 cents keeps the extreme trigger cents inside the set. A P0 so
small the cents collapse fails closed by name, as v1 already did.

## Wired

Python: the v2 early announcement adds exactly one signed field,
`grid` — the maturity tiers' own descriptor (version plus pinned
table hash), exact-dict matched; absence is the legacy v1 event
byte for byte, and a v1, swapped-class, swapped-table or hybrid
descriptor refuses. The outcome message needs no new domain: the
vault id binds the version (0x02 tag) and the price label is the
v2 label. First passage, the keeper's row gate and the selector
all read the announced version. Rust: `early_trigger_edges` /
`is_trigger_step` per class and version, the v2 plan built and
gated like v1, no refusal left.

The roll shift closed with it. The Rust roll builder and the WP5
plan judged the trigger by the row's bps label, so step 73 (7,006
bps) rolled early only from step 72 down — the trigger moved
about 10 bp of price fail-closed, and a vault settled early at
the line was unrollable until maturity. Row-only consumers now
judge the step set, the early event's own zone; on v1 the two
readings agree step for step. Declared: step 73 rolls early, and
honestly it is only ever settled on a trigger close or at
maturity, when a roll is due anyway.

Cohort, confirmed not assumed: buckets carry no per-vault grid.
The checkpoint announcement has no vault and no grid field, the
plan reads the pinned absolute bucket table, and its
representative test stays — a vault-agnostic nonce cannot judge
an observed price against a trigger it cannot see, and its
half-bucket fuzz was already declared. The per-vault event can
judge the price, so it must.

## Spent in consensus (12/12)

`rehearse_grid_v2.py`, real DKG shares, bitcoind the verifier:
the 2x early CET at step 73 itself — close at exactly 0.7x P0,
whole 170-outcome plan gated, non-final before its locktime, its
reveal refused by consensus on step 72, confirmed about seven
days before maturity at 158,594 / 63,428 (63,628 minus fee) —
and the 1.5x maturity stress CET at step 1 near the floor, both
303-CET tier grids gated, non-final before maturity, reveal
refused on step 2, confirmed 331,349 / 1,784, a split no v1 row
carries (v1 step 1: 327,869). One process holds the shares;
two-party sessions are library-tested, not re-spent; chosen price
path, mocktime.

Remainder, exact: per-operator transport and board polling (as
before), the living-docs stitch and any DECISIONS entry are the
integrator's, adoption zero, no live oracle or liquidity, real
peg unproven.
