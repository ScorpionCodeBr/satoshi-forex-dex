# Grid deviation vs the fund deductible — council (C8 remainder 4, 2026-12-17)

[Português](grid-deductible-council.pt-BR.md)

Offline, labelled emulation and declared scenarios only; no real
funds, mainnet or token. Numbers: `scripts/council_grid_deductible.py`
(P0 90,000, face 10,000, wired code swept every US$ 1; candidates in
emulation). Regression: `tests/test_grid_deductible_council.py`.

## The category error first

The 50 bp deductible (`insurance.GAP_DEDUCTIBLE_BPS`,
`gap_obligation_sats`) acts **only below the floor**, where tail 301
pays the whole vault and no grid CET is chosen at all. The grid
deviation occurs **only in band**, where the nearest CET settles and
the fund is never invoked: it is a bilateral transfer between holder
and hedge provider, positive or negative by where the price falls
between steps. DECISIONS 19's phrase that the deductible "absorbs grid
noise" was therefore wrong in mechanism, not just in size — no
deductible, of any size, absorbs in-band noise. That phrase is
superseded by DECISIONS 39; the 50 bp first-loss rule itself stands.

## Criteria, fixed before counting

K1 the mechanism acts where the loss occurs. K2 worst in-band holder
deviation at most 50 bp of face, both classes. K3 no systematic
unpriced transfer (signed mean near zero, or payer and bp/year priced
against funding). K4 no new trust or L1 carrier (the fund has none,
DECISIONS 35, C8 remainder 3). K5 CET count and setup cost not
materially up, exact conservation, a deterministic integer table a
second language can pin. K6 legacy vaults keep their own grid,
versioned.

## Measured (wired, every US$ 1)

| class | worst | mean | mean abs | loss-only/settlement | roll band [0.7,1.3]P0 worst |
|---|---|---|---|---|---|
| 2x | **-50.4 bp** (p1 45,221, step 1) | -0.43 | 11.56 | 5.99 bp | 35.7 bp |
| 1.5x | **+83.0 bp** (p1 30,249, step 0) | -0.00 | 14.93 | 7.47 bp | 39.7 bp |

The 2x exact-interval worst is 50.0 bp; the wired 50.4 is its legacy
double bps rounding shifting the selection edge — a v2 selector must
decide on the pinned table's exact midpoints. A linear grid's
relative step grows as price falls, so the worst sits at the floor,
exactly where a holder can least afford it.

## Every option counted, who pays

- **A per-class deductible (51/84 bp) and B deductible = measured +
  cap — rejected, K1.** At -70% (1.5x) an 84 bp deductible moves
  125,926 sats from holder haircut accounting to holder first loss
  (owed 37,037,038 = collateral 33,333,333 + deductible 311,111 +
  fund 555,555 + haircut 2,837,039; at 50 bp, 185,185 and 2,962,965):
  the holder pays more in the crash, the fund is spared only if the
  shortfall would otherwise reach it, and the in-band 83.0 bp is
  unchanged to the basis point.
- **C finer linear — rejected, K5.** At most 50 bp needs 501 grid
  CETs at 1.5x (+200, +66% pre-signing and announcement per vault,
  every week) and still puts its worst at the floor.
- **D declared tolerance only — adopted as the interim, not the
  fix.** Until v2 is wired, the honest surface is: in-band settlement
  tolerance 50.4 bp (2x) / 83.0 bp (1.5x), bilateral, the fund does
  not cover it. Alone it fails K2.
- **F holder-favourable rounding — rejected, K3.** A systematic
  +25.8/+28.7 bp per settlement to the holder, paid by the provider:
  about 1,342/1,492 bp/year at 52 weekly settlements against a
  240 bp/year provider funding share (80% of 300 bp). No provider
  signs that; pricing it into funding would multiply the stated rate.
- **G fund reimburses in-band losses — rejected, K3+K4.** The holder
  keeps the gains, so it is a one-way option: loss-only 6.40/7.11 bp
  per settlement in the roll band, about 333/370 bp/year weekly,
  against 60 bp/year of fund funding share (20% of 300) — and the fund
  has no L1 carrier to pay with. (Uniform-price scenarios; at par the
  same order holds, since the step at par is about 50 bp of face.)
- **E constant-ratio (geometric) grid, same count — adopted.** 301
  grid CETs + tails 301/302, peg and endpoints exact, intervals
  150/150 (2x) and 184/116 (1.5x) below/above the peg, prices pinned
  in ppm of P0 (table hashes locked in the regression test; no float
  decides a settlement). Measured in emulation: **exact worst 23.2 bp
  (2x) and 30.0 bp (1.5x)**, the same in the roll band, signed means
  +0.02/+0.04 bp, conservation by construction, zero extra CETs,
  CPU, bytes or trust. Honest price: mean absolute deviation does not
  fall (11.55/14.93 bp) — a geometric grid spends its steps on the
  worst case, not the average. Precedent in this codebase: the cohort
  table is already geometric (ratio 201/200, representative +25 bp,
  worst about 25 bp at every price), so the per-vault grid was the
  outlier.

## Decision and what remains open

DECISIONS 39. The deductible stays 50 bp, gap first loss only. Grid
v2 geometric was the adopted design; the wiring slice has since
landed (below). Adoption zero, no live liquidity, real peg unproven.

## Wired (2026-12-17, grid v2 slice)

Versioned everywhere the per-vault grid is named: `grid_version` in
the vault terms and id (v2 tag byte 0x02; v1 has no byte, so legacy
ids, rows and the double-rounding selector are bit for bit, and v1
stays every default), the pinned ppm table once per language
(`prototype/oracle/grid_v2.py`, `sfd-vault/src/grid_v2.rs`, the
council hashes above), the exact-midpoint selector (a price exactly
on a midpoint takes the lower step, both languages), single-oracle
and threshold announcements (descriptor names the version and table
hash, no `step_bps`; hybrids refuse), tier-operator sessions, the
ledger/engine/keeper/router/insurance paths, Rust CET/threshold/roll
and the WP5 driver (per-vault `grid-v2` token; cohort modes refuse
it — the cohort table is its own geometric grid). Boundary cents are
the v1 cents in both versions, so tails 301/302 continue the same
edges; unknown, bool or string versions fail closed; a hand-edited
version fails id re-derivation. Cross-language vectors pin all 303
rows (six class/price/version hashes), three v2 vault ids and the
descriptor bytes (`prototype/tests/test_grid_v2.py`, `cet.rs`,
`oracle_set.rs`).

Measured on the wired code, every US$ 1 (P0 90,000, face 10,000):
v2 worst **+23.2 bp at 2x** (135,001 prices) and **+30.0 bp at
1.5x** (150,001), K2 (50 bp, both classes) met with the exact
midpoint-interval worst also inside it; signed means +0.02/+0.04 bp,
mean absolute 11.55/14.93 bp — unchanged, as the council said.
Conservation asserted at every swept price. The declared tolerance
is now per version: v1 50.4/83.0 bp, v2 23.2/30.0 bp, bilateral
either way.

Exact remainder, not hidden: **v2 early settlement is not wired** —
the Rust builder refuses v2 terms by name (its trigger edges are v1
step indices, and at exactly 0.7x P0 the 2x v2 selector names step
73, priced past the trigger line, so the edge is a council choice,
not arithmetic; the Python early announcement carries no grid field
and cannot pre-sign anything the Rust gate refuses); the Rust roll
trigger shifts fail-closed by about 10 bp of price at that edge;
**no v2 regtest settlement yet** (near the 1.5x floor was the named
proof); the spec/DECISIONS status stitch and gate re-verification
are the integrator's, so C8 remainder 4 is wired, not self-closed
here. Design, motor and simulations — not a product.

Dated addendum (2026-12-17, cycle 3): the council choice above was
made and spent — `docs/early-v2-edge-council.md`. The trigger is a
property of the observed price, so the v2 early outcome set is the
selector's image of the trigger prices (73/207, 124/228; step 73
priced 6.02 bp of P0 inside the line, declared), the roll builders
judge the same step set instead of the bps label, and both v2
settlements confirmed in regtest 12/12 (early step 73, 1.5x
maturity step 1 near the floor). The paragraph above stands as the
record of what was open when it was written.
