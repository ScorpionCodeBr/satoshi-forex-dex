# C8 final adversarial — cycles 2-3 at head d79223f (2026-12-18)

Offline emulation and code experiments only; no real funds,
mainnet or token. Design, motor and simulations — **not a
product** (35/37, C7/C8 open). Every attack below was run, not
just read: reproduction numbers are from the modules at this
head, and the reproduced defects are locked in
`prototype/tests/test_final_adversarial.py` as `expectedFailure`
regression tests (the suite fails the day a defect is fixed, so
the fix must retire the marker), plus two small safe fixes made
here. Nothing was refactored. Fixture unless stated: US$ 10,000
face, P0 9,000,000 cents, 2x total 22,222,222 sats.

> **Dated addendum, same day (final-corrections integration):**
> H1/M4, H2-H5/M1/M2/M3/M6 and M5 were answered in three parallel
> fronts and numbered DECISIONS 50, 51 and 52; all seven
> `expectedFailure` markers are retired (11 tests, zero remaining).
> This record stands as the reproduction at `d79223f`; what each fix
> does and does not claim is in
> `docs/early-transport-h1-m4-fixes-2026-12-18.md`,
> `docs/fund-final-fixes-2026-12-18.md` and
> `docs/m5-cliff-and-relever-council-2026-12-18.md`, and the exact
> remainder is in `GATES_C7_C8.md`. C7/C8 were not closed by the
> fixes; the closing council judges after the complete evidence.

## Verdict first

The grid and tails held everywhere I could push them. The money
and liveness layers built in cycles 2-3 did not: **one rogue
operator can permanently kill an early event (and one malformed
entry kills the whole board), the epoch fund accepts ghosts,
arbitrary "fund" scripts and a dissolution that races its own
draw, its draw table has a hole in the deepest crash, the
pre-signed remainder dissolution the design promises is not in
the verified package, insurance silently does not cover an early
exit, and the funding curve's top third cannot price an insured
epoch at all.** None of this steals a vault CET; all of it is in
the new seams, which is where the task said to look. C8 should
not close over H1-H5 without a council decision naming them.

## High

### H1. Board slot squatting: 1-of-7 kills an event; 1 entry kills the board

`BoardFile.publish` (early_transport.py) verifies **nothing**
about the reveal — no announcement, no attestation check — and
the write-once slot is the bare `event_id`, not author-namespaced
(the exact use bulletin_board.py warns against: "a conflict from
a different author is slot squatting"). Reproduced: operator 7,
not even a signer, publishes `{step 20, secret 11*32}` before any
attestation; the honest reveal is then refused forever
("already holds a DIFFERENT reveal"), `reveals()` returns the
fake unverified, `_maybe_publish` treats any standing slot as
`already_on_board` success, `run_operator` exits
`reveal_on_board`, and the keeper records `reveal_refused` once
and never offers it again. The existing test suite itself
publishes `secret="11"*32` successfully. Worse: one signed entry
whose payload is not the reveal shape makes `reveals()` **raise
for all events, forever** (reproduced with a `not json` payload;
publish still appends, nobody can read). Severity: high liveness,
zero theft — early settlement degrades to maturity/refund, which
is precisely the failure early settlement exists to prevent in a
crash. Exact fix (not small, not done here): author-namespaced
slots (`event:author`), readers verify the attestation and pick
a verified reveal, malformed entries quarantined per entry, and
`_maybe_publish` never counts an unverified slot as success.

### H2. Epoch fund: ghost members, invented fund, inflated dissolution

`EpochFund` never binds `fund_sats` to premiums, a member's
`premium_sats` to `epoch_premium_sats`, or
`cumulative_contribution_sats` to anything. Reproduced: a
two-member epoch, one member premium 0 / cumulative 0, fund
400,000 against 8,500 of stated premiums — at the 3,594,076-cent
bucket the ghost draws **199,500 sats, exactly half**. A member
with cumulative 10^12 and premium 0 takes the **whole**
dissolution (399,000 of 400,000). `verify_epoch_package` — "the
recomputation every member runs" — contains no premium,
consolidation, cap, currency or maturity check at all (verified
by source inspection and by the shapes above): it will verify
draws for an announcement of another currency/maturity, and the
consolidation that proves who paid is never in the package.
Members who recompute only what the verifier recomputes sign a
ghost's draw. Duplicate holder keys *are* refused (attack
failed); a 1-member epoch is accepted. Fix: premiums derived per
member inside `EpochFund`, `fund_sats == premiums + declared
carryover`, cumulative bounded by a verified carryover chain,
consolidation + announcement binding inside
`verify_epoch_package`.

### H3. Dissolution races the normal-tier draw

`__post_init__` requires only `refund_locktime > maturity`,
commenting "a refund that races the draw is a bank run" — while
the normal-tier draw locktime is maturity + 3,600. Reproduced:
`refund_locktime = maturity + 1` accepted; anyone broadcasts the
dissolution 3,599 seconds before the draw can be final, and the
fund is gone pro-rata by contributions instead of paying
shortfalls. Even maturity + 3,601 races an unconfirmed draw.
Fix is a council number (a real broadcast/confirmation window,
e.g. days), so it is reported, not guessed here.

### H4. The remainder's pre-signed dissolution does not exist in the package

The header and council promise any undrawn remainder returns to
the n-of-n "with its own pre-signed timelocked dissolution".
`verify_epoch_package` requires draws plus the **fund**
dissolution only; no remainder dissolution is in the package
shape, signed or verified anywhere. Reproduced scale: shallow
crash bucket, remainder **56,637 sats** back to n-of-n with no
pre-signed exit — one absent/refusing member afterwards locks it
forever. This is the rollover-refusal attack succeeding against
the remainder, exactly the case the fallback was for. Fix:
per-(tier, bucket) remainder dissolutions in the package (txids
are known at signing, as the header says), verified like the
rest. Note the package grows by one dissolution per bucket with
a remainder — price it, do not drop it.

### H5. Insurance does not cover an early exit (insured x early seam)

Draws are adaptor-locked to the **maturity** cohort bucket only;
there is no early/checkpoint draw code, and neither the fund
council nor the early documents mention the interaction (grep:
zero hits both ways). Reproduced arithmetic: crash to 3,600,000
mid-epoch (shortfall **5,416,668 sats**), holder early-settles
the whole vault — the designed exit — price recovers to P0 by
maturity, maturity shortfall 0, no draw bucket pays. The holder
paid the premium and collected nothing; conversely a holder who
*refuses* the early exit to keep cover is gambling the vault on
recovery. This may be an acceptable design (maturity insurance,
stated), but today it is unstated in every document a holder
reads. Council must either build checkpoint draws or print
"cover is maturity-only; early exit forfeits it" where premiums
are sold.

## Medium

### M1. Dust hole in the deepest crash (the comment is false)

`draw_buckets` claims an all-dust bucket is "a declared dust
boundary at the shallow edge, not a hole in the crash — deeper
buckets only owe more". Owing more is not paying more: pro-rata
over more short members splits a thin fund *under* dust.
Reproduced, 64 members, 20,000 sats available: shallow bucket
pays 20,000 to the one short member; at 2,900,000 cents only
3,293 is paid (16,707 dust-withheld); at 500,000, **333 paid,
19,667 withheld**; below bucket 2,596 **2,596 buckets with
positive shortfalls have no draw at all**. The fund fails most
completely in the deepest crash, and the withheld money goes to
a contribution-pro-rata dissolution (H4 permitting), not to the
short. Fix options: minimum fund per member at formation
(available >= members x dust only guarantees one payout, not
coverage), aggregate dust to the largest shortfalls with a
declared rule, or refuse epochs whose fund cannot pay dust to
everyone at the deepest bucket. Related: `draw_fee_sats=1` is
accepted for 64 members (2,179-byte leaf) — a pre-signed draw
that will never relay; dissolution dust silently becomes miner
fee (implicit 1,319 against a stated 1,000).

### M2. Funding curve vs governance band: 801-1,200 bp cannot price an epoch

The curve (the wired fee) reaches 1,200 bp; `epoch_premium_sats`
in Python **and** Rust refuses outside the legacy [100, 800]
band. Reproduced: utilisation 9,112 bp -> 800, prices fine;
9,500 -> 975 bp, **refused**; 10,000 -> 1,200, refused. Above
~91.1% utilisation an insured epoch either cannot form or the
caller passes 800 and undercharges the decided curve by up to a
third of the stability slice — in exactly the stressed state the
kink exists for. The parameter council reconciled the two
numbers on paper; the premium seam still enforces the wrong one.
Also unstated: the upfront L1 stability slice and the ledger
funding accrual have no linking code (`insured` appears nowhere
in insurance.py/composed.py economics), so running both motors
on one vault double-counts the fund slice.

### M3. Any P2TR is a "fund": single-key custodian passes every gate

Rust and Python check the fund script's *shape* (OP_1 <32 bytes>,
real point in Rust) and comment "never a single-key address" —
but a P2TR program over one known key is exactly that shape, and
its key path spends the premium. Reproduced: `insured_terms` and
`insured_vault_id` accept a script built from one test key; the
driver takes `fund_script_hex` from the caller; no gate anywhere
re-derives the NUMS + n-of-n leaf from member keys, because the
terms do not carry the members. Whoever supplies the script can
supply their own wallet. Fix: insured terms carry (or hash-bind
with verification) the member key set and derive the script.
Small fix made here: Python `insured_terms` accepted even
OP_RETURN-shaped bytes; it now at least requires the P2TR shape,
with the residual defect named in the code.

### M4. Transport clock has no upper bound; poison proposals; restart amnesia

- Reproduced: a threshold observation dated **30 days after
  maturity** is accepted (`_on_observation` checks only
  `>= starts_at` and not-too-future; `_maybe_observe` likewise).
  First passage is defined inside [starts_at, maturity), but the
  transport will burn the early nonce long after, racing the
  maturity CETs. The transport tests themselves run with a real
  clock past their 2023 maturity, which is why nobody noticed.
  Not fixed here: late *publication* of a genuine pre-maturity
  passage is a real case, so the bound belongs on the passage
  time in the payload — a shape change for the council.
- Reproduced: a proposal naming an unobserved outcome and a
  signer set **excluding the proposer** stood, and the correct
  proposal then refused. Fixed here (proposer must be in its own
  set; the honest path always is). Residual: a poison proposal
  *including* the proposer still stands until restart — proposals
  are not persisted for non-proposers, the inbox (equivocation
  evidence, peer observations) is not persisted at all, so a
  restart forgets equivocation and a proposer can re-propose
  differently across it. Burn safety itself held (persisted burn,
  exact envelopes — existing tests plus this reading); what is
  lost is evidence and liveness, and one rogue *share* in the
  named set still kills the event with no fallback set (declared
  FROST non-robustness, but the proposer chooses the set).
- Private reveal is understated: "six colluding operators can
  still reveal privately" — in fact **any one signer**, once the
  six shares are released to every signer, can aggregate
  privately and broadcast the CET before the board. No theft
  (fixed outputs, same outcome), a timing/CPFP head start of
  seconds; the document should say 1, not 6.
- `validate_outcome` accepts any user/hp sats for a valid step
  (the announcement carries no P0/mint/total), so a misconfigured
  cohort of operators can burn the nonce on a reveal no CET
  spends. Honest-config risk, not an attack by one peer (own-
  observation rule held).

### M5. The 28,614-sat cliff is collectable, and the deductible band re-levers

The cliff itself: 28,614 sats per US$ 10,000 vault for one cent
across the floor (22,222 fee + 6,392 payable), 0.286 BTC across
US$ 10M of same-P0 supply. Pushing a TWAP one cent is not the
attack; **waiting** is — below the floor proceeds in sats are
constant (the whole vault), so a holder at the floor who delays
has no satoshi downside and collects the cliff if any hourly
print crosses. Worse, route 301 admits its fresh mint exactly in
the deductible band: reproduced at floor-1 cent, proceeds fund a
fresh face of **999,000 of the old 1,000,000 cents (99.9%)**, and
a second -60% presents a **10,822,523-sat** obligation for a
22,200-sat mint fee. One cent lower (4,477,500, shortfall
exactly 1 sat) minting pauses until post-mortem; one cent higher
the whole position re-levers with fresh insurance. The pause
trigger is a 1-satoshi cliff, and "attaching a fresh insured
position to the drawn side would pay people to collect it" is
true of the undrawn side too. Bonded HP capacity is declared
uncomposed, which is the real defence if it ever lands; today
the route's own numbers do not defend it. FCFS race reconfirmed
exactly as documented (10 obligations: 5,416,668, 138,882, then
eight zeros, against 555,555 pro-rata) — declared, still the
ledger's largest unfairness, and routing the exit makes the race
faster, not fairer.

### M6. Adverse selection: premium prices collateral, not risk

Same face, same epoch: 2x at P0 9,000,000 pays 8,500 and is short
5,416,668 at 3,600,000; its 1.5x twin pays **the same 8,500** and
is short 0 there (3,518,520 only at 2,700,000); a 2x entered at
12,000,000 pays **less** (6,374, smaller collateral) and is short
**more** (10,972,224 at 3,600,000, already 5,444,446 at
4,500,000). Heterogeneity "costs nothing" mechanically and
subsidises the highest floors with the lowest premiums — rational
1.5x and low-P0 holders leave, the epoch concentrates in exactly
the vaults that gap together. A risk-priced premium (distance to
floor, class) is a council design item; the current one should
not be described as insurance pricing.

## Low / declared, reconfirmed

- Bucket-representative fuzz in draws: at 3,600,000 the draw
  prices the 3,594,076 representative (shortfall 5,462,224 vs
  5,416,668 actual, +45,556); consistent with the cohort CET
  fuzz, worth one sentence in the fund record.
- Divergence fee caps at 2,000 bp while divergence is unbounded
  (fee at 1,000 bp divergence is 900); the 1,000 bp mint pause is
  wired in economics_wiring.py, so past the pause the cap binds
  only the redeem side — bounded, stated here so nobody re-finds
  it as a hole.
- `first_passage` accepts observations with gaps and no hourly
  alignment: a missing trigger close is invisible to the rule as
  code (the price source is external, but the function could
  refuse non-hourly series).
- Roll seam: step 73 rolls early by step set while an in-band
  price selecting 73 (6,320,000) is not `roll_due` — declared in
  the council, reproduced, bounded to settled rows. Roll
  transaction still carries no fee output (declared): a rolled
  insured vault pays its next epoch only if the epoch re-forms
  around a funding transaction, i.e. rollover and insurance are
  still mutually exclusive in the driver.
- Double draw / double settle: same UTXO in every tier draw and
  every CET — consensus, not code, and it holds. Stress vs normal
  bucket race is first-confirmed, bounded by locktimes.

## Attacks that failed (evidence)

- **Grid v2 boundaries, midpoints, 1.5x floor**: P0 in {101,
  1,000, 999,983, 9,000,000, 9,000,001, 123,456,789}, both
  classes — conservation every row, user sats monotone, selector
  nearest at every midpoint cent (0 bad), 301 distinct labels,
  tails meet the grid cent-exact (floor-1 -> 301 whole vault,
  cap+1 -> 302 identical to cap row, sat for sat), 1.5x step 0/1
  near the floor sane (33,333,333 / 33,134,856). Worst midpoint
  deviation re-measured 23.17 bp (2x) / 29.97 bp (1.5x) of face,
  inside the declared 23.2/30.0. Tiny P0 (<= ~100 cents) fails
  closed by name, as declared; trigger image swept P0 1..3,000
  plus large odds: no hole, no in-band name past that floor.
- **Step 73**: 6,300,000 (exactly 0.7x) -> 73 early and at
  maturity, same split (15,859,377 / 6,362,845); 6,300,001 ->
  None early. One split a price holds; the in-band representative
  buys a colluding threshold nothing larger than step 72 already
  gave it.
- **302 grinding**: flat at the boundary (300 and 302 identical,
  same fee, to 2x the cap); the only step is the ordinary
  299/300 midpoint (25,732 sats on the fixture), which is grid
  deviation, not a tail cliff.
- **Burn/restart**: persisted burn, exact envelopes, changed
  observation refused — existing tests stand; my restart attacks
  found evidence loss (M4), not a second share.
- **Funding curve arithmetic**: knots exact, split sums to the
  rate for all rates 0..2,000, cap and pause predicates as
  decided. The defect is the seam (M2), not the curve.
- **Duplicate fund keys, repeated consolidation outpoints,
  shaved consolidation**: refused by name.

## What was changed here

1. `early_transport._on_proposal`: proposer must be in its own
   signer set.
2. `fund_l1.insured_terms`: fund script must at least be a P2TR
   program (residual H/M3 named in the comment).
3. `prototype/tests/test_final_adversarial.py`: 10 tests — grid
   and step-73 attacks that held, the fixed poison proposal, and
   7 `expectedFailure` defects (H1 squat, M4 late observation,
   H3 refund race, H2 ghost, M1 dust hole, M3 single-key fund,
   M2 curve band).

Everything else is reported, not patched: H1, H2, H4, H5 and M6
are design changes, H3 and M1 need council numbers, M2 needs the
band decision applied in two languages. No percentage moves on
this record; if anything it argues C8's remaining work is larger
than its checklist, because H1-H5 are in items cycles 2-3 marked
built.
