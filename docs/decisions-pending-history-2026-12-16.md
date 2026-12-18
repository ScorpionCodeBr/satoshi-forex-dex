> **Archived snapshot (2026-12-17).** This is the former long
> `DECISIONS_PENDING.md`: the evidence grids and implementation
> narrative behind decisions since decided in `DECISIONS.md`
> sections 5 and 8-19. Nothing below is an open list. The current
> short open list is `../DECISIONS_PENDING.md`; decided items are
> `../DECISIONS.md`; work slices are `../V1_RULER.md`.

# Phase 2 pool parameters — decisions 1-4 and the reserve split decided

Status: **decisions 1-3 were decided by the council on
2026-12-16 under the owner's delegation, then revised
the same day at the owner's order to rethink them from
zero; the current record, votes, dissents, and reopening
gates are DECISIONS.md section 8** (section 7 is the
first decision, kept as history). Current outcomes, for
a major pair: **A = 25**, **CL range 50 bp, scaled by
pair volatility at genesis** (range = clamp(25,
50*(vol/8%)^2, 200) bps; A = 10 above 11% vol), **fee
split 80/20/0 LP/insurance/protocol until the insurance
fund reaches its 5% target**, when the split is reopened.
Genesis defaults, the volatility rule, and split
accounting are implemented in `prototype/amm.py`,
`prototype/bound_amm.py`, `prototype/composed.py`, and
`prototype/insurance.py`. The revision evidence is the
"Pool re-examination" section of `simulate.py` (composed
pool, stale centre); the grid below is the first
council's evidence. **The sub-pool reserve split --
section 8's reopening gate 1 -- was decided by the
council the same day: CL 50% / stableswap 50% of genesis
reserves per currency (DECISIONS.md section 9**, votes
2-1-1, risk dissenting for 40% and user cost for 60%),
implemented as `amm.GENESIS_CL_RESERVE_SHARE_PERCENT`
and `amm.genesis_reserves()` on the "Reserve-split
sweep" evidence in `simulate.py`; an explicit caller
split still overrides and replays as itself.
**Decision 4 (swaps during a circuit breaker) was
delegated by the owner on 2026-12-16 and decided by the
council the same day: pause until a stress-tier
re-centring, LP deposits pausing with swaps
(DECISIONS.md section 10**, votes 3-1, risk dissenting
for the full-hour pause), implemented in
`prototype/bound_amm.py`, `prototype/router.py` and
`prototype/composed.py`.
The material below is kept as the evidence the council
voted on. Prepared 2026-12-16 for the owner. Every number
in the tables below is
printed by the "Decision grid" section of `simulate.py`
(SATEUR/SATUSD, US$ 1,000,000 pool, balanced, oracle rate
1.08 USD/EUR, slippage gross of the 5 bp swap fee unless a
line says otherwise); none is typed from elsewhere. Each
design is priced standalone on the full US$ 1M — the hybrid
pool's reserve split between its two sub-pools was then
part of the same open genesis decision (since decided:
50/50, DECISIONS.md section 9), so these are comparison
numbers, not a genesis allocation. Recommendations are
labelled as recommendations; where the council decided
otherwise, DECISIONS.md section 7 is the record.

## Already decided (not reopened here)

- **Hybrid AMM** (WHITEPAPER.md section 4.5): oracle-re-centred
  concentrated liquidity (CL) as the primary execution path,
  a stableswap-style stableswap pool as fallback for trades larger
  than the CL range, and the mint/redeem path as the final
  backstop.
- **Swap fee 5 bp** (0.05%, WHITEPAPER.md section 4.2), taken
  from the gross output.
- **Insurance fund income**: 50% of mint/redeem fees plus 20%
  of the stability fee, toward a target of 5% of supply. The
  other 50% of mint/redeem fees is allocated by decision 3
  below (80/20/0, DECISIONS.md section 8).
- **Protocol roll fee 1 bp** of successor collateral per side,
  paid by the user side, at most once per 7 days per vault
  lineage, split floor-50% to the insurance fund and the
  remainder to the executing keeper (DECISIONS.md section 5).

## Decision 1 — stableswap amplification A (decided, revised: A = 25)

The stableswap leg is the fallback, not the primary path.
Higher A quotes closer to the oracle rate in normal trades,
and pays out closer to oracle value to a one-sided seller
draining the pool — the drain subsidy. Toxic flow below is
one EUR 400,000 sell into the balanced pool; "extracted" is
the USD paid out and "shortfall" is the gap to that sell's
oracle value.

| A | slip EUR 10k (bp) | slip EUR 100k (bp) | slip EUR 250k (bp) | extracted (US$) | shortfall (US$) | % of oracle | USD left |
|---|---|---|---|---|---|---|---|
| 25 | 4.24 | 44.13 | 143.78 | 411,642 | 20,358 | 95.29 | 88,358 |
| 50 | 2.14 | 22.36 | 73.98 | 420,194 | 11,806 | 97.27 | 79,806 |
| 100 | 1.08 | 11.25 | 37.54 | 425,499 | 6,501 | 98.50 | 74,501 |
| 250 | 0.43 | 4.52 | 15.15 | 429,211 | 2,789 | 99.35 | 70,789 |
| 500 | 0.22 | 2.26 | 7.60 | 430,568 | 1,432 | 99.67 | 69,432 |
| 1000 | 0.11 | 1.13 | 3.81 | 431,274 | 726 | 99.83 | 68,726 |

External reference point: the stableswap design's documentation describes
high A (500–10,000) as tight near the peg with a sharp
drop-off away from it, and low A (10–100) as a gradual
curve (the stableswap design documentation).
Those pools defend a peg between two tokens meant to be
worth the same; this pool prices an FX rate that genuinely
moves and re-centres on an oracle, so a stale or wrong
centre is exactly the state a high A pays out most in.

**Recommendation (not a decision): A = 100.** It is the
first grid value whose EUR 100,000 slippage plus the 5 bp
fee beats the 20 bp mint/redeem backstop, so the fallback
is actually usable at that size; A = 50 (22.36 bp before
the fee) already loses to the backstop. Going further
buys little where it matters and pays the toxic seller
more: A = 100 → A = 1000 saves 0.97 bp at EUR 10,000 and
10.12 bp at EUR 100,000, and pays a toxic EUR 400,000
seller US$ 5,775 more. Normal flow is the CL leg's job;
the stableswap leg's job is overflow without a drain
subsidy, and A = 100 is where those two readings cross.

## Decision 2 — CL range, half-width bp (decided, revised: 50 bp, vol-scaled)

The range is [centre/(1+r), centre*(1+r)] with
r = bps/10000, as in `prototype/amm.py`. An oracle error
equal to the half-width puts the true price at the range
edge — the pool is one-sided and exhausted in that
direction; half that error already mis-centres the pool
by half its range. The cross-divergence halt is 0.5%
(50 bp): "halt margin" is 50 bp minus the range, so a
positive margin means the range edge is reached that many
bp before the halt can fire, and a negative margin means
the halt fires first, inside the range. **Correction
(2026-12-16, adversarial review, DECISIONS.md section 7):
the halt-margin columns compare unlike quantities.** The
50 bp halt measures divergence between oracle sources, not
centre error against spot -- a genuine 50 bp move with
sources agreeing fires no halt, and a 50 bp source
divergence with a correct centre does. The columns stay
as printed evidence, but "half the halt band" is retired
as a justification and must not be cited.

| range (bp) | slip EUR 10k (bp) | slip EUR 100k (bp) | max fill (EUR) | max fill (US$) | lower edge (bp) | upper edge (bp) | edge % of halt | halt margin (bp) |
|---|---|---|---|---|---|---|---|---|
| 5 | 0.05 | 0.54 | 463,079 | 500,125 | 5.00 | 5.00 | 10 | 45 |
| 10 | 0.11 | 1.08 | 463,194 | 500,250 | 9.99 | 10.00 | 20 | 40 |
| 25 | 0.27 | 2.69 | 463,541 | 500,625 | 24.94 | 25.00 | 50 | 25 |
| 50 | 0.54 | 5.38 | 464,119 | 501,248 | 49.75 | 50.00 | 100 | 0 |
| 100 | 1.07 | 10.71 | 465,272 | 502,494 | 99.01 | 100.00 | 200 | -50 |

The oracle error that mis-centres each range by half of
itself: 5 bp range → 2.50 bp, 10 bp range → 5.00 bp,
25 bp range → 12.50 bp, 50 bp range → 25.00 bp, 100 bp
range → 50.00 bp; the error that exhausts each range is
the range itself, at the edges in the table.

Capacity barely moves with the range — the pool holds the
same US$ 500,000 a side either way, so concentration buys
price, not size. What the range really trades is slippage
against how much oracle error or centre lag the pool
absorbs before it is one-sided.

**Recommendation (not a decision): 25 bp.** At EUR 100,000
its slippage (2.69 bp) is still well under the 5 bp fee,
so the fee, not the range, is the user's main cost; and
it tolerates a 25 bp oracle error — half the halt band —
before exhaustion, where the 10 bp shoot-out range
exhausts at 10 bp, only 20% of the halt band. Widening
10 bp → 25 bp costs 1.62 bp more slippage at EUR 100,000
and multiplies the oracle-error tolerance by 2.5x. At
50 bp the range edge and the halt coincide, so the pool
can be fully one-sided before any halt; at 100 bp the
EUR 100,000 slippage (10.71 bp) alone exceeds the swap
fee and the halt fires at half the range, wasting the
other half.

## Decision 3 — fee split (decided, revised: 80/20/0 until fund target)

One split question covers two fee pools: the 5 bp swap
fee, and the unallocated 50% of mint/redeem fees (5 bp of
each mint and 5 bp of each redeem). The LP share is the
first number of each split. Assumptions printed by the
grid: pool TVL US$ 1,000,000, supply US$ 1,000,000,
insurance target 5% of supply = US$ 50,000. Years-to-target
counts the swap-fee insurance share alone — it excludes
the already decided insurance income (50% of mint/redeem
fees, 20% of the stability fee, half the roll fee), so it
is an upper bound on the time, not a forecast. LP APR is
gross, before toxic-flow losses and re-centring costs.

Annual swap volume 10x TVL = US$ 10,000,000; 5 bp fee
pool = US$ 5,000/yr:

| LP/ins/prot | LP (US$/yr) | LP APR | insurance (US$/yr) | years to target | protocol (US$/yr) |
|---|---|---|---|---|---|
| 100/0/0 | 5,000 | 0.50% | 0 | never | 0 |
| 70/20/10 | 3,500 | 0.35% | 1,000 | 50.00 | 500 |
| 50/30/20 | 2,500 | 0.25% | 1,500 | 33.33 | 1,000 |
| 50/50/0 | 2,500 | 0.25% | 2,500 | 20.00 | 0 |

Annual swap volume 50x TVL = US$ 50,000,000; 5 bp fee
pool = US$ 25,000/yr:

| LP/ins/prot | LP (US$/yr) | LP APR | insurance (US$/yr) | years to target | protocol (US$/yr) |
|---|---|---|---|---|---|
| 100/0/0 | 25,000 | 2.50% | 0 | never | 0 |
| 70/20/10 | 17,500 | 1.75% | 5,000 | 10.00 | 2,500 |
| 50/30/20 | 12,500 | 1.25% | 7,500 | 6.67 | 5,000 |
| 50/50/0 | 12,500 | 1.25% | 12,500 | 4.00 | 0 |

Annual swap volume 200x TVL = US$ 200,000,000; 5 bp fee
pool = US$ 100,000/yr:

| LP/ins/prot | LP (US$/yr) | LP APR | insurance (US$/yr) | years to target | protocol (US$/yr) |
|---|---|---|---|---|---|
| 100/0/0 | 100,000 | 10.00% | 0 | never | 0 |
| 70/20/10 | 70,000 | 7.00% | 20,000 | 2.50 | 10,000 |
| 50/30/20 | 50,000 | 5.00% | 30,000 | 1.67 | 20,000 |
| 50/50/0 | 50,000 | 5.00% | 50,000 | 1.00 | 0 |

The unallocated mint/redeem half at an illustrative
US$ 10,000,000 of mints plus US$ 10,000,000 of redeems
per year (10x supply each way) is US$ 10,000/yr to split
the same way: 100/0/0 gives LP US$ 10,000, insurance
US$ 0, protocol US$ 0; 70/20/10 gives LP US$ 7,000,
insurance US$ 2,000, protocol US$ 1,000; 50/30/20 gives
LP US$ 5,000, insurance US$ 3,000, protocol US$ 2,000;
50/50/0 gives LP US$ 5,000, insurance US$ 5,000,
protocol US$ 0.

External reference point: the stableswap design's Stableswap-NG pools
hardcode an admin share of 50% of trading fees. The
closest option here in LP take is 50/50/0, but the
non-LP half would go to the insurance fund, not to a
protocol admin; every option above takes less from LPs
than that precedent except the two 50% LP rows, which
match it.

**Recommendation (not a decision): 70/20/10 for both fee
pools.** At low volume no split makes LP APR attractive
(0.50% even at 100/0/0 under 10x volume), so the split
cannot fix a volume problem and should not sacrifice the
LP share trying; at 50x volume 70/20/10 pays LPs 1.75%
APR while still adding US$ 5,000/yr to insurance from
swaps alone, on top of its already decided income, and
gives the protocol a modest US$ 2,500/yr. The 100/0/0
split never funds insurance from swaps and leaves the
protocol with nothing; the 50% LP rows halve the LP
incentive to speed a fund that already has three decided
income streams. If launch volume proves to be at the
200x end, the same split can be revisited with real
numbers before any value is at risk.

## Decision 4 (smaller) — swaps during a circuit breaker (decided: pause until a stress-tier re-centring)

The breaker (>20% BTC move in 1 hour) pauses minting for
1 hour and requires 6-of-7 signatures for settlement
(WHITEPAPER.md section 5). The whitepaper says nothing
about AMM swaps. The options below are the material the
council voted on; the decision, votes, dissent and
reopening gates are DECISIONS.md section 10. Options:

- **Continue at the last centre.** Swaps stay available
  exactly when users most want to exit, but the centre is
  stale by construction, minting — half of the mint/redeem
  arbitrage that bounds pool deviation — is paused, and
  the drain-subsidy column of decision 1 is the shape of
  what a fast seller takes from LPs in that state.
- **Pause swaps for the breaker hour.** LPs are protected
  while the centre cannot be trusted; users lose the pool
  path for that hour and keep settlement/redemption under
  the raised tier.
- **Pause until a stress-tier re-centring.** Swaps resume
  as soon as a 6-of-7 `amm_rate` round re-centres the pool
  — the bound AMM already requires the stress tier for a
  re-centring during a breaker — so the pause lasts only
  as long as the stale centre does.

**Recommendation (adopted by the council, DECISIONS.md
section 10): pause until a stress-tier re-centring.** It
ties the pause to the actual defect (a centre nobody
will sign for at the normal tier) instead of to the
clock, and it reuses the tier rule already implemented
for re-centring. LP deposits pause under the same gate;
withdraw and fee claims never pause.

## What remains open

Decisions 1-4 and the sub-pool reserve split are decided
and implemented as genesis defaults, split accounting
and the breaker pause gate (DECISIONS.md sections 8-10);
the emulation, the router, and the WP6 on-chain rolls
(due at the 2026-12-22 maturities) are unaffected. A, the
range, the reserve split and the fee split reopen
together on measured centre lag / LVR / volume (mandatory
review at US$ 250k TVL or six months, section 8 gate 2);
the LP claim payout is now designed and implemented
(`amm.py` `claim_lp_fees`: fee-per-share accrual of the
LP slice, settlement on deposit/withdraw, claim after
full exit; no new economics -- the split is section 8),
exposed through the bound layer (`bound_amm.py`
`claim_lp_fees`) and the composed keeper (`composed.py`
`claim_pool_lp_fees`), journaled by mirror/slice so a
bypass claim fails replay, and deliberately not through
the router (no route to choose); the insurance claim
payout is now likewise designed and implemented
(`amm.py` `claim_insurance_fees`: outstanding cumulative
split insurance paid in kind per currency, caller
receives nothing so no caller authorization is invented
or needed, zero/second claims refuse whole), exposed
through the bound layer (`bound_amm.py`
`claim_insurance_fees`) and the composed keeper
(`composed.py` `claim_pool_insurance_fees`), journaled
by mirror/slice so a bypass claim fails replay, and
deliberately not through the router (no route to
choose), with no breaker gate invented (refusing would
trap fund fees; the swap/deposit pause is decision 4,
DECISIONS.md section 10). Crediting
that payout in kind is now likewise designed and
implemented (`insurance.py` `credit_in_kind`: a
per-currency cents ledger segregated from the sats fund,
exact conservation, zero/negative/malformed/unknown
credits refuse whole; `composed.py`
`claim_pool_insurance_fees` credits each positive payout
atomically in the same journal slice, replay requiring
credited == paid per currency, legacy pre-crediting
journals loading unchanged). Drawing against that
in-kind balance is now decided and implemented under
DECISIONS.md section 19 (below): `draw_in_kind` names
only a journaled gap obligation, pays its uncovered
residual in cents at the attested p1 after the sats
draw, partially into the holder-settlement escrow,
single-shot; credited == balance + drawn per currency
and a bypass draw fails composed replay). The insurance slice of
the unallocated half of mint/redeem fees is now likewise
claimable into the fund itself (`insurance.py`
`claim_unallocated_insurance`, exposed by `composed.py`
journaled by slice like `draw`: the decided 80/20/0 split
of the cumulative unallocated half ever credited minus
the cumulative already claimed, sats on both sides and
the fund the recipient and the caller receives
nothing (who triggers it in production, at what
cadence and pay, is decided in DECISIONS.md section
17, below); unknown-currency and zero-claimable claims
refuse whole, a bypass claim fails composed replay, and
the claim does not gate on the 5% target -- reopening
the split at the target is governance). The keeper
remainder of the decided 1 bp roll fee is now likewise
claimable out of accrual per executing keeper
(`insurance.py` `claim_keeper_fees`, exposed by
`composed.py` journaled by slice like `draw`: roll and
step record an optional `keeper_id` -- None or a
non-empty string, anything else refusing whole before
anything accrues, books or journals -- and the
remainder credits that keeper's bucket, with no
identity (every pre-attribution journal entry included,
loading unchanged) counting as unattributed; a claim
moves one bucket's whole accrued remainder into its
paid ledger and the cumulative `keeper_paid_sats`,
credited == claimable + paid per bucket and per
currency, the buckets plus unattributed summing exactly
to the collective totals, and naming no keeper claims
only the unattributed bucket -- there is no collective
sweep of attributed accrual, so the pre-attribution
behaviour is preserved exactly where it applied. The
caller receives nothing and no amount argument exists,
so no partial claim exists (trigger, payee proof and
advisory cadence are DECISIONS.md section 17, below);
unknown-currency, malformed-identity and zero-claimable
claims refuse whole, a forged keeper identity or amount
fails replay even rechained, and a bypass claim fails
composed replay. Per-keeper credited/claimable/paid and
the known keeper ids are public reporting accessors
(`keeper_*_sats_for`, `keeper_ids`, mirrored by
`composed.py` via `_report`). The identity is a recorded
caller assertion, not an authenticated one here: who
may trigger a keeper's claim, what proves the payee
and at what cadence are decided in DECISIONS.md
section 17, below). The hedge-provider remainder of
the paid stability fee is now likewise claimable out
of accrual per hedge provider (`insurance.py`
`claim_hp_fees`, exposed by `composed.py` journaled by
slice like `draw`: redeem and a backstop swap record an
optional `hp_id` -- None or a non-empty string, anything
else refusing whole before anything accrues, books or
journals -- and the remainder credits that hedge
provider's bucket, with no identity (every
pre-attribution journal entry included, loading
unchanged) counting as unattributed; a claim moves one
bucket's whole accrued remainder into its paid ledger
and the cumulative `hp_paid_sats`, credited ==
claimable + paid per bucket and per currency, the
buckets plus unattributed summing exactly to the
collective totals, and naming no hedge provider claims
only the unattributed bucket -- there is no collective
sweep of attributed accrual, so the pre-attribution
behaviour is preserved exactly where it applied. The
caller receives nothing and no amount argument exists,
so no partial claim exists (trigger, payee proof and
advisory cadence are DECISIONS.md section 17, below);
unknown-currency, malformed-identity and zero-claimable
claims refuse whole, a forged hedge-provider identity
or amount fails replay even rechained, and a bypass
claim fails composed replay. Per-hedge-provider
credited/claimable/paid and the known hedge-provider
ids are public reporting accessors (`hp_*_sats_for`,
`hp_ids`, mirrored by `composed.py` via `_report`). The
identity is a recorded caller assertion, not an
authenticated one here: who may trigger a hedge
provider's claim, what proves the payee and at what
cadence are decided in DECISIONS.md section 17,
below). The LP slice of the
unallocated half of mint/redeem fees is now likewise
attributed to individual pool holders and claimable
per holder (DECISIONS.md section 13, internal council
2026-12-16, 3-0: a fee-per-share accumulator in sats
in `composed.py` only -- `insurance.py` learns no
shares, `amm.py` learns no sats -- credits each known
holder at the mint/redeem event, direct or backstop
leg, over total shares with locked genesis stranded;
pre-pool/out-of-pair increments go to an exact
unattributed bucket, never retro-attributed;
deposit/withdraw settle before adjusting reward debt,
so a late depositor earns zero of the past and an
exited holder keeps the claim; snapshot-at-claim --
a 9x flash deposit capturing 90% of the accumulated
US$ 8,000/yr slice in the section 8 scenario, exited
LPs at 0 -- and collective-until-rollup -- realized
LP APR 2.00% of 2.80%, just-in-time premium growing
-- were rejected, and wash mint/redeem pays 20 bp to
recapture at most 8 bp. `claim_unallocated_lp_for
(holder, currency)` claims the holder's whole
claimable through `insurance.py`'s internal partial
claim in the unchanged journal shape, journaled by
slice; the caller receives no sats, claimable moves
to the holder's paid ledger, and identity is a caller
assertion until authenticated identity/rollup. The
collective `claim_unallocated_lp(currency)` is
restricted to the exact unattributed bucket only --
never holder claimable, never the
locked-genesis/index-dust residual, which can still
attribute on later flow and strands; with no pool
ever opened the bucket is the whole outstanding slice
and the legacy collective claim is unchanged.
Conservation per currency: allocation == holder paid
+ holder claimable + unattributed + collective paid.
Unknown/malformed holder, unknown currency and
zero-claimable claims refuse whole, and a forged or
bypass claim fails composed replay even rechained). Sizing that
in-kind balance against supply is now likewise
designed and implemented as reporting only
(`insurance.py` `in_kind_coverage_bps` -- cents against
cents of the same currency, no price needed -- and
the hypothetical `coverage_bps_including_in_kind`,
mirrored by `composed.py` via `_report`; neither gates
any transition, claim, draw or target, and
`coverage_bps` still excludes in-kind -- section 12
below has since decided that exclusion is permanent:
in-kind counts zero and is never converted, with
`decided_coverage_bps` / `coverage_target_met` /
`coverage_shortfall_bps` / `in_kind_counted_cents`
mirrored by `composed.py` as the official figures). The cumulative
credited totals behind those claims are now likewise
public as reporting only (`insurance.py`
`keeper_credited_sats`, `hp_credited_sats`,
`unallocated_credited_sats` and
`unallocated_insurance_claimed_sats`, mirrored by
`composed.py` via `_report`: credited == claimable +
paid per currency, and for the unallocated half
credited == balance + insurance claimed + LP paid, so
conservation is externally auditable without the raw
balances dict; no transition, claim, draw or gate uses
them, and no cadence or authorization is invented or
implied). The fund's cumulative shortfall
history behind `draw_count` is now likewise public as
reporting only (`insurance.py` `drawn_sats`,
`uncovered_sats` and `stability_unpaid_sats`, mirrored
by `composed.py` via `_report`: drawn + uncovered ==
the sum of all `draw()` shortfalls per currency, the
uncovered total being the recorded pro-rata haircut
amount (its per-holder allocation is now decided and
computed reporting-only, DECISIONS.md section 18,
below), and stability unpaid the cumulative
payable-minus-paid at redeem/gap settlements -- never a
drawable obligation (section 19); no transition, claim,
draw or gate uses them). How much of the pool's LP
outstanding is claimable by known holders is now
likewise public as reporting only (`amm.py`
`lp_claimable_total`, summed over every known holder
including exited ones who no longer appear in
`lp_holders`, and `lp_unattributed`, the rest of LP
outstanding -- the stranded locked-genesis portion
plus accumulator rounding not yet attributed -- so
`lp_outstanding == lp_claimable_total +
lp_unattributed` per currency, mirrored by
`bound_amm.py` and by `composed.py` as
`pool_lp_claimable_total()` / `pool_lp_unattributed()`;
no transition, claim or gate uses them, and nothing
redistributes or sweeps the unattributed remainder --
no policy for the stranded locked portion is decided
or implied). What remains
named later slices: a protocol payout
only if a nonzero protocol budget is decided (the slice
is 0% today, so no claim mechanism exists); (who
triggers the insurance claim in production is now
decided, DECISIONS.md section 16, internal council
2026-12-16, 3-0 on who/pay/cadence and 2-1 against an
enforcement gate, risk dissenting: anyone,
permissionlessly and unpaid -- no bounty, no carve,
the caller still receives nothing -- the production
duty piggybacking on the re-centring keeper process,
checked when it evaluates a re-centring and at least
daily, due at 10,000 quote cents of claimable value
at the booked centre rate or a 30-day-old unclaimed
accrual, judged advisedly by
`insurance_claim_policy.py` via `insurance_claim_due`
/ `pool_insurance_claim_due` and gating nothing, so a
below-threshold claim at any age, during a breaker
included, still applies and whoever executes a
`draw_in_kind` claims first if needed; at the base
scenario the slice accrues about US$ 19.18/day, the
threshold binds every 5.2 days for about 70 claims/yr
costing US$ 7-70/yr at US$ 0.10-1.00 a claim, delay
costs no coverage because in-kind counts zero
(section 12), and spam is self-funded -- zero claims
refuse journaling nothing and each cent after the
first needs about 5 cents of swap fees; reopening at
the section 8 gate-2 review on measured transaction
cost, claim latency, draw usage and journal growth);
and the attributed claims' trigger, payee proof and
cadence are now likewise decided (DECISIONS.md section
17, internal council 2026-12-16, 3-0: the
executing-keeper roll remainder, the hedge-provider
stability remainder, the unallocated-LP holder slice,
the re-centring keeper bounty and the unallocated
insurance slice into the fund are triggered
permissionlessly and unpaid, whole-bucket only, the
caller controlling neither amount nor destination and
receiving nothing -- no bounty, which would skim the
beneficiary and invite farming; the beneficiary
normally self-triggers and bears the transaction cost,
and the unallocated-insurance claim piggybacks unpaid
on the re-centring keeper process like section 16,
except its sats count toward coverage once claimed.
Authentication binds identity to payout destination on
the rollup, not the per-claim trigger: the identity
ultimately is the destination/pubkey bound at or
before the first credit, registration/change needs a
domain-separated signature from the identity key plus
proof of control of the new destination under a
timelock/two-step change with cancellation, claims
during the window paying the old destination; an
unbound production claim refuses and stays claimable,
never moving to the paid ledger or the triggerer, and
unattributed buckets have no payee and stay until bound
or governance decides, legacy string buckets staying
paid-ledger-only until bound via an earning credential.
Signed self-claim only was rejected (hot key,
liveness/key-loss stranding, replay/phishing surface,
authenticates the string-binder not the earner), as was
an enforcement minimum (strands exit/wind-down dust, no
journaled age, legacy-shape forgery bypass); a
recipient-set minimum/opt-out is an allowed production
preference, not a protocol gate. Cadence is advisory
and gates nothing -- a below-threshold claim still
applies, journals/replay unchanged: due at 100,000
sats claimable for the sats claims (0.001 BTC, US$
47.50-90 across the paper/design BTC levels, around
the economics seat's US$ 50 where a US$ 0.10-1.00 claim
cost is 0.2-2%) or 5,000 quote cents of value at the
booked centre for the re-centring keeper, or at a
maximum unclaimed age of 30 days -- 365 days for the
unallocated-LP holder, because a 0.1% holder accrues
US$ 8/yr at base and forcing monthly claims burns over
12% -- judged by `attributed_claim_policy.py` via
`recentre_keeper_claim_due` /
`pool_recentre_keeper_claim_due` / `keeper_claim_due` /
`hp_claim_due` / `unallocated_insurance_claim_due` /
`unallocated_lp_claim_due_for`, age a caller assertion
and zero never due. At base the professionals reach
US$ 50 in 7.02 (roll keeper, US$ 2,600/yr) / 7.60 (10%
hedge provider, US$ 2,400/yr of US$ 24,000 total) /
13.04 days (re-centring bucket US$ 1,400/yr), monthly
US$ 216.67 / US$ 200 / US$ 116.67 with a US$ 1 claim at
0.46/0.50/0.86%; unallocated insurance accrues US$
2,000/yr (US$ 50 in 9.13 days, 40 claims/yr, piggyback
US$ 4-40/yr). Honest limits: the prototype cannot
enforce destination binding, so until the rollup
registry exists the claims are ledger moves not
payment, the earning-event identity is still a
caller-asserted string (upstream forgery/squatting
surface), and permissionless triggering can force
timing; reopening at the section 8 gate-2 review or
earlier on forced-claim harm, destination fraud, bloat
or inactive balances, threshold at 50-100x measured
transaction cost. Attribution itself remains section
13; flow that never used the pool is paid to pool
holders under the section 8 split as decided, with its
recorded objection -- section 13 attributes it, it
does not re-decide it).
The per-holder haircut allocation is now likewise
decided (DECISIONS.md section 18, internal council
2026-12-16, 3-0 on the rule, tie-break hash over
lexicographic 2-1 with the implementation seat's
dissent recorded: one draw's uncovered sats allocated
largest-remainder exact-sum over the event-time holder
snapshot -- floors `U * b_i // S`, the residual under
the holder count one sat each to the largest exact
remainders, ties by larger balance then ascending
SHA256 of `f"{draw_seq}\0{holder_id}"` -- so the
allocations sum to exactly U with every holder within
< 1 sat of exact, no minimum or exemption for tiny
holders; floor alone would leave the residual
unallocated (500 sats over 100,000 holders floors to 0
allocated, and splitting escapes it -- at 0.01 sat/cent
a 100,000-cent holder's exact 1,000 sats floors to 0
split 10,000 x 10 cents) and ceiling would
over-allocate 200x on that example, regressive on dust.
The snapshot is balances at the shortfall/draw event
summing exactly to the supply as at that draw, never
rescaled -- a later snapshot trades the loss to
uninformed buyers and rewards exiting first -- and the
amount is that one draw's explicit uncovered sats,
never above the currency's cumulative uncovered total,
so past haircuts are never retro-assigned. Reporting
only: no balance moves, no journal entry, no debit
(holders hold cents, not sats; enforcement if ever via
redemption scaling, never double-counted), computed by
`insurance.py` `allocate_haircut_sats` /
`haircut_allocation_sats`, mirrored by `composed.py`,
measurement in `simulate.py`. Honest limits: the
prototype cannot enforce or hash-commit the event-time
snapshot, and a forged snapshot redistributes the whole
haircut -- hence never debit on it; fractional
carry-forward is deferred (needs journaled state);
reopening at the section 8 gate-2 review or earlier if
debit/enforcement is designed, an authenticated
registry exists, or fractional carry is needed).
Draw / draw_in_kind authorization and proof are now
likewise decided (DECISIONS.md section 19, internal
council 2026-12-16, 2-1 on the contested points with
dissents recorded: the journaled gap event authorizes,
never a person -- permissionless unpaid trigger, caller
supplies only the obligation reference, currency/
amount/destination derived from the journal; the only
drawable sats obligation is the holder peg shortfall
of a gap settlement below the CET floor, owed =
ceil(burned * 10^8 / p1), 50 bps holder first-loss
deductible, shortfall = max(0, owed - total collateral
- deductible); `stability_unpaid` is not drawable
(circular, HP-income-securing, fabricable); covered
pays into the per-currency holder-settlement escrow,
never the caller, single-use, uncovered final;
`draw_in_kind` only after the sats draw, on the
uncovered residual in cents at the attested p1,
partial, single-shot, no conversion (section 12
stands); legacy asserted-amount entries load only as
exact history before the monotone cutover, and the
live asserted-amount API is gone. Implemented in
`engine.py` gap_settle, `insurance.py` and
`composed.py` by slice, measurement in `simulate.py`:
council vector shortfall 4,875,000 sats, 5%-target fund
covers 1,250,000, uncovered 3,625,000; EUR 10M supply /
EUR 500,000 fund covers a gap to -52.75% with the
deductible, haircuts 4.5% at -55% and 14.5% at -60%.
Honest limits: a false oracle print below the floor
fabricates an obligation, the section 18 snapshot is
unverifiable so escrow is a ledger not per-holder
payment, BTC correlation makes simultaneous obligations
likely, and obligations outside the gap enum have no
draw path by design).
The in-kind conversion/counting policy is now decided
(DECISIONS.md section 12, internal council 2026-12-16:
in-kind cents count ZERO toward coverage and the
500 bps target and are never converted into sats --
wrong-way risk, they are the insured currency's own
token, and every conversion path credits sats nobody
paid in, extracts vault collateral at a caller/oracle
price during a depeg, or burns supply no vault owns;
they are spent only in kind in the same currency via
`draw_in_kind`. Implemented as the official
`decided_coverage_bps` / `coverage_target_met` /
`coverage_shortfall_bps` / `in_kind_counted_cents`
accessors in `insurance.py`, mirrored by `composed.py`,
with the wrong-way measurement reproduced in
`simulate.py`; the hypothetical face accessors remain
reporting only. Who authorizes a `draw_in_kind` and
what obligation it pays are decided in section 19:
the uncovered residual of a journaled gap obligation,
after its sats draw).
The amm_rate window is now implemented as specified (the
5-minute TWAP of whitepaper section 5, enforced for
purpose `amm_rate` in attestation_v2, calm or
stress-fired, while settlement/roll/mint keep the
1-hour / 15-minute-stress rule). The re-centring cadence
is now decided (DECISIONS.md section 11, internal
council 2026-12-16: soft trigger clamp(50% of the CL
half-width, 15, 50) bps -- 25 bps at genesis -- 24 h
maximum centre age, 30 min minimum interval, a
fees-vs-cost guard on the soft trigger only, a hard
override at min(50, 75% of half-width) bps, and
stress-tier-only booking during breakers; implemented
as the pure judge `prototype/recentre_policy.py` with
the GBM measurement reproduced in `simulate.py`, wired
into the keeper path as an advisory judgement --
`BoundAmm.recentre_due()`, mirrored as
`ComposedKeeper.pool_recentre_due()`, derives the
centre, half-width, centre age and
booked-during-breaker flag from the pool itself and
journals nothing). Cadence enforcement is now decided
and implemented too (DECISIONS.md section 15, internal
council 2026-12-16, option B partial anti-abuse 3-0,
scope 2-1: `BoundAmm.recentre()` refuses pre-booking,
round unburned and nothing journaled, a `breaker_hold`
re-centring or an ordinary one inside the 30-minute
minimum interval below the hard threshold
min(50 bps, 75% of half-width); due reasons pay per
section 14, and `not_due` / `deferred_fees` at or past
the interval apply paying 0, preserving LP
self-service; replay re-judges current-shape entries,
legacy entries exempt; full enforcement and no
enforcement both rejected, reopening at the section 8
gate-2 review). Who pays
that keeper is now decided too (DECISIONS.md section
14, internal council 2026-12-16, unanimous: the LP
pays, through a pre-funded bucket carved at accrual
from the LP slice of swap fees -- genesis terms,
default 5% of the LP slice and a 200 quote-cent
bounty cap -- paid only on a due re-centring judged in
the bound layer from journaled inputs, the excess
staying in the bucket as breaker reserve because swap
fees are zero during a breaker; the 80/20/0 fee split
is unchanged, the carve sits inside the LP slice, and
the insurance timeline is untouched. Implemented in
`amm.py`/`bound_amm.py`/`composed.py` with the
measurement in `simulate.py`). Authenticating the
keeper identity and authorizing the keeper claim's
cadence are decided in section 17 above (destination
binding on the rollup; advisory cadence, no gate);
cadence enforcement itself is decided and implemented
(section 15 above). The Phase 4 per-currency supply-cap
ladder (ROADMAP.md Phases 3-4) is now likewise designed
and implemented locally (`prototype/cap_ladder.py`) and
wired opt-in into the composed mint path (2026-12-16:
a handed-in clean-start ladder gates mint and the
backstop mint leg on caller-supplied USD-equivalent
figures, journaled and re-judged on replay; prototype
code, not Phase 3's immutable mainnet cap, whose audits
and mainnet remain future and owner-gated): its
labelled design choices -- "6 months" as half a 365-day
year, clean clock restarting at the post-mortem, one
tier per promotion, no demotion -- are reopenable
implementation choices recorded in the module, awaiting
no one. Nothing here waits on the owner today.

## Honest limits of this material

Standalone designs on one illustrative pool (the hybrid
reserve split itself is section 9's sweep, with its own
recorded limits); one oracle rate (1.08) and one
toxic-flow shape (a single EUR 400,000 sell); volume
scenarios are scenarios, not forecasts; LP APR is gross
of toxic-flow losses, re-centring costs, and gas;
years-to-target isolates the swap-fee share as stated
above. Simulation and design only: no token, no
deployment, no real funds.
