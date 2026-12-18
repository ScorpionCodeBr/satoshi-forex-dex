# Fund fixes for the C8 final adversarial — H2-H5, M1/M2/M3/M6 (2026-12-18)

Design, motor and simulations — **not a product**. No real funds,
mainnet or token. This record answers
`docs/final-adversarial-2026-12-18.md` for the epoch fund only;
the board (H1/M4) and the surface/cliff items are other fronts.
The seven `expectedFailure` regressions split accordingly: the
five fund ones are now ordinary passes, and
`prototype/tests/test_fund_final_fixes.py` carries the new proofs.

## H2 — ghosts

Three layers, because arithmetic alone proved nothing:

1. **Constructor.** A premium of zero is not a member (premium 0
   has no claim because it has no seat); an epoch is 2..64
   members; cumulative contributions are redefined as *current
   fund ownership shares* — carryover share plus this epoch's
   premium, departed money redistributed at rollover — and must
   sum to the fund exactly. The reproduced 10^12 cumulative now
   breaks a zero-sum identity instead of taking the dissolution.
2. **`verify_epoch_package(..., epoch_terms)` fails closed
   without the epoch record** and binds, by name: each member's
   premium to the real derived contribution for their own
   face/P0/class/flags (fee slices plus the M6 surcharge); the
   contribution UTXOs to that premium, non-dust; the carryover
   to exactly fund − premiums + consolidation fee, so the
   cumulative shares are proved by the money; the consolidation
   recomputed to the fund outpoint the draws spend, signed by
   every member on every input; the cap, with the USD fund
   figure re-derived from the fund UTXO at the reference price
   and the cohort supply from the face sum; and each tier's
   currency, maturity and locktime (maturity or the normal
   delay, nothing else).
3. What it still cannot check, stated in the code: the UTXO will
   exist (the chain says), the reference price was honest
   (members see it at formation and sign or walk), the oracle
   attests honestly (the vaults' identical trust).

## H3 — dissolution race

`refund_locktime >= maturity + 3,600 + DISSOLUTION_GRACE_SECONDS`
(7 days, named in one place). Maturity + 1 and maturity + 3,600
both refuse; the grace is a broadcast/confirmation window, not a
second. Cost, honest: an undrawn fund is locked a week past the
normal draw at minimum.

## H4 — remainder dissolution

The package must contain `("remainder", tier, bucket)` plain
signatures for *exactly* the draws with a remainder — missing
and extra both named. In the standard fixture that is 4 of 3,071
buckets (the shallow edge where the shortfall is under the
fund), so the package growth the audit told us to price is
small; a larger fund has more, linearly. A remainder too small
to dissolve (under refund fee + dust) is swept to the largest
payout and declared (`remainder_swept_sats`), never an
unspendable n-of-n UTXO and never silent miner fee. The regtest
rehearsal now signs and verifies the whole new package; a short
regtest run (2026-12-18, Core regtest, mocktime) confirmed the
changed shapes in consensus -- shallow bucket 3,070 draw paying
7,250 with a 391,750-sat remainder, then that remainder's
pre-signed dissolution paying 195,375/97,688/97,687 -- while the
full 3,071-bucket rehearsal was not re-run to completion this
round (shared-load kill; integration should re-run it).

## H5 — early exit: indemnity explodes, parametric tranche built

Tried first, counted, rejected: indemnity (pay only a member who
really early-settled) must name the early CET output as an input
per member, checkpoint and CET row, and a mutual pro-rata over
whoever claimed is a claimant subset — 2^n sets × checkpoints ×
rows (n=16, 28 checkpoints: 1,835,008 subset-checkpoints before
rows; n=64 is 2^64), with the fund amount depending on every
earlier claim. A fixed-order waterfall of earmarked tranches
avoids subsets by surrendering mutuality and adding a claim
calendar; named as the road not taken.

Built: **parametric cover as an opt-in separate tranche UTXO**
(`EarlyTranche`), so an early claim can never strand the maturity
fund. Draws are pre-signed per checkpoint per 16-bucket
digit-prefix band (≈8% of price; 191 bands in the fixture,
5,348 draws for 28 six-hourly checkpoints — comparable to the
early CETs themselves, and the reason bands are not finer),
adaptor-locked to the checkpoint's own digit nonces, paying the
pro-rata shortfall at the band's conservative top price.
Proved in tests: a real `CohortCheckpointEvent` reveal in a
mid-epoch crash completes exactly its band's draw for every
member and not the neighbouring band.

Basis risk, printed, not smoothed: it pays on the index, not on
proof of exit (riding out the crash also collects; the surcharge
prices path risk at +50%, declared); the shallow band whose top
shorts nobody is uncovered; only signed checkpoints count; the
first broadcast claim spends the tranche, so a later deeper
checkpoint finds it gone — vigilance, exactly as the early CET.
**The base epoch remains maturity-only and the insured terms say
`maturity_only_early_exit_forfeits_cover`**; an epoch without
early is the default option, an epoch with it pays the surcharge.
Remainder: tranche funding consolidation is the caller's (the
tranche verifier proves the spends and says so), and no driver
wires checkpoints into a setup session yet.

## M1 — dust in the deepest crash

`_pay_above_dust`: shares under dust are skipped one smallest
claim at a time and reallocated pro-rata to members who can be
paid, declared per plan (`dust_skipped_sats`). If the covered
amount is at least dust, someone is paid; bucket 0 has a draw in
the thin-fund test, conservation is exact at every sampled
bucket, and dissolution dust reallocates too (the stated fee is
the whole fee). The unfairness that remains is dust's, declared:
a skipped claim was real and the chain cannot pay it at that
fund size. Related: miner fees below a 1 sat/vB relay floor for
the member count refuse at formation (64 members: 4,444 sats).

## M2 — curve band

Premium band [100, 1,200] bp in Python and Rust (the legacy
journal forgery bound of 800 is a different quantity, widened
nowhere). Fixture: 975 bp prices at 11,377 sats, 1,200 at
12,336, 1,201 refuses, both languages pinned to the same numbers.
Still open, unchanged: the upfront L1 slice and the ledger
funding accrual have no linking code, so running both motors on
one vault double-counts — a wiring item, not hidden here.

## M3 — any P2TR was a fund

Python insured terms carry the member x-only keys and the n-of-n
leaf hash, derive the NUMS + n-of-n script, and accept a
caller script only byte-identical to the derived one. Rust gains
`derive_fund_script`/`verify_fund_script`, pinned to the Python
vector. Named remainder: the WP5 driver block still carries only
the script hex, so the Python terms are the gate until the member
keys are wired through that CLI.

## M6 — adverse selection

The premium now has a risk part. `risk_surcharge_sats` reads the
member's own gap shortfall at 60/50/40/30/20% of the epoch
reference price (without a reference, "distance to floor" means
nothing), 5%/yr of that stress proxy scaled by epoch length,
+50% with early cover; it rides as its own consolidation input,
so the Rust fee-output shape does not change. The audit's
reproduced subsidy, one week, US$ 10,000 face, reference
9,000,000 cents:

| member | fee slices | total with surcharge |
|---|---|---|
| 2x, P0 9,000,000 | 8,500 | 18,683 |
| 1.5x, P0 9,000,000 | 8,500 | 13,383 |
| 2x, P0 12,000,000 | 6,374 | 21,135 |

The ordering and arithmetic are proved; the level (5%/yr of a
stress proxy) is a declared council parameter, not calibrated
actuarial science — no loss history exists, and one epoch of
premiums is still a fraction of a percent of a deep shortfall.
Insurance here is a commitment device with a small mutual
cushion, not peg safety, exactly as before.

## What did not move

No percentage is claimed by this record. C7/C8 closure, the
board, the collectable cliff (M5), WP5 member-key wiring, the
ledger/L1 double-count seam and driver wiring for early
checkpoints remain open where they were.
