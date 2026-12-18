# A15 cohort regtest — the dedicated record, re-run with output

2026-12-17 (run started 2026-12-18T00:10:01Z, 21:10 at -03) ·
`prototype/regtest/rehearse_cohort_cet.py` · base `8036f00` (the
post-tail head: 5,501-bucket cohort enumeration, DECISIONS 38) ·
Design, motor and simulations, NOT a product — adoption zero, no
live liquidity, real stability/peg unproven. Regtest coins, mocktime
(an emulated clock), no real money, no mainnet.

Why this file exists: gate C7 named "a dedicated record with output
for the A15 regtest 26/26" as open. The original run's output was
not in the repository — only its count, quoted in the ruler, the
changelog and DECISIONS 36. So the rehearsal was **run again**, on
the newer head, and the complete output is below. That is stronger
than the missing record in one way that matters: the original 26/26
predated the cohort tails, and this run pre-signs the full
5,501-bucket grids (both tiers, four calls) before spending.

How it was run, exactly: the Rust example was built in release
first (`cargo build --offline --release --example regtest_cet`),
and the rehearsal's `cargo run` calls were pointed at release
through a PATH wrapper that inserts `--release --offline` — the
script itself is unchanged, and debug would have multiplied the
pre-signing by about 7.6x (DECISIONS 38). Throwaway regtest node,
real consensus validation, exit 0. Wall clock 1,544 s on a shared
machine running several parallel cohort pre-signings (2m55s user
time for the driver process tree's Python side; the Rust grids are
the cost) — the time is a contention number, the checks are not.

What it proves and does not: actual 5-of-7 and 6-of-7 threshold
shares completed a 1.5x cushion CET (bucket 3000, below the 2x
floor) and a 2x common-bucket CET under real regtest consensus,
with consensus itself refusing the non-final normal CETs and the
neighbour-bucket secret; plans re-derived independently in the
script, conservation read back from the chain. One process held
the operators, so operator independence is not proved; the buckets
were chosen, not measured from a live feed; no cohort **tail**
bucket was spent here (buckets 3000 and 3150 are inside the bands)
— that remains the C8 remainder it was, for the regtest front.

## Complete output (verbatim)

```text
node: /Satoshi:32.1.0/ (regtest, emulated mocktime clock, rpcport 42227)
PASS  independent USD 1.5x plan: 5,501 CETs, the whole table, total 333,333 sats; bucket 3000 is a cushion row the 2x plan only clamps  (price=3156964 user=316760 hp=16573 2x=5501 CETs 0-5500)
PASS  independent EUR 2x plan: 5,501 CETs, the whole table, total 240,000 sats, bucket 3150 common  (price=6670815 user=149907 hp=90093)
PASS  both rows clear fee + dust, so effective fee is the agreed 200 sats and both outputs exist
PASS  Rust cohort-info equals the independent plans and terms (created one week before maturity)
PASS  USD cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, four distinct DKG points, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=af11a566cb96bf27...)
PASS  EUR cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, four distinct DKG points, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=13918810105023b1...)
PASS  the two cohorts pin different set ids
PASS  funding UTXO on chain is exactly 333333 sats at the cohort funding address  (4410c6bc4821ff06814b83cb9252e2266557c671844bfbf5c5a736524794fb8e:1)
PASS  funding UTXO on chain is exactly 240000 sats at the cohort funding address  (f6291ac6a5abce6cb9c2395347533f026d0f631116ab204c2f7bf22fca3f9ac2:0)
PASS  5 stress signers refused below the 6-of-7 threshold before the burn (share layer, not consensus)
PASS  four normal shares do not aggregate below the 5-of-7 threshold (share layer)
PASS  each aggregate verifies as its own tier and bucket only -- not the other tier, not the neighbour bucket
PASS  wire reveals verify against their pinned cohort; the EUR reveal against the pinned USD cohort is refused (reveal gate, not consensus)  (reveal event_id is not the pinned cohort's; an old or foreign event does not settle this one; reveal currency is not the)
pre-signing cohort grids in Rust (minutes, by design: both full tier grids per call)...
PASS  Rust cohort_set_id and event id equal the pinned Python cohort, both currencies
PASS  Rust adaptor points equal the Python bucket points
PASS  stress locktime is maturity, normal is maturity + 3600, refund maturity + 1 day
PASS  emitted rows are the independent rows, fee from the HP share only
PASS  real 5-of-7 USD cushion normal CET is non-final inside the stress window (consensus)  (non-final)
PASS  real 5-of-7 EUR normal CET is non-final inside the stress window (consensus)  (non-final)
PASS  bucket-3150 stress CET adapted with the real neighbour-bucket 3151 threshold secret rejected (consensus, guard bypassed)  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  real 6-of-7 cushion stress CET accepted inside its window (consensus)
PASS  USD 1.5x cushion bucket-3000 stress CET confirmed paying the independent row 316760 / 16573 - 200 fee to the user and HP payout addresses  ([316760, 16373] confirmations=1 txid=a2a8bdd81ab165a1735167f95a22c883dbba7076957983138522d79c9730bff7)
PASS  USD 1.5x cushion bucket-3000 stress CET spends exactly its funding output and conserves: outputs + effective fee == funding
PASS  real 5-of-7 EUR normal CET accepted after the window (consensus)
PASS  EUR 2x bucket-3150 normal CET confirmed paying the independent row 149907 / 90093 - 200 fee to the user and HP payout addresses  ([149907, 89893] confirmations=1 txid=7a00e7fc75483383cf25b58ffd1b813838aa70c527053156593103439f98468f)
PASS  EUR 2x bucket-3150 normal CET spends exactly its funding output and conserves: outputs + effective fee == funding

All 26 checks passed in 1544 s. Actual 5-of-7 and 6-of-7 cohort DKG shares completed a 1.5x cushion CET and a 2x common-bucket CET under real regtest consensus on an emulated mocktime clock; one process held the operators, so operator independence is not proved here.
```
