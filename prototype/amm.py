# SFD Phase 2 emulated hybrid AMM (whitepaper section 4.5).
#
# Why this module exists. The hybrid AMM design was decided by
# the project owner on 2026-12-07 (WHITEPAPER.md section 4.5,
# on the simulate.py shoot-out evidence): oracle-re-centred
# concentrated liquidity (CL) as the primary execution path --
# cheapest in range, with a hard stop against toxic flow -- a
# stableswap-style stableswap pool as fallback for trades larger
# than the CL range, and the mint/redeem path (section 4.1,
# engine.py) as the final backstop. Until now that design was
# simulation numbers and prose; this module is the emulated
# pool itself, under the only-us-and-code rule.
#
# The pool, for one currency pair (base, quote):
# - The oracle rate is an exact rational, rate_num / rate_den
#   quote cents per base cent (EUR/USD 1.08 is 108/100). It is
#   the CL range centre and the stableswap peg scaling.
# - The CL sub-pool is one a concentrated-liquidity AMM design-v3-style position over the
#   range [centre / (1 + r), centre * (1 + r)] with
#   r = cl_range_bps / 10000, matching simulate.py
#   (PA = ORACLE / 1.001, PB = ORACLE * 1.001 at 10 bps). It
#   fills only up to the range edge -- the hard stop -- and
#   any remainder routes to the stableswap sub-pool.
# - The stableswap sub-pool is the the stableswap design invariant over
#   price-scaled balances (base scaled by the oracle rate, as
#   in simulate.py), solved by Newton iteration in Decimal.
# - A swap routes CL first, remainder stableswap, and is
#   atomic: it is quoted in full first, and if the combined
#   pools cannot fill it or the net output is below the
#   caller's minimum, AmmError is raised and nothing mutates
#   (no partial fill). That refusal is the handoff point to
#   the mint/redeem backstop; wiring the engine in as that
#   backstop is router.py, not this module.
# - The swap fee is 0.05% (5 bps, section 4.2), taken from the
#   gross output, floored, and credited to a recorded fee
#   balance in the output currency. The fee-recipient split
#   was decided by the council on 2026-12-16 and revised the
#   same day on composed-pool evidence (DECISIONS.md
#   section 8, superseding section 7): 80% LP / 20% insurance
#   fund / 0% protocol, until the insurance fund reaches its
#   5%-of-supply target, when the split is reopened (the
#   recorded candidate is 100/0/0 with a 4% resume trigger);
#   the protocol slice stays 0 until a named budget exists. fee_split_balances allocates the
#   cumulative swap fees per currency on that split (exact
#   sum, rounding remainder to the insurance fund); the
#   recentre rounding dust in the fee balance is not a swap
#   fee and stays unallocated. The LP slice is paid out at
#   pool level (claim_lp_fees, below) and so is the
#   insurance slice (claim_insurance_fees, below); the
#   protocol slice is 0% by the same decision, so it has
#   no claim mechanism -- one would always refuse -- and
#   stays an outstanding balance of zero until a nonzero
#   protocol budget is decided, whose payout would then
#   be a later slice (fee_claim_balances). Inside the LP
#   slice, the re-centring keeper is paid by the LP
#   (DECISIONS.md section 14): a pre-funded bucket is
#   carved from the LP slice at accrual time -- genesis
#   terms, default 5% of the LP slice (= 4% of total
#   swap fees) with a 200 quote-cent bounty cap per due
#   re-centring -- because the LP is the beneficiary of
#   a fresh centre, the insurance fund covers the
#   holder's peg rather than LP loss, and the protocol
#   slice stays 0 under the section 8 gate. The bucket
#   is pre-funded, not pay-as-you-go from recent fees,
#   because during a breaker swap fees are zero exactly
#   when the stress re-centring that reopens the pool
#   (section 10) most needs paying; excess above the
#   cap stays in the bucket as that breaker reserve.
#   All balances and amounts are integer cents; outputs
#   floor in the pool's favour and never exceed
#   reserves. A leg that would take input and pay zero cents
#   (dust) refuses the whole swap rather than eating the dust.
# - LP shares: the genesis reserves mint genesis shares --
#   floor(total genesis pool value in quote cents at the
#   oracle rate, exact rational) -- to genesis_lp_holder if
#   one is named, otherwise locked/unowned but counted in
#   total_shares, so later deposits are priced fairly and no
#   one can withdraw them. deposit(holder, base, quote)
#   allocates each currency between the CL and stableswap
#   sub-pools in proportion to each sub-pool's current share
#   of total pool value at the oracle rate (CL leg floored,
#   the rounding remainder -- dust -- goes to stableswap, so
#   allocations sum to the deposit exactly and value is
#   never created) and mints shares proportional to value
#   added over pool value before the deposit, floored; a
#   deposit minting zero shares refuses whole, as does one
#   whose allocation would push the CL position out of
#   range. withdraw(holder, shares) burns the shares and
#   pays the proportional slice of each sub-pool's reserves,
#   floored per sub-pool per currency (dust stays in the
#   pool). Withdraw itself never pays fees; the LP fee
#   claim is separate (next bullet), so exiting holders
#   keep their accrued claim and claim it afterwards. A
#   withdrawal that would leave either stableswap reserve
#   zero or both CL reserves zero refuses whole -- pool
#   closure / last-LP full exit is not designed. The
#   deposit allocation rule is emulation policy, not a
#   whitepaper rule.
# - LP fee claims: the LP slice of each swap fee accrues
#   to the holders of the shares outstanding at that
#   moment, pro-rata to shares, through a fee-per-share
#   accumulator per currency (LP_FEE_PER_SHARE_SCALE =
#   10^18 scaled cents per share). The amount accrued per
#   swap is the increment of the cumulative allocation --
#   split_fee_amount(cumulative after)["lp"] minus
#   split_fee_amount(cumulative before)["lp"] -- net of
#   the keeper carve increment (the increment of
#   floor(cumulative LP allocation * carve percent),
#   credited to the keeper bucket in the fee currency),
#   so the exact cumulative 80/20 allocation and the
#   cumulative-floor carve are preserved, never
#   re-rounded per swap, and nothing already accrued to
#   LPs is touched retroactively. A legacy genesis
#   journaled before section 14 carries no carve terms
#   and carves 0 forever for that pool. The denominator is total_shares,
#   locked genesis shares included: the locked portion
#   accrues to nobody and stays in the fee balance,
#   stranded exactly like the locked shares themselves
#   (an honest limit, below). Each known holder (the
#   genesis holder and every depositor, including after a
#   full exit) carries a settled claimable balance and a
#   reward debt per currency; deposit and withdraw first
#   settle pending accrual into the settled balance, then
#   adjust the debt for the share change, so a late
#   depositor earns nothing from past fees and accrual
#   before a second deposit is priced on the old shares
#   only. The sub-cent remainder of a settlement carries
#   in the reward debt toward the next cent; only a
#   permanent exit strands a fraction of a cent, inside
#   the LP outstanding balance. claim_lp_fees(holder)
#   pays the settled-plus-pending claim in kind per
#   currency, zeroes it, and reduces the fee balances by
#   exactly the payout -- the insurance/protocol slices
#   and the recentre dust are untouched -- journaled as a
#   claim_lp_fees entry. An unknown holder, or a known
#   holder whose total claimable is zero, refuses whole
#   and mutates and journals nothing. Accumulator
#   rounding dust stays inside LP outstanding, never
#   created or lost. Reporting only, lp_claimable_total
#   sums lp_claimable over every known holder (exited
#   holders included, though they no longer appear in
#   lp_holders) and lp_unattributed is the rest of LP
#   outstanding -- the stranded locked-genesis portion
#   plus accumulator rounding not yet attributed -- so
#   lp_outstanding == lp_claimable_total +
#   lp_unattributed is externally auditable per currency;
#   no transition, claim or gate uses either, and
#   nothing redistributes or sweeps the unattributed
#   remainder. This is the pool-level mechanism;
#   bound_amm.py exposes it as claim_lp_fees and the
#   composed keeper as claim_pool_lp_fees, delegating
#   unchanged and journaling by mirror/slice (the router
#   deliberately does not expose it -- no route to
#   choose), and no new economics is decided here -- the
#   split itself is DECISIONS.md section 8.
# - Insurance fee claims: claim_insurance_fees() pays the
#   outstanding insurance allocation -- the cumulative
#   split insurance minus insurance already paid, per
#   currency -- in kind (cents of each SAT currency),
#   reducing the fee balances by exactly the payout; the
#   LP slice, the protocol slice and the recentre dust
#   are untouched. It is journaled as a
#   claim_insurance_fees entry recording the payouts, the
#   cumulative insurance allocation they were computed
#   from and the post fee balances, which replay
#   recomputes exactly. Zero outstanding in both
#   currencies refuses whole and mutates and journals
#   nothing, so a second claim refuses until new swap
#   fees accrue (split rounding gives the insurance fund
#   the remainder, so even a 1-cent cumulative fee yields
#   a positive insurance allocation -- split_fee_amount
#   exactly, no threshold invented). The caller receives
#   nothing: the payout is to the insurance fund, so no
#   caller authorization is invented or needed -- anyone
#   may trigger it and no one can divert it, because the
#   amount and destination are fixed by the split.
#   bound_amm.py exposes it as claim_insurance_fees and
#   the composed keeper as claim_pool_insurance_fees,
#   delegating unchanged and journaling by mirror/slice;
#   the router deliberately does not expose it either
#   (no route to choose). Honest limit: the payout leaves
#   the pool in kind to insurance-fund custody;
#   converting it into, or crediting it to, the
#   sats-denominated per-currency fund in insurance.py
#   is NOT designed -- the units differ and no price is
#   invented here -- and remains a named later slice.
#   Who triggers the claim in production is decided
#   (section 16): anyone, permissionlessly, unpaid -- the
#   production duty piggybacks on the re-centring keeper
#   process at the cadence insurance_claim_policy.py
#   judges (10,000 quote cents of claimable value at the
#   centre rate, or a 30-day-old unclaimed accrual), with
#   no enforcement gate, so a claim below the threshold
#   still applies here exactly as before. Conservation,
#   per currency at all
#   times: fee balance = unallocated recentre dust +
#   insurance allocation - insurance paid + protocol
#   allocation + LP allocation - keeper carve
#   allocation - LP paid + keeper bucket + keeper
#   claimable total; and keeper carve allocation ==
#   bucket + claimable total + keeper paid, exact.
# - recentre(new rate) is the explicit re-centring action
#   (bound_amm.py supplies the rate from a booked round): the
#   CL range re-centres on the new oracle rate (the stableswap
#   peg scaling follows the same rate) and the CL reserves
#   rebalance to the new centre preserving pool value at the
#   new rate, rounding dust floored into the quote fee balance
#   so value is never created. Honestly: real re-centring is
#   LP withdraw/redeposit guarded by fees exceeding the cost
#   of moving (the a crypto-swap precedent, section 4.5);
#   this emulation rebalances ledger numbers, and the guard
#   threshold is not decided, so none is invented here.
#   Keeper bounty (section 14): recentre takes an
#   optional keeper_id and keeper_due_reason; only a due
#   reason (section 11 judge: breaker_stress,
#   hard_deviation, trigger, max_age) with a named
#   keeper pays, min(bucket value at the newly booked
#   centre rate, the genesis cap) allocated pro-rata
#   across bucket currencies by value share, floored
#   per currency with the remainder staying in the
#   bucket, credited to that keeper's claimable bucket
#   in kind. The due gate is for payout only, never for
#   the re-centring itself: a non-due reason, no reason
#   or keeper_id=None still re-centres, pays 0 and
#   preserves the bucket; a malformed keeper_id (the
#   insurance.py precedent: non-string/empty/bool) or
#   reason refuses whole before mutation/journaling.
#   Eligibility is judged in bound_amm.py from journaled
#   inputs and re-judged on its replay; at this unbound
#   layer the reason, like the rate, is a caller
#   assertion. claim_recentre_keeper_fees(keeper_id)
#   mirrors claim_lp_fees: pays the named keeper's
#   whole claimable bucket in kind, reducing the fee
#   balances exactly, zero/unknown/malformed refusing
#   whole, the caller receiving nothing beyond the
#   named bucket, never breaker-gated (it prices
#   nothing). bound_amm.py exposes both as
#   recentre(..., keeper_id=...) /
#   claim_recentre_keeper_fees and the composed keeper
#   as recentre_pool(..., keeper_id=...) /
#   claim_pool_recentre_keeper_fees, journaling by
#   mirror/slice; the router deliberately does not
#   expose them (no route to choose). Legacy recentre
#   entries load with keeper None and payout 0, the
#   bucket preserved.
#
# Genesis parameters, decided by the council on 2026-12-16
# (DECISIONS.md section 7) and revised the same day after a
# composed-pool re-examination with a stale centre
# (section 8, simulate.py "Pool re-examination"): for a
# major pair (EUR/USD, ~8% annual vol) stableswap
# amplification A = 25 and CL range 50 bps. The range is
# the adverse-selection dial -- expected toxic profit
# roughly halves per doubling of the range, while A barely
# moves composed flow -- and 25 bps bled more in the
# annualised LVR bound (3.13% of TVL/yr at a 15-minute
# centre lag) than the whole gross fee pool at 50x volume
# (2.50%). genesis_params_for_volatility() scales the
# range with the square of pair volatility (LVR grows with
# vol squared) and lowers A for volatile pairs; it is a
# genesis choice per pair, fixed in the journal -- the
# range never migrates inside a live pool. Both values are
# constructor defaults, still overridable by the caller;
# the journal records the values actually used, so a
# non-default genesis replays as itself. The reserve split
# between the sub-pools was decided by the same council on
# the same day (DECISIONS.md section 9, the reserve-split
# sweep in simulate.py): the CL sub-pool takes 50% of the
# genesis reserves of each currency by default --
# genesis_reserves() splits caller-supplied totals on that
# share (CL leg floored, exact remainder to stableswap) --
# and an explicit split still overrides, replaying as
# itself, because the constructor takes the four reserve
# amounts and the journal records them, not the share.
# A, the range and the split reopen together with measured
# centre lag / LVR / volume after launch. Every other open
# decision keeps the same discipline: this module decides
# none of them.
#
# The journal is self-contained evidence like engine.py's:
# a genesis entry records every constructor term (the genesis
# LP holder, null when locked, the genesis share count and
# the keeper carve/cap terms; a legacy genesis records no
# carve terms and carves 0 forever),
# each applied swap/recentre/deposit/withdraw/claim_lp_fees/
# claim_insurance_fees/claim_recentre_keeper_fees is
# hash-chained with its inputs (a recentre records the
# keeper_id, due reason, bounty and post bucket; a legacy
# recentre records none of them and pays 0), every amount
# and the post-state reserves and fee balances, and from_dict
# replays the journal recomputing every amount from the
# genesis terms -- a forged amount or fee fails to load even
# with the hash chain recomputed.
#
# Honest limits. Emulation in one process: balances are ledger
# numbers, there is no rollup, no token and no real funds. The
# CL side is a single position; real fragmented liquidity
# across many ranges is worse (the section 4.5 caveat). At
# this low level the oracle rate is caller-supplied; the
# binding to booked attestation rounds is bound_amm.py, which
# owns a pool and takes its genesis and every re-centring rate
# from a booked amm_rate round -- direct use of this module
# remains unbound. A = 25 and the 50 bp range are the
# decided major-pair genesis defaults (DECISIONS.md
# section 8), not measured optima; the fee split allocates
# swap fees 80/20/0 (LP/insurance/protocol), the LP slice
# is claimable through claim_lp_fees and the insurance
# slice through claim_insurance_fees, both above and
# through the bound layer and composed keeper, the
# protocol slice is 0% decided and has no claim
# mechanism (a nonzero budget's payout is a later
# slice), the insurance payout leaves in kind and is
# credited to the insurance.py in-kind cents ledger by
# composed.py (conversion into sats is not designed),
# the keeper bucket is carved from the LP slice only
# (section 14; at launch or near-zero fees it is empty,
# a due re-centring pays 0 and the LP self-service
# fallback is the honest answer -- re-centring
# frequency is vol-driven, not TVL-driven, so at small
# TVL no fee formula pays; keeper identity is a caller
# assertion here, not authenticated; who triggers its
# claim, what proves the payee and at what cadence are
# decided in section 17 -- permissionless and unpaid,
# authentication binding identity to payout destination
# on the rollup, due advisedly at 5,000 quote cents of
# claimable value at the booked centre or a 30-day-old
# accrual, judged in bound_amm.py/composed.py and
# gating nothing),
# the locked genesis portion of LP
# fees accrues to nobody and stays stranded in the fee
# balance, and withdraw does not pay fees; LP
# deposit/withdraw, the LP fee claim and the insurance
# fee claim are exposed
# through bound_amm.py, the pool-owning layer, and
# through the composed keeper (the router routes swaps
# only and deliberately does not expose them), with no
# pool closure or last-LP full exit and locked genesis
# shares when no genesis holder is named; the mint/redeem
# backstop is wired in router.py, not here -- refusal is
# where it takes over. The stableswap leg refuses only when
# its output would drain the output reserve; short of that
# it degrades by
# draining exactly as section 4.5 describes, so the caller's
# minimum output is the practical guard. Signet/test design
# only: no mainnet, no token, no real funds.

import copy
import hashlib
import json
import math
from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR, localcontext
from fractions import Fraction

AMM_VERSION = 1
AMM_KIND = "sfd_amm"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-amm-v1\n"

SWAP_FEE_BPS = 5  # 0.05%, whitepaper section 4.2
SS_GENESIS_MAX_IMBALANCE_BPS = 100  # G6 cross-leg guard

# Class-B (daily-fixing only) terms, DECISIONS.md section
# 27 (SOL-04/C4/G4/M3, decided by measurement): the pool
# pauses swaps/deposits in the weekend window and whenever
# its centre fixing is over 30 h old (so Monday stays
# paused until a fresh fixing recentres it, and holidays
# pause by themselves); weekdays the trader pays a
# staleness fee growing with sqrt(centre age); and the
# pool is born wide (CL >= 200 bps, A <= 10) instead of
# widening live LP terms for the weekend. Withdrawals and
# claims never pause: they price nothing.
CLASS_B_MAX_CENTRE_AGE_SECONDS = 30 * 3600
CLASS_B_STALENESS_BPS_PER_SQRT_DAY = 50
CLASS_B_MIN_CL_RANGE_BPS = 200
CLASS_B_MAX_SS_AMPLIFICATION = 10

def class_b_fee_bps(centre_age_seconds):
    """SWAP_FEE_BPS + ceil(50 * sqrt(age / 1 day)), exact
    integer arithmetic (DECISIONS.md section 27)."""
    if not _is_int(centre_age_seconds) or centre_age_seconds < 0:
        raise AmmError("centre_age_seconds is not a non-negative integer")
    scaled = CLASS_B_STALENESS_BPS_PER_SQRT_DAY ** 2 \
        * centre_age_seconds
    root = math.isqrt(scaled // 86400)
    while root * root * 86400 < scaled:
        root += 1
    return SWAP_FEE_BPS + root

def weekend_window(now):
    """[Fri 21:30, Sun 22:30) UTC (TASK-10/M3)."""
    day, secs = divmod(now, 86400)
    weekday = (day + 3) % 7  # Mon=0; 1970-01-01 Thu
    return (weekday == 4 and secs >= 21*3600+1800) or weekday == 5 \
        or (weekday == 6 and secs < 22*3600+1800)

# Genesis defaults and fee split, decided by the council on
# 2026-12-16 and revised the same day (DECISIONS.md
# section 8, superseding section 7). Defaults are for a
# major pair (~8% annual vol); other pairs take
# genesis_params_for_volatility() at genesis. The protocol
# slice is 0 until a named budget exists; reopening the
# split at the fund target is a new decision, not a silent
# edit of these constants.
GENESIS_CL_RANGE_BPS = 50
GENESIS_SS_AMPLIFICATION = 25
# CL share of genesis reserves, per currency, decided by
# the council on 2026-12-16 (DECISIONS.md section 9) on
# the reserve-split sweep in simulate.py. A genesis
# default, not a live-pool invariant: flow, deposits and
# withdrawals move the realised split, and an explicit
# caller split overrides it (see genesis_reserves).
GENESIS_CL_RESERVE_SHARE_PERCENT = 50
FEE_SPLIT_LP_PERCENT = 80
FEE_SPLIT_INSURANCE_PERCENT = 20
FEE_SPLIT_PROTOCOL_PERCENT = 0

# Re-centring keeper pay, decided by the internal council
# on 2026-12-16 (DECISIONS.md section 14, closing the
# keeper-pay item sections 8/10/11 left open): the LP
# pays, because the LP is the beneficiary of a fresh
# centre (a stale centre is LVR against LP margin; the
# insurance fund covers the holder's peg, not LP loss;
# the protocol slice stays 0 under the section 8 gate).
# A pre-funded bucket is carved from the LP slice of
# each swap fee at accrual time -- genesis terms, so a
# pool's carve never changes mid-life: by default 5% of
# the LP slice (= 4% of total swap fees) and a bounty
# cap of 200 quote cents per due re-centring. The
# bucket is pre-funded rather than pay-as-you-go from
# recent fees because during a breaker swap fees are
# zero, exactly when the stress re-centring that
# reopens the pool (section 10) most needs paying;
# excess above the cap stays in the bucket as that
# breaker reserve. A legacy genesis journaled before
# this decision carries no carve terms and carves 0
# forever for that pool (module header).
GENESIS_RECENTRE_KEEPER_CARVE_PERCENT = 5
GENESIS_RECENTRE_KEEPER_BOUNTY_CAP_QUOTE_CENTS = 200

# Due reasons recentre_policy.judge can return (section
# 11 cadence). A bounty pays only on a due reason; the
# due gate is for payout only, never for the
# re-centring itself. The reason is judged in
# bound_amm.py from journaled inputs and re-judged on
# its replay; at this unbound layer the reason, like
# the rate, is a caller assertion (module header).
RECENTRE_KEEPER_DUE_REASONS = ("breaker_stress",
                               "hard_deviation", "trigger",
                               "max_age")
RECENTRE_KEEPER_NOT_DUE_REASONS = ("breaker_hold",
                                   "min_interval",
                                   "deferred_fees", "not_due")

# LP fee-per-share accumulator scale: the per-currency
# index counts scaled cents per share (module header), so
# one cent per share is 10^18 index units and the flooring
# dust per accrual is far below one cent for any pool
# whose share count is far below 10^18. Python integers
# are unbounded, so the scale costs nothing here; it is
# fixed in code, not a journal term, because replay
# recomputes accrual with the same scale -- changing it
# would change recomputed claim payouts and old journals
# with claim entries would fail to load, which is the
# correct strict-writer behaviour for a changed mechanism.
LP_FEE_PER_SHARE_SCALE = 10 ** 18

# Reference pair volatility the genesis defaults are tuned
# to: EUR/USD at ~8% annualised, in bps.
REFERENCE_VOL_BPS = 800


def genesis_params_for_volatility(annual_vol_bps):
    """(ss_amplification, cl_range_bps) genesis terms for a
    pair with the given annualised realised volatility, in
    bps (800 = 8%), per DECISIONS.md section 8.

    The range scales with vol squared -- adverse-selection
    loss grows with vol squared and falls with the range,
    so range = 50 * (vol/8%)^2 holds the LVR bound roughly
    constant across pairs -- floored at 25 bps and capped
    at 200 bps. The cap is a listing warning, not a
    solution: above ~11% vol the council recorded that a
    5 bp swap fee may not pay the LP at any range, and the
    pair needs a fee decision before listing. A is 25, or
    10 above 11% vol, where the fallback leg's tail subsidy
    grows fastest. This is a genesis choice, journaled
    like any explicit term; a live pool's range never
    migrates (re-tiering is a new pool or a reopening)."""
    if not _is_int(annual_vol_bps) or annual_vol_bps <= 0:
        raise AmmError(
            "annual_vol_bps is not a positive integer")
    # round(50 * vol^2 / 800^2) in exact integer arithmetic
    scaled = (50 * annual_vol_bps * annual_vol_bps
              + REFERENCE_VOL_BPS ** 2 // 2) \
        // REFERENCE_VOL_BPS ** 2
    cl_range_bps = min(200, max(25, scaled))
    ss_amplification = 10 if annual_vol_bps > 1100 else 25
    return ss_amplification, cl_range_bps


def split_fee_amount(total):
    """Allocate a cumulative fee amount on the decided
    split (DECISIONS.md section 8): LP and protocol floored
    at their percents, the insurance fund takes the
    remainder, so the parts always sum to the total exactly
    and rounding dust accrues to the fund. Used for the
    swap-fee stack here and, via insurance.py, for the
    unallocated half of mint/redeem fees -- one split, one
    implementation."""
    lp = total * FEE_SPLIT_LP_PERCENT // 100
    protocol = total * FEE_SPLIT_PROTOCOL_PERCENT // 100
    return {"lp": lp, "insurance": total - lp - protocol,
            "protocol": protocol}


def genesis_reserves(total_base_cents, total_quote_cents,
                     cl_share_percent=
                     GENESIS_CL_RESERVE_SHARE_PERCENT):
    """Split genesis reserve totals between the sub-pools:
    (cl_base_cents, cl_quote_cents, ss_base_cents,
    ss_quote_cents), ready to pass to HybridAmm (or to the
    bound/composed open calls, which take the four amounts
    as explicit terms and journal them).

    The CL leg takes cl_share_percent of each currency,
    floored; the stableswap leg takes the exact remainder,
    so the legs sum to the totals per currency exactly and
    no cent is created or lost -- the same floor/remainder
    discipline as deposit allocation and the fee split.
    The default share is the council-decided 50%
    (DECISIONS.md section 9); an explicit share overrides
    it and the resulting pool replays as itself, because
    the journal records the four amounts, not the share.

    Strict validation, refusing whole (AmmError, nothing
    computed): totals must be positive integers (bool is
    not an integer here, as everywhere in this module) and
    the share an integer in [1, 99] -- 0 and 100 are
    refused because each would zero one sub-pool, and a
    hybrid pool with an empty leg is not this design (the
    constructor refuses zero stableswap reserves and an
    empty CL pool anyway; refusing here names the actual
    mistake). A split whose flooring would still zero any
    of the four legs (dust totals) is refused for the same
    reason."""
    for name, value in (("total_base_cents", total_base_cents),
                        ("total_quote_cents", total_quote_cents)):
        if not _is_int(value) or value <= 0:
            raise AmmError(f"{name} is not a positive integer")
    if not _is_int(cl_share_percent) \
            or not 1 <= cl_share_percent <= 99:
        raise AmmError(
            "cl_share_percent is not an integer in [1, 99]; "
            "0 and 100 would zero a sub-pool")
    cl_base = total_base_cents * cl_share_percent // 100
    cl_quote = total_quote_cents * cl_share_percent // 100
    ss_base = total_base_cents - cl_base
    ss_quote = total_quote_cents - cl_quote
    if 0 in (cl_base, cl_quote, ss_base, ss_quote):
        raise AmmError(
            "genesis totals are too small for this share: "
            "flooring would zero a sub-pool leg")
    return cl_base, cl_quote, ss_base, ss_quote

BASE_TO_QUOTE = "base_to_quote"
QUOTE_TO_BASE = "quote_to_base"
_DIRECTIONS = (BASE_TO_QUOTE, QUOTE_TO_BASE)

_GENESIS_FIELDS = {"seq", "prev_hash", "kind", "base_currency",
                   "quote_currency", "oracle_rate_num",
                   "oracle_rate_den", "cl_base_cents",
                   "cl_quote_cents", "cl_range_bps",
                   "ss_base_cents", "ss_quote_cents",
                   "ss_amplification", "genesis_lp_holder",
                   "genesis_shares",
                   "recentre_keeper_carve_percent",
                   "recentre_keeper_bounty_cap_quote_cents",
                   "entry_hash"}
# Pre-section-14 genesis entries carry no keeper carve
# terms; only that exact legacy shape loads without
# them, and such a pool carves 0 forever (header).
_LEGACY_GENESIS_FIELDS = _GENESIS_FIELDS - {
    "recentre_keeper_carve_percent",
    "recentre_keeper_bounty_cap_quote_cents"}
_SWAP_FIELDS = {"seq", "prev_hash", "kind", "direction",
                "amount_in_cents", "min_amount_out_cents",
                "cl_in_cents", "cl_out_cents", "ss_in_cents",
                "ss_out_cents", "gross_out_cents", "fee_cents",
                "net_out_cents", "cl_base_cents", "cl_quote_cents",
                "ss_base_cents", "ss_quote_cents", "fee_base_cents",
                "fee_quote_cents", "entry_hash"}
_RECENTRE_FIELDS = {"seq", "prev_hash", "kind", "old_rate_num",
                    "old_rate_den", "new_rate_num", "new_rate_den",
                    "old_cl_base_cents", "old_cl_quote_cents",
                    "new_cl_base_cents", "new_cl_quote_cents",
                    "dust_fee_quote_cents", "fee_base_cents",
                    "fee_quote_cents", "keeper_id",
                    "keeper_due_reason",
                    "keeper_bounty_base_cents",
                    "keeper_bounty_quote_cents",
                    "keeper_bucket_base_cents",
                    "keeper_bucket_quote_cents", "entry_hash"}
# Pre-section-14 recentre entries record no keeper and
# pay no bounty; only that exact legacy shape loads
# without the keeper fields (keeper None, payout 0,
# bucket preserved).
_LEGACY_RECENTRE_FIELDS = _RECENTRE_FIELDS - {
    "keeper_id", "keeper_due_reason",
    "keeper_bounty_base_cents", "keeper_bounty_quote_cents",
    "keeper_bucket_base_cents", "keeper_bucket_quote_cents"}
_DEPOSIT_FIELDS = {"seq", "prev_hash", "kind", "holder",
                   "base_cents", "quote_cents",
                   "cl_base_deposit_cents",
                   "cl_quote_deposit_cents",
                   "ss_base_deposit_cents",
                   "ss_quote_deposit_cents", "shares_minted",
                   "holder_shares", "total_shares",
                   "cl_base_cents", "cl_quote_cents",
                   "ss_base_cents", "ss_quote_cents",
                   "fee_base_cents", "fee_quote_cents",
                   "entry_hash"}
_WITHDRAW_FIELDS = {"seq", "prev_hash", "kind", "holder",
                    "shares", "cl_base_payout_cents",
                    "cl_quote_payout_cents",
                    "ss_base_payout_cents",
                    "ss_quote_payout_cents", "base_payout_cents",
                    "quote_payout_cents", "holder_shares",
                    "total_shares", "cl_base_cents",
                    "cl_quote_cents", "ss_base_cents",
                    "ss_quote_cents", "fee_base_cents",
                    "fee_quote_cents", "entry_hash"}
_CLAIM_LP_FEES_FIELDS = {"seq", "prev_hash", "kind", "holder",
                         "base_payout_cents",
                         "quote_payout_cents", "holder_shares",
                         "total_shares", "fee_base_cents",
                         "fee_quote_cents", "entry_hash"}
_CLAIM_INSURANCE_FEES_FIELDS = {
    "seq", "prev_hash", "kind", "base_payout_cents",
    "quote_payout_cents", "base_insurance_allocation_cents",
    "quote_insurance_allocation_cents", "fee_base_cents",
    "fee_quote_cents", "entry_hash"}
_CLAIM_RECENTRE_KEEPER_FEES_FIELDS = {
    "seq", "prev_hash", "kind", "keeper_id",
    "base_payout_cents", "quote_payout_cents",
    "fee_base_cents", "fee_quote_cents", "entry_hash"}
_FIELDS = {"genesis": (_GENESIS_FIELDS, _LEGACY_GENESIS_FIELDS,
                       _GENESIS_FIELDS | {"daily_fixing_pair",
                                          "weekend_surcharge_bps"},
                       _GENESIS_FIELDS | {"daily_fixing_pair",
                                          "weekend_surcharge_bps",
                                          "feed_class",
                                          "centre_fixing_at"}),
           "swap": (_SWAP_FIELDS, _SWAP_FIELDS | {"now", "fee_bps"}),
           "recentre": (_RECENTRE_FIELDS,
                        _LEGACY_RECENTRE_FIELDS,
                        _RECENTRE_FIELDS | {"fixing_at"}),
           "deposit": (_DEPOSIT_FIELDS,
                       _DEPOSIT_FIELDS | {"now"}),
           "withdraw": (_WITHDRAW_FIELDS,),
           "claim_lp_fees": (_CLAIM_LP_FEES_FIELDS,),
           "claim_insurance_fees":
               (_CLAIM_INSURANCE_FEES_FIELDS,),
           "claim_recentre_keeper_fees":
               (_CLAIM_RECENTRE_KEEPER_FEES_FIELDS,)}


def validate_id(value):
    """SOL-12.4 single id rule: non-empty, no surrounding
    whitespace (whitespace-only refused)."""
    return isinstance(value, str) and bool(value.strip()) \
        and value == value.strip()


class AmmError(Exception):
    """Caller error, a swap the pools cannot fill (the
    mint/redeem backstop handoff), or unloadable AMM state.
    A refused swap mutates nothing."""


@dataclass(frozen=True)
class SwapQuote:
    """One fully priced swap. quote() returns this with
    journal_seq None; swap() returns the identical amounts
    with the journal seq and entry of the applied swap."""

    direction: str
    input_currency: str
    output_currency: str
    amount_in_cents: int
    cl_in_cents: int
    cl_out_cents: int
    ss_in_cents: int
    ss_out_cents: int
    gross_out_cents: int
    fee_cents: int
    net_out_cents: int
    journal_seq: int | None = None
    entry: dict | None = None
    now: int | None = None
    fee_bps: int = SWAP_FEE_BPS


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _floor_cents(value):
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


class HybridAmm:
    """Emulated hybrid CL + stableswap pool for one pair.

    Reserves are integer cents. oracle_rate_num /
    oracle_rate_den is the oracle rate in quote cents per base
    cent. cl_range_bps and ss_amplification default to the
    council-decided major-pair genesis values (50 bps,
    A = 25; DECISIONS.md section 8) and stay overridable
    per pool.
    Positive CL reserves always describe some single position
    in range -- centred only when balanced at the oracle rate,
    at an edge when one side is zero; both-zero is refused.
    The stableswap reserves must both be positive."""

    def __init__(self, base_currency, quote_currency, *,
                 oracle_rate_num, oracle_rate_den,
                 cl_base_cents, cl_quote_cents,
                 cl_range_bps=GENESIS_CL_RANGE_BPS,
                 ss_base_cents, ss_quote_cents,
                 ss_amplification=GENESIS_SS_AMPLIFICATION,
                 genesis_lp_holder=None,
                 recentre_keeper_carve_percent=
                 GENESIS_RECENTRE_KEEPER_CARVE_PERCENT,
                 recentre_keeper_bounty_cap_quote_cents=
                 GENESIS_RECENTRE_KEEPER_BOUNTY_CAP_QUOTE_CENTS,
                 daily_fixing_pair=False,
                 weekend_surcharge_bps=0,
                 feed_class=None, centre_fixing_at=None):
        # Keeper carve terms (DECISIONS.md section 14):
        # both None is the legacy genesis -- no terms
        # journaled, carve 0 forever for that pool, the
        # shape pre-decision journals replay as. Exactly
        # one None is a caller bug and refuses. Otherwise
        # the carve is a percent of the LP slice in
        # [0, 100] and the cap a non-negative quote-cent
        # amount; a cap of 0 pays no bounty ever and the
        # bucket accumulates as reserve with no release
        # designed, an explicit genesis choice.
        if (recentre_keeper_carve_percent is None) != (
                recentre_keeper_bounty_cap_quote_cents
                is None):
            raise AmmError(
                "recentre keeper carve percent and bounty "
                "cap come as a pair (both None is the "
                "legacy genesis) or not at all")
        self._legacy_genesis = \
            recentre_keeper_carve_percent is None
        if self._legacy_genesis:
            recentre_keeper_carve_percent = 0
            recentre_keeper_bounty_cap_quote_cents = 0
        if not _is_int(recentre_keeper_carve_percent) \
                or not 0 <= recentre_keeper_carve_percent \
                <= 100:
            raise AmmError(
                "recentre_keeper_carve_percent is not an "
                "integer in [0, 100]")
        if not _is_int(
                recentre_keeper_bounty_cap_quote_cents) \
                or recentre_keeper_bounty_cap_quote_cents < 0:
            raise AmmError(
                "recentre_keeper_bounty_cap_quote_cents is "
                "not a non-negative integer")
        self._keeper_carve_percent = \
            recentre_keeper_carve_percent
        self._keeper_bounty_cap_quote_cents = \
            recentre_keeper_bounty_cap_quote_cents
        for name, currency in (("base_currency", base_currency),
                               ("quote_currency", quote_currency)):
            if not isinstance(currency, str) or not currency:
                raise AmmError(f"{name} is not a non-empty string")
        if base_currency == quote_currency:
            raise AmmError("base and quote currencies are the same")
        self._check_rate(oracle_rate_num, oracle_rate_den)
        for name, value in (("cl_base_cents", cl_base_cents),
                            ("cl_quote_cents", cl_quote_cents),
                            ("ss_base_cents", ss_base_cents),
                            ("ss_quote_cents", ss_quote_cents)):
            if not _is_int(value) or value < 0:
                raise AmmError(f"{name} is not a non-negative integer")
        if ss_base_cents == 0 or ss_quote_cents == 0:
            raise AmmError(
                "stableswap reserves must both be positive; a "
                "drained side has no invariant to quote from")
        if not _is_int(cl_range_bps) \
                or not 1 <= cl_range_bps < 10_000:
            raise AmmError(
                "cl_range_bps is not an integer in [1, 10000)")
        if not _is_int(ss_amplification) or ss_amplification <= 0:
            raise AmmError("ss_amplification is not a positive integer")
        if genesis_lp_holder is not None and (
                not isinstance(genesis_lp_holder, str)
                or not genesis_lp_holder.strip()
                or genesis_lp_holder != genesis_lp_holder.strip()):
            raise AmmError(
                "genesis_lp_holder is not None or a non-empty string")
        if not isinstance(daily_fixing_pair, bool) \
                or not _is_int(weekend_surcharge_bps) \
                or weekend_surcharge_bps not in (0,) + tuple(range(25, 51)) \
                or (weekend_surcharge_bps and not daily_fixing_pair):
            raise AmmError("weekend_surcharge_bps must be 0 or 25-50 "
                           "on a daily-fixing pair")
        # G6: SS genesis near oracle balance; the measured
        # 262,344-cent cross-leg round trip needed 40M/10M SS.
        bv = ss_base_cents * oracle_rate_num
        qv = ss_quote_cents * oracle_rate_den
        if abs(bv - qv) * 10_000 > SS_GENESIS_MAX_IMBALANCE_BPS * max(bv, qv):
            raise AmmError("stableswap genesis reserves are over "
                           "100 bps from oracle balance; cross-leg "
                           "arbitrage genesis refused (G6)")
        # Feed class (section 27): "A" has a live leg and
        # never carries fixing terms; "B" is daily-fixing
        # only, born wide, no weekend surcharge (it pauses
        # instead), and names the genesis fixing time.
        # None is the legacy/unclassified pool, unchanged.
        if feed_class not in (None, "A", "B"):
            raise AmmError('feed_class is not None, "A" or "B"')
        if feed_class == "B":
            if weekend_surcharge_bps or not _is_int(centre_fixing_at) \
                    or centre_fixing_at < 0 \
                    or cl_range_bps < CLASS_B_MIN_CL_RANGE_BPS \
                    or ss_amplification > CLASS_B_MAX_SS_AMPLIFICATION:
                raise AmmError(
                    "class-B pool requires centre_fixing_at, "
                    "cl_range_bps >= 200, ss_amplification <= 10 "
                    "and no weekend surcharge (it pauses; "
                    "DECISIONS.md section 27)")
            daily_fixing_pair = True
        elif centre_fixing_at is not None or (feed_class == "A"
                and (daily_fixing_pair or weekend_surcharge_bps)):
            raise AmmError(
                "fixing terms belong to a class-B pool only; "
                "a class-A pool has a live leg (section 27)")
        self._feed_class = feed_class
        self._centre_fixing_at = centre_fixing_at
        self._daily_fixing_pair = daily_fixing_pair
        self._weekend_surcharge_bps = weekend_surcharge_bps
        self._base_currency = base_currency
        self._quote_currency = quote_currency
        self._rate_num = oracle_rate_num
        self._rate_den = oracle_rate_den
        self._cl = [cl_base_cents, cl_quote_cents]   # [base, quote]
        self._ss = [ss_base_cents, ss_quote_cents]
        self._range_bps = cl_range_bps
        self._amplification = ss_amplification
        self._fees = [0, 0]                         # [base, quote]
        self._swap_fees = [0, 0]   # swap fees only, no dust
        self._journal = []
        # Genesis CL position must sit inside its own range.
        self._cl_liquidity(self._cl, self._rate())
        # Genesis shares: floor(total genesis pool value in
        # quote cents at the oracle rate). The stableswap
        # quote reserve is positive, so this is at least 1.
        # Locked (unowned) when no holder is named, but always
        # counted in total_shares (module header).
        genesis_shares = self._value_scaled(
            cl_base_cents + ss_base_cents,
            cl_quote_cents + ss_quote_cents) // oracle_rate_den
        self._genesis_lp_holder = genesis_lp_holder
        self._locked_shares = genesis_shares \
            if genesis_lp_holder is None else 0
        self._lp_shares = {} if genesis_lp_holder is None \
            else {genesis_lp_holder: genesis_shares}
        self._total_shares = genesis_shares
        # LP fee claims (module header): per-currency
        # fee-per-share index, cumulative LP payouts, and
        # per-holder settled claimable / reward debt, each
        # [base, quote]. A holder is known to the claim
        # mechanism exactly when present in these dicts:
        # the genesis holder from here, every depositor
        # from their first deposit, kept after a full exit
        # so the accrued claim stays claimable.
        self._lp_fee_per_share = [0, 0]
        self._lp_fees_paid = [0, 0]
        self._insurance_fees_paid = [0, 0]
        # Re-centring keeper bucket (section 14): cents
        # carved from the LP slice and not yet paid as a
        # bounty, per currency; per-keeper claimable
        # bounty credited at a due re-centring, in kind;
        # cumulative keeper payouts claimed out. The
        # cumulative carve allocation is derived from
        # the cumulative LP allocation (accessors), so
        # allocation == bucket + claimable + paid holds
        # per currency by construction.
        self._keeper_bucket = [0, 0]
        self._keeper_claimable = {}
        self._keeper_fees_paid = [0, 0]
        self._lp_claimable_stored = {}
        self._lp_reward_debt = {}
        if genesis_lp_holder is not None:
            self._lp_claimable_stored[genesis_lp_holder] = [0, 0]
            self._lp_reward_debt[genesis_lp_holder] = [0, 0]
        genesis = {
            "kind": "genesis", "base_currency": base_currency,
            "quote_currency": quote_currency,
            "oracle_rate_num": oracle_rate_num,
            "oracle_rate_den": oracle_rate_den,
            "cl_base_cents": cl_base_cents,
            "cl_quote_cents": cl_quote_cents,
            "cl_range_bps": cl_range_bps,
            "ss_base_cents": ss_base_cents,
            "ss_quote_cents": ss_quote_cents,
            "ss_amplification": ss_amplification,
            "genesis_lp_holder": genesis_lp_holder,
            "genesis_shares": genesis_shares}
        if not self._legacy_genesis:
            genesis.update({
                "recentre_keeper_carve_percent":
                    self._keeper_carve_percent,
                "recentre_keeper_bounty_cap_quote_cents":
                    self._keeper_bounty_cap_quote_cents})
        if daily_fixing_pair or weekend_surcharge_bps or feed_class:
            genesis.update(daily_fixing_pair=daily_fixing_pair,
                           weekend_surcharge_bps=weekend_surcharge_bps)
            if feed_class:
                genesis.update(feed_class=feed_class,
                               centre_fixing_at=centre_fixing_at)
        self._append(genesis)

    # -- accessors ---------------------------------------------------

    @property
    def base_currency(self):
        return self._base_currency

    @property
    def quote_currency(self):
        return self._quote_currency

    @property
    def oracle_rate(self):
        """(numerator, denominator): quote cents per base cent.
        Also the CL range centre and stableswap peg scaling."""
        return (self._rate_num, self._rate_den)

    @property
    def cl_range_bps(self):
        return self._range_bps

    @property
    def ss_amplification(self):
        return self._amplification

    @property
    def cl_reserves(self):
        return {self._base_currency: self._cl[0], self._quote_currency: self._cl[1]}

    @property
    def ss_reserves(self):
        return {self._base_currency: self._ss[0], self._quote_currency: self._ss[1]}

    @property
    def fee_balances(self):
        return {self._base_currency: self._fees[0], self._quote_currency: self._fees[1]}

    @property
    def swap_fee_balances(self):
        """Cumulative swap fees per currency, excluding the
        recentre rounding dust in fee_balances."""
        return {self._base_currency: self._swap_fees[0],
                self._quote_currency: self._swap_fees[1]}

    @property
    def fee_split_balances(self):
        """{currency: {lp, insurance, protocol}} cumulative
        allocation of the cumulative swap fees on the
        decided split (DECISIONS.md section 8). Derived
        from the journaled fee totals, so replay recomputes
        it. Cumulative means paid LP/insurance claims are
        not subtracted here; fee_claim_balances is the
        paid/outstanding view (module header)."""
        return {currency: split_fee_amount(total)
                for currency, total
                in self.swap_fee_balances.items()}

    @property
    def genesis_lp_holder(self):
        """Named genesis LP holder, or None when the genesis
        shares are locked/unowned."""
        return self._genesis_lp_holder

    @property
    def total_shares(self):
        """All LP shares, locked genesis shares included."""
        return self._total_shares

    @property
    def locked_shares(self):
        """Genesis shares no one owns or can withdraw (zero
        when a genesis holder was named)."""
        return self._locked_shares

    @property
    def lp_holders(self):
        """{holder: shares} for holders with a positive
        balance; locked shares appear under no holder."""
        return dict(self._lp_shares)

    def lp_shares(self, holder):
        """Shares held by holder; zero for an unknown holder."""
        if not isinstance(holder, str) or not holder:
            raise AmmError("holder is not a non-empty string")
        return self._lp_shares.get(holder, 0)

    def _keeper_allocation(self, idx):
        """Cumulative keeper carve for one currency: the
        carve percent of the cumulative LP allocation,
        floored -- the cumulative-floor discipline of
        split_fee_amount, so per-swap increments are
        exact and replay-recomputable and nothing
        already accrued to LPs is touched
        retroactively."""
        lp = split_fee_amount(self._swap_fees[idx])["lp"]
        return lp * self._keeper_carve_percent // 100

    @property
    def fee_claim_balances(self):
        """{currency: {lp_paid, lp_outstanding,
        insurance_paid, insurance_outstanding,
        protocol_outstanding, recentre_keeper_allocation,
        recentre_keeper_bucket,
        recentre_keeper_claimable,
        recentre_keeper_paid}}: the paid/outstanding
        view of the fee split. lp_paid is what
        claim_lp_fees has paid out in that currency;
        lp_outstanding is the cumulative LP allocation
        net of the keeper carve (section 14) minus
        lp_paid (it includes every holder's unclaimed
        accrual, the stranded locked-genesis portion
        and accumulator rounding dust); insurance_paid
        is what claim_insurance_fees has paid out and
        insurance_outstanding the cumulative insurance
        allocation minus insurance_paid; the protocol
        outstanding balance is its cumulative allocation
        (0% decided, no claim mechanism -- module
        header). The keeper figures are the cumulative
        carve allocation and its exact decomposition
        bucket + claimable (total over keepers) + paid.
        Conservation per currency: fee balance =
        recentre dust + lp_outstanding +
        insurance_outstanding + protocol_outstanding +
        recentre_keeper_bucket +
        recentre_keeper_claimable."""
        balances = {}
        for currency, split in self.fee_split_balances.items():
            idx = 0 if currency == self._base_currency else 1
            keeper_allocation = self._keeper_allocation(idx)
            balances[currency] = {
                "lp_paid": self._lp_fees_paid[idx],
                "lp_outstanding":
                    split["lp"] - keeper_allocation
                    - self._lp_fees_paid[idx],
                "insurance_paid":
                    self._insurance_fees_paid[idx],
                "insurance_outstanding":
                    split["insurance"]
                    - self._insurance_fees_paid[idx],
                "protocol_outstanding": split["protocol"],
                "recentre_keeper_allocation":
                    keeper_allocation,
                "recentre_keeper_bucket":
                    self._keeper_bucket[idx],
                "recentre_keeper_claimable": sum(
                    claimable[idx] for claimable
                    in self._keeper_claimable.values()),
                "recentre_keeper_paid":
                    self._keeper_fees_paid[idx]}
        return balances

    @property
    def recentre_keeper_carve_percent(self):
        """Genesis carve term: percent of the LP slice
        of each swap fee carved into the keeper bucket
        (0 for a legacy genesis; section 14)."""
        return self._keeper_carve_percent

    @property
    def recentre_keeper_bounty_cap_quote_cents(self):
        """Genesis bounty cap term, in quote cents per
        due re-centring (0 for a legacy genesis)."""
        return self._keeper_bounty_cap_quote_cents

    @property
    def recentre_keeper_bucket(self):
        """{currency: cents} pre-funded keeper bucket
        not yet paid as a bounty -- the breaker reserve
        (section 14)."""
        return {self._base_currency: self._keeper_bucket[0],
                self._quote_currency: self._keeper_bucket[1]}

    @property
    def recentre_keeper_allocation(self):
        """{currency: cents} cumulative carve allocation;
        == bucket + claimable total + paid per
        currency."""
        return {currency: self._keeper_allocation(idx)
                for idx, currency in enumerate(
                    (self._base_currency,
                     self._quote_currency))}

    @property
    def recentre_keeper_claimable_total(self):
        """{currency: cents} bounty credited to keepers
        and not yet claimed, summed over keepers."""
        return {currency: claims[
                    "recentre_keeper_claimable"]
                for currency, claims
                in self.fee_claim_balances.items()}

    @property
    def recentre_keeper_paid(self):
        """{currency: cents} cumulative bounty claimed
        out by keepers."""
        return {self._base_currency:
                    self._keeper_fees_paid[0],
                self._quote_currency:
                    self._keeper_fees_paid[1]}

    @property
    def recentre_keeper_ids(self):
        """Sorted keeper ids with a claimable bucket
        (credited a positive bounty; a keeper whose
        bounties were all zero is not registered)."""
        return tuple(sorted(self._keeper_claimable))

    def recentre_keeper_claimable(self, keeper_id):
        """{currency: cents} the keeper could claim now,
        in kind. A malformed keeper_id, or a keeper
        never credited a positive bounty, refuses --
        an unknown keeper is not read as zero (the
        lp_claimable rule)."""
        self._check_keeper_id(keeper_id, required=True)
        claimable = self._keeper_claimable.get(keeper_id)
        if claimable is None:
            raise AmmError(
                f"unknown re-centring keeper {keeper_id!r}: "
                "never credited a bounty in this pool")
        return {self._base_currency: claimable[0],
                self._quote_currency: claimable[1]}

    @property
    def insurance_claimable(self):
        """{currency: cents} claim_insurance_fees would pay
        now: the cumulative insurance allocation minus
        insurance already paid, per currency."""
        return {currency: claims["insurance_outstanding"]
                for currency, claims
                in self.fee_claim_balances.items()}

    def lp_claimable(self, holder):
        """{currency: cents} the holder could claim now:
        settled claimable plus pending accrual, per
        currency. The holder must be known to the claim
        mechanism (genesis holder or a past depositor,
        including after a full exit); an unknown holder
        refuses, mutating nothing."""
        self._check_known_claim_holder(holder)
        pending = self._lp_pending(holder)
        stored = self._lp_claimable_stored[holder]
        return {self._base_currency: stored[0] + pending[0],
                self._quote_currency: stored[1] + pending[1]}

    @property
    def lp_claimable_total(self):
        """{currency: cents} sum of lp_claimable over every
        holder known to the claim mechanism -- the genesis
        holder and every past depositor, including holders
        who have fully exited and so no longer appear in
        lp_holders. Reporting only: no transition, claim
        or gate uses it, and it decides nothing about the
        remainder (lp_unattributed)."""
        totals = [0, 0]
        for holder, stored in self._lp_claimable_stored.items():
            pending = self._lp_pending(holder)
            totals[0] += stored[0] + pending[0]
            totals[1] += stored[1] + pending[1]
        return {self._base_currency: totals[0],
                self._quote_currency: totals[1]}

    @property
    def lp_unattributed(self):
        """{currency: cents} LP outstanding not currently
        claimable by any known holder: lp_outstanding
        minus lp_claimable_total, so the identity
        lp_outstanding == lp_claimable_total +
        lp_unattributed holds per currency. It is the
        locked-genesis portion (stranded like the locked
        shares) plus accumulator rounding not yet
        attributed to a holder, which later fees may still
        attribute. Reporting only: nothing redistributes,
        sweeps or gates on it, and no policy for the
        stranded portion is decided or implied."""
        claims = self.fee_claim_balances
        totals = self.lp_claimable_total
        return {currency: claims[currency]["lp_outstanding"]
                - totals[currency]
                for currency in totals}

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    @property
    def feed_class(self):
        return self._feed_class

    @property
    def centre_fixing_at(self):
        return self._centre_fixing_at

    def _require_fixing_fresh(self, action, now):
        """Class-B pause (section 27), fail-closed. Returns
        the centre age in seconds; other pools return None.
        A missing/backwards now, the weekend window, or a
        fixing over 30 h old refuses whole -- Monday and
        holidays stay paused until a fresh fixing
        recentres the pool. Withdrawals/claims never call
        this: they price nothing."""
        if self._feed_class != "B":
            return None
        if not _is_int(now) or now < self._centre_fixing_at:
            raise AmmError(
                f"class-B {action} requires now at or after "
                "the centre fixing; refusing fail-closed")
        if weekend_window(now):
            raise AmmError(
                f"class-B {action} paused in the weekend "
                "window [Fri 21:30, Sun 22:30) UTC: no "
                "fixing exists to quote from (section 27); "
                "withdrawals and claims stay open")
        age = now - self._centre_fixing_at
        if age > CLASS_B_MAX_CENTRE_AGE_SECONDS:
            raise AmmError(
                f"class-B {action} paused: centre fixing is "
                f"{age} s old, over the 30 h cap; a fresh "
                "fixing re-centring resumes it (section 27)")
        return age

    # -- quoting -------------------------------------------------------

    def quote(self, direction, amount_in_cents, *,
              min_amount_out_cents=0, now=None):
        """Price a swap in full, mutating nothing. Raises
        AmmError exactly where swap() would refuse."""
        return self._quote(direction, amount_in_cents,
                           min_amount_out_cents, now=now)

    def _quote(self, direction, amount_in_cents, min_amount_out_cents,
               now=None):
        if direction not in _DIRECTIONS:
            raise AmmError(
                f"direction {direction!r} is not one of {_DIRECTIONS}")
        if not _is_int(amount_in_cents) or amount_in_cents <= 0:
            raise AmmError("amount_in_cents is not a positive integer")
        if not _is_int(min_amount_out_cents) \
                or min_amount_out_cents < 0:
            raise AmmError(
                "min_amount_out_cents is not a non-negative integer")
        age = self._require_fixing_fresh("swap", now)
        cl_in, cl_out = self._cl_quote(direction, amount_in_cents)
        ss_in = amount_in_cents - cl_in
        ss_out = self._ss_quote(direction, ss_in) if ss_in else 0
        for leg, leg_in, leg_out in (("CL", cl_in, cl_out),
                                     ("stableswap", ss_in, ss_out)):
            if leg_in > 0 and leg_out == 0:
                raise AmmError(
                    f"{leg} leg would take {leg_in} cents and pay "
                    "zero; refusing the dust swap whole")
        gross = cl_out + ss_out
        fee_bps = SWAP_FEE_BPS
        if age is not None:
            fee_bps = class_b_fee_bps(age)
        if self._weekend_surcharge_bps:
            if not _is_int(now) or now < 0:
                raise AmmError("weekend-surcharge pool requires now")
            if weekend_window(now):
                fee_bps += self._weekend_surcharge_bps
        fee = gross * fee_bps // 10_000
        net = gross - fee
        if net < min_amount_out_cents:
            raise AmmError(
                f"net output {net} cents is below the caller's "
                f"minimum {min_amount_out_cents}; refusing whole "
                "(mint/redeem backstop handoff)")
        base_in = direction == BASE_TO_QUOTE
        return SwapQuote(
            direction=direction,
            input_currency=self._base_currency if base_in else self._quote_currency,
            output_currency=self._quote_currency if base_in else self._base_currency,
            amount_in_cents=amount_in_cents, cl_in_cents=cl_in,
            cl_out_cents=cl_out, ss_in_cents=ss_in,
            ss_out_cents=ss_out, gross_out_cents=gross,
            fee_cents=fee, net_out_cents=net, now=now, fee_bps=fee_bps)

    def _value_scaled(self, base_cents, quote_cents):
        """Exact value in quote cents times rate_den:
        quote + base * rate_num / rate_den, scaled by rate_den
        so every LP ratio below is exact integer arithmetic."""
        return quote_cents * self._rate_den \
            + base_cents * self._rate_num

    def _rate(self):
        with localcontext() as ctx:
            ctx.prec = 60
            return Decimal(self._rate_num) / Decimal(self._rate_den)

    def _cl_bounds(self, rate):
        r = Decimal(self._range_bps) / Decimal(10_000)
        return rate / (1 + r), rate * (1 + r)   # pa, pb

    def _cl_liquidity(self, reserves, rate):
        """(L, sqrt(pa), sqrt(pb)) for the single CL position,
        from its reserves. Raises if the implied price lies
        outside [pa, pb] (no such position exists)."""
        x, y = reserves
        if x == 0 and y == 0:
            raise AmmError("CL pool holds nothing on either side")
        with localcontext() as ctx:
            ctx.prec = 60
            pa, pb = self._cl_bounds(rate)
            a, b = pa.sqrt(), pb.sqrt()
            if x == 0:
                liquidity = Decimal(y) / (b - a)
            elif y == 0:
                liquidity = Decimal(x) / (1 / a - 1 / b)
            else:
                # (x + L/b)(y + L*a) = L^2, positive root.
                lin = a * x + Decimal(y) / b
                disc = lin * lin \
                    + 4 * (1 - a / b) * Decimal(x) * Decimal(y)
                liquidity = (lin + disc.sqrt()) / (2 * (1 - a / b))
            price = (Decimal(y) + liquidity * a) \
                / (Decimal(x) + liquidity / b)
            if price < pa * (1 - Decimal("1e-12")) \
                    or price > pb * (1 + Decimal("1e-12")):
                raise AmmError(
                    "CL reserves imply a price outside the range; "
                    "no single position holds them")
            return liquidity, a, b

    def _cl_quote(self, direction, amount_in_cents):
        """(fill_in, gross_out): fills up to the range edge --
        the hard stop -- and no further."""
        x, y = self._cl
        with localcontext() as ctx:
            ctx.prec = 60
            liquidity, a, b = self._cl_liquidity(self._cl, self._rate())
            if direction == BASE_TO_QUOTE:
                capacity = _floor_cents(
                    liquidity * (1 / a - 1 / b) - x)
                fill = min(amount_in_cents, max(capacity, 0))
                if fill == 0:
                    return 0, 0
                y_new = liquidity * liquidity \
                    / (x + fill + liquidity / b) - liquidity * a
                out = _floor_cents(Decimal(y) - y_new)
                return fill, min(max(out, 0), y)
            capacity = _floor_cents(liquidity * (b - a) - y)
            fill = min(amount_in_cents, max(capacity, 0))
            if fill == 0:
                return 0, 0
            x_new = liquidity * liquidity \
                / (y + fill + liquidity * a) - liquidity / b
            out = _floor_cents(Decimal(x) - x_new)
            return fill, min(max(out, 0), x)

    def _ss_quote(self, direction, amount_in_cents):
        """Gross output of the stableswap leg. Raises AmmError
        if the output would drain the output reserve (the
        combined pools cannot fill: backstop handoff)."""
        x, y = self._ss
        if x == 0 or y == 0:
            raise AmmError(
                "stableswap pool is drained on one side and "
                "cannot quote (mint/redeem backstop handoff)")
        with localcontext() as ctx:
            ctx.prec = 60
            rate = self._rate()
            xp = [Decimal(x) * rate, Decimal(y)]
            invariant = self._ss_get_d(xp)
            if direction == BASE_TO_QUOTE:
                xp_in = [Decimal(x + amount_in_cents) * rate,
                         Decimal(y)]
                remaining = self._ss_get_y(xp_in, invariant, 1)
                reserve = y
            else:
                xp_in = [Decimal(x) * rate,
                         Decimal(y + amount_in_cents)]
                remaining = self._ss_get_y(xp_in, invariant, 0) / rate
                reserve = x
            # The output side must still hold at least one cent
            # after the leg, checked before flooring: short of
            # that the reserve is insufficient and the pool
            # would be left with no invariant to quote from.
            if remaining < 1:
                raise AmmError(
                    "stableswap output would drain the output "
                    "reserve; the combined pools cannot fill this "
                    "swap (mint/redeem backstop handoff)")
            out = _floor_cents(Decimal(reserve) - remaining)
        if out < 0 or out >= reserve:
            raise AmmError(
                "stableswap output would drain the output "
                "reserve; the combined pools cannot fill this "
                "swap (mint/redeem backstop handoff)")
        return out

    def _ss_get_d(self, xp):
        # the stableswap design invariant D for two coins, as in simulate.py.
        ann = Decimal(self._amplification * 4)
        total = sum(xp)
        invariant = total
        for _ in range(255):
            d_p = invariant
            for value in xp:
                d_p = d_p * invariant / (value * 2)
            previous = invariant
            invariant = (ann * total + d_p * 2) * invariant \
                / ((ann - 1) * invariant + 3 * d_p)
            if abs(invariant - previous) \
                    <= max(Decimal("1e-30"), invariant * Decimal("1e-40")):
                return invariant
        raise AmmError("stableswap invariant did not converge")

    def _ss_get_y(self, xp, invariant, j):
        # Scaled balance of coin j after the input leg, holding
        # D fixed, as in simulate.py.
        ann = Decimal(self._amplification * 4)
        c = invariant
        s_ = Decimal(0)
        for k in range(2):
            if k == j:
                continue
            s_ += xp[k]
            c = c * invariant / (xp[k] * 2)
        c = c * invariant / (2 * ann)
        b = s_ + invariant / ann
        y = invariant
        for _ in range(255):
            denominator = 2 * y + b - invariant
            if denominator <= 0:
                raise AmmError(
                    "stableswap output would drain the output "
                    "reserve; the combined pools cannot fill "
                    "this swap (mint/redeem backstop handoff)")
            previous = y
            y = (y * y + c) / denominator
            if abs(y - previous) \
                    <= max(Decimal("1e-30"), y * Decimal("1e-40")):
                return y
        raise AmmError("stableswap output did not converge")

    # -- transitions ---------------------------------------------------

    def swap(self, direction, amount_in_cents, *,
             min_amount_out_cents=0, now=None):
        """Apply a swap atomically or refuse it whole. Returns
        the SwapQuote with its journal seq and entry."""
        priced = self._quote(direction, amount_in_cents,
                             min_amount_out_cents, now=now)
        entry = self._apply_swap(priced, min_amount_out_cents)
        return SwapQuote(
            **{**priced.__dict__, "journal_seq": entry["seq"],
               "entry": copy.deepcopy(entry)})

    def _apply_swap(self, priced, min_amount_out_cents):
        in_idx = 0 if priced.direction == BASE_TO_QUOTE else 1
        out_idx = 1 - in_idx
        self._cl[in_idx] += priced.cl_in_cents
        self._cl[out_idx] -= priced.cl_out_cents
        self._ss[in_idx] += priced.ss_in_cents
        self._ss[out_idx] -= priced.ss_out_cents
        self._fees[out_idx] += priced.fee_cents
        # LP accrual (module header): the increment of the
        # cumulative LP allocation, net of the keeper
        # carve increment (section 14: the carve is taken
        # from the LP slice at accrual time, cumulative-
        # floored like the split, and credited to the
        # pre-funded bucket in the fee currency), spread
        # over total_shares (locked genesis shares
        # included, their portion stranded) into the
        # fee-per-share index.
        lp_before = split_fee_amount(
            self._swap_fees[out_idx])["lp"]
        carve_before = lp_before \
            * self._keeper_carve_percent // 100
        self._swap_fees[out_idx] += priced.fee_cents
        lp_after = split_fee_amount(
            self._swap_fees[out_idx])["lp"]
        carve_increment = lp_after \
            * self._keeper_carve_percent // 100 - carve_before
        self._keeper_bucket[out_idx] += carve_increment
        lp_increment = lp_after - lp_before - carve_increment
        if lp_increment:
            self._lp_fee_per_share[out_idx] += \
                lp_increment * LP_FEE_PER_SHARE_SCALE \
                // self._total_shares
        body = {
            "kind": "swap", "direction": priced.direction,
            "amount_in_cents": priced.amount_in_cents,
            "min_amount_out_cents": min_amount_out_cents,
            "cl_in_cents": priced.cl_in_cents,
            "cl_out_cents": priced.cl_out_cents,
            "ss_in_cents": priced.ss_in_cents,
            "ss_out_cents": priced.ss_out_cents,
            "gross_out_cents": priced.gross_out_cents,
            "fee_cents": priced.fee_cents,
            "net_out_cents": priced.net_out_cents,
            "cl_base_cents": self._cl[0],
            "cl_quote_cents": self._cl[1],
            "ss_base_cents": self._ss[0],
            "ss_quote_cents": self._ss[1],
            "fee_base_cents": self._fees[0],
            "fee_quote_cents": self._fees[1]}
        if self._weekend_surcharge_bps or self._feed_class == "B":
            body.update(now=priced.now, fee_bps=priced.fee_bps)
        return self._append(body)

    # -- LP shares -----------------------------------------------------

    @staticmethod
    def _check_holder(holder):
        if not validate_id(holder):
            raise AmmError("holder is not a non-empty string")

    @staticmethod
    def _check_keeper_id(keeper_id, required=False):
        # insurance.py keeper_id precedent: None is
        # unattributed (no bounty), anything else must
        # be a non-empty string; bool/non-string/empty/
        # whitespace-only refuses whole before any
        # mutation or journaling. A claim requires a
        # named keeper: no unattributed bucket exists.
        if keeper_id is None and not required:
            return
        if not isinstance(keeper_id, str) \
                or not keeper_id.strip():
            raise AmmError(
                f"keeper_id {keeper_id!r} is not "
                + ("a non-empty string"
                   if required else
                   "None (no bounty) or a non-empty "
                   "string")
                + "; refusing whole before mutating or "
                "journaling anything")

    def deposit(self, holder, base_cents, quote_cents, *, now=None):
        """Deposit base/quote cents; mint and return LP shares
        (module header for the allocation and pricing rules).
        Any refusal mutates nothing."""
        self._check_holder(holder)
        for name, value in (("base_cents", base_cents),
                            ("quote_cents", quote_cents)):
            if not _is_int(value) or value < 0:
                raise AmmError(f"{name} is not a non-negative integer")
        if base_cents == 0 and quote_cents == 0:
            raise AmmError("deposit is zero on both sides")
        # Class B: shares priced at a stale fixing are a
        # synthetic swap at that price, so deposits pause
        # with swaps (section 27, the section 10 rule).
        self._require_fixing_fresh("deposit", now)
        cl_value = self._value_scaled(*self._cl)
        ss_value = self._value_scaled(*self._ss)
        pool_value = cl_value + ss_value
        # Each currency splits by sub-pool value share; the CL
        # leg floors and the remainder (dust) goes to
        # stableswap, so the legs sum to the deposit exactly.
        cl_alloc = [base_cents * cl_value // pool_value,
                    quote_cents * cl_value // pool_value]
        ss_alloc = [base_cents - cl_alloc[0],
                    quote_cents - cl_alloc[1]]
        minted = self._total_shares \
            * self._value_scaled(base_cents, quote_cents) \
            // pool_value
        if minted == 0:
            raise AmmError(
                "deposit would mint zero shares; refusing the "
                "dust deposit whole")
        new_cl = [self._cl[0] + cl_alloc[0],
                  self._cl[1] + cl_alloc[1]]
        new_ss = [self._ss[0] + ss_alloc[0],
                  self._ss[1] + ss_alloc[1]]
        # The enlarged CL position must still sit in range and
        # the stableswap sides stay positive; checked before
        # anything mutates.
        self._cl_liquidity(new_cl, self._rate())
        if new_ss[0] <= 0 or new_ss[1] <= 0:
            raise AmmError(
                "deposit would leave a stableswap side "
                "non-positive; refusing whole")
        # Fee claim (module header), after every refusal
        # check so a refused deposit registers and settles
        # nothing: settle pending accrual on the old shares
        # (a first-time depositor starts empty, earning
        # nothing from past fees), then charge the reward
        # debt for the minted shares at the current index.
        if holder not in self._lp_claimable_stored:
            self._lp_claimable_stored[holder] = [0, 0]
            self._lp_reward_debt[holder] = [0, 0]
        self._settle_lp_claim(holder)
        for idx in (0, 1):
            self._lp_reward_debt[holder][idx] += \
                minted * self._lp_fee_per_share[idx]
        self._cl, self._ss = new_cl, new_ss
        self._lp_shares[holder] = \
            self._lp_shares.get(holder, 0) + minted
        self._total_shares += minted
        body = {
            "kind": "deposit", "holder": holder,
            "base_cents": base_cents, "quote_cents": quote_cents,
            "cl_base_deposit_cents": cl_alloc[0],
            "cl_quote_deposit_cents": cl_alloc[1],
            "ss_base_deposit_cents": ss_alloc[0],
            "ss_quote_deposit_cents": ss_alloc[1],
            "shares_minted": minted,
            "holder_shares": self._lp_shares[holder],
            "total_shares": self._total_shares,
            "cl_base_cents": self._cl[0],
            "cl_quote_cents": self._cl[1],
            "ss_base_cents": self._ss[0],
            "ss_quote_cents": self._ss[1],
            "fee_base_cents": self._fees[0],
            "fee_quote_cents": self._fees[1]}
        if self._feed_class == "B":
            body["now"] = now
        self._append(body)
        return minted

    def withdraw(self, holder, shares):
        """Burn shares; return (base_cents, quote_cents) paid
        out -- the proportional slice of each sub-pool's
        reserves, floored, fees never included (module
        header). Any refusal mutates nothing."""
        self._check_holder(holder)
        if not _is_int(shares) or shares <= 0:
            raise AmmError("shares is not a positive integer")
        held = self._lp_shares.get(holder)
        if held is None:
            raise AmmError(f"unknown LP holder {holder!r}")
        if shares > held:
            raise AmmError(
                f"holder {holder!r} holds {held} shares, "
                f"cannot withdraw {shares}")
        total = self._total_shares
        cl_pay = [reserve * shares // total for reserve in self._cl]
        ss_pay = [reserve * shares // total for reserve in self._ss]
        payout = (cl_pay[0] + ss_pay[0], cl_pay[1] + ss_pay[1])
        if payout == (0, 0):
            raise AmmError(
                "withdrawal would pay zero on both sides; "
                "refusing the dust withdrawal whole")
        new_cl = [self._cl[0] - cl_pay[0],
                  self._cl[1] - cl_pay[1]]
        new_ss = [self._ss[0] - ss_pay[0],
                  self._ss[1] - ss_pay[1]]
        if new_ss[0] == 0 or new_ss[1] == 0 \
                or new_cl == [0, 0]:
            raise AmmError(
                "withdrawal would drain a stableswap side or "
                "empty the CL pool; pool closure / last-LP "
                "full exit is not designed, refusing whole")
        # The remaining CL position must still sit in range;
        # checked before anything mutates.
        self._cl_liquidity(new_cl, self._rate())
        # Fee claim (module header), after every refusal
        # check: settle pending accrual on the pre-burn
        # shares into the settled balance (kept even on a
        # full exit, claimable afterwards), then release
        # the reward debt of the burned shares.
        self._settle_lp_claim(holder)
        for idx in (0, 1):
            self._lp_reward_debt[holder][idx] -= \
                shares * self._lp_fee_per_share[idx]
        self._cl, self._ss = new_cl, new_ss
        if shares == held:
            del self._lp_shares[holder]
        else:
            self._lp_shares[holder] = held - shares
        self._total_shares -= shares
        self._append({
            "kind": "withdraw", "holder": holder,
            "shares": shares,
            "cl_base_payout_cents": cl_pay[0],
            "cl_quote_payout_cents": cl_pay[1],
            "ss_base_payout_cents": ss_pay[0],
            "ss_quote_payout_cents": ss_pay[1],
            "base_payout_cents": payout[0],
            "quote_payout_cents": payout[1],
            "holder_shares": self._lp_shares.get(holder, 0),
            "total_shares": self._total_shares,
            "cl_base_cents": self._cl[0],
            "cl_quote_cents": self._cl[1],
            "ss_base_cents": self._ss[0],
            "ss_quote_cents": self._ss[1],
            "fee_base_cents": self._fees[0],
            "fee_quote_cents": self._fees[1]})
        return payout

    # -- LP fee claims -------------------------------------------------

    def _check_known_claim_holder(self, holder):
        self._check_holder(holder)
        if holder not in self._lp_claimable_stored:
            raise AmmError(
                f"unknown LP fee claimant {holder!r}: not the "
                "genesis holder and never deposited")

    def _lp_pending(self, holder):
        """[base, quote] unsettled accrual: shares times the
        fee-per-share index minus reward debt, floored to
        whole cents. The sub-cent remainder stays in the
        debt (settlement charges only the whole cents paid
        into the settled balance), so it carries toward the
        next cent instead of being lost per settlement."""
        shares = self._lp_shares.get(holder, 0)
        debt = self._lp_reward_debt[holder]
        return [(shares * self._lp_fee_per_share[idx]
                 - debt[idx]) // LP_FEE_PER_SHARE_SCALE
                for idx in (0, 1)]

    def _settle_lp_claim(self, holder):
        """Move pending accrual into the settled claimable
        balance. Holder must be known; share changes adjust
        the reward debt separately (deposit/withdraw)."""
        pending = self._lp_pending(holder)
        for idx in (0, 1):
            self._lp_claimable_stored[holder][idx] += pending[idx]
            self._lp_reward_debt[holder][idx] += \
                pending[idx] * LP_FEE_PER_SHARE_SCALE

    def claim_lp_fees(self, holder):
        """Pay the holder's accrued LP fee claim in kind;
        return (base_cents, quote_cents). The fee balances
        drop by exactly the payout -- insurance/protocol
        slices and recentre dust are untouched -- and the
        claim zeroes (module header). An unknown holder, or
        a known holder with zero total claimable, refuses
        whole and mutates and journals nothing, so a second
        claim after a payout refuses until new fees accrue.
        Works after a full exit: the settled claim survives
        withdrawing every share."""
        self._check_known_claim_holder(holder)
        pending = self._lp_pending(holder)
        stored = self._lp_claimable_stored[holder]
        payout = [stored[0] + pending[0],
                  stored[1] + pending[1]]
        if payout == [0, 0]:
            raise AmmError(
                f"holder {holder!r} has no LP fees claimable; "
                "refusing the zero claim whole")
        self._settle_lp_claim(holder)
        for idx in (0, 1):
            self._lp_claimable_stored[holder][idx] = 0
            self._fees[idx] -= payout[idx]
            self._lp_fees_paid[idx] += payout[idx]
        self._append({
            "kind": "claim_lp_fees", "holder": holder,
            "base_payout_cents": payout[0],
            "quote_payout_cents": payout[1],
            "holder_shares": self._lp_shares.get(holder, 0),
            "total_shares": self._total_shares,
            "fee_base_cents": self._fees[0],
            "fee_quote_cents": self._fees[1]})
        return payout[0], payout[1]

    # -- insurance fee claims ------------------------------------------

    def claim_insurance_fees(self):
        """Pay the outstanding insurance allocation in kind;
        return (base_cents, quote_cents). The payout is
        the cumulative split insurance minus insurance
        already paid, per currency; the fee balances drop
        by exactly the payout -- the LP slice, the
        protocol slice and the recentre dust are untouched
        -- and the claim is journaled with the cumulative
        allocation it was computed from (module header).
        The caller receives nothing: the payout is to the
        insurance fund, so no caller authorization is
        invented or needed. Zero outstanding in both
        currencies refuses whole and mutates and journals
        nothing, so a second claim refuses until new swap
        fees accrue. The payout leaves the pool in kind;
        composed.py credits it to the insurance.py in-kind
        cents ledger (conversion into sats is not designed;
        module header)."""
        allocation = [split_fee_amount(total)["insurance"]
                      for total in self._swap_fees]
        payout = [allocation[idx]
                  - self._insurance_fees_paid[idx]
                  for idx in (0, 1)]
        if payout == [0, 0]:
            raise AmmError(
                "no insurance fees outstanding; refusing the "
                "zero claim whole")
        for idx in (0, 1):
            self._fees[idx] -= payout[idx]
            self._insurance_fees_paid[idx] += payout[idx]
        self._append({
            "kind": "claim_insurance_fees",
            "base_payout_cents": payout[0],
            "quote_payout_cents": payout[1],
            "base_insurance_allocation_cents": allocation[0],
            "quote_insurance_allocation_cents": allocation[1],
            "fee_base_cents": self._fees[0],
            "fee_quote_cents": self._fees[1]})
        return payout[0], payout[1]

    @staticmethod
    def _check_rate(rate_num, rate_den):
        if not _is_int(rate_num) or rate_num <= 0 \
                or not _is_int(rate_den) or rate_den <= 0:
            raise AmmError(
                "oracle rate is not a positive rational "
                "(numerator/denominator, quote cents per base cent)")

    def recentre(self, new_rate_num, new_rate_den, *,
                 keeper_id=None, keeper_due_reason=None,
                 fixing_at=None):
        """Re-centre the CL range (and stableswap peg) on a new
        oracle rate, rebalancing CL reserves to the new centre
        at preserved value. Returns the journal entry. The
        fees-exceed-cost guard of the real withdraw/redeposit
        is not decided and not invented here (module header).

        Keeper bounty (DECISIONS.md section 14): when
        keeper_id names the keeper who performed this
        re-centring and keeper_due_reason is a due reason
        (recentre_policy.judge, judged in bound_amm.py
        from journaled inputs -- at this unbound layer
        the reason, like the rate, is a caller
        assertion), a bounty of min(bucket value at the
        newly booked centre rate, the genesis cap) is
        allocated pro-rata across the bucket currencies,
        floored per currency with the remainder staying
        in the bucket, and credited to that keeper's
        claimable bucket in kind. The due gate is for
        payout only, never for the re-centring itself:
        a non-due reason, no reason, or keeper_id=None
        still re-centres, pays 0 and preserves the
        bucket (excess above the cap likewise stays, as
        the breaker reserve). A malformed keeper_id or
        reason refuses whole before anything mutates or
        journals."""
        self._check_rate(new_rate_num, new_rate_den)
        self._check_keeper_id(keeper_id)
        self._check_keeper_due_reason(keeper_due_reason)
        return copy.deepcopy(
            self._apply_recentre(new_rate_num, new_rate_den,
                                 keeper_id=keeper_id,
                                 keeper_due_reason=
                                 keeper_due_reason,
                                 fixing_at=fixing_at))

    @staticmethod
    def _check_keeper_due_reason(reason):
        if reason is not None and reason not in (
                RECENTRE_KEEPER_DUE_REASONS
                + RECENTRE_KEEPER_NOT_DUE_REASONS):
            raise AmmError(
                f"keeper_due_reason {reason!r} is not None "
                "or a recentre_policy.judge reason; "
                "refusing whole before mutating or "
                "journaling anything")

    def _keeper_bounty(self, new_rate_num, new_rate_den):
        """[base, quote] bounty cents for a due
        re-centring at the new centre rate (section
        14): min(bucket value at the new rate, cap) in
        quote cents, allocated pro-rata across bucket
        currencies by value share and floored per
        currency, so the flooring remainder and any
        excess above the cap stay in the bucket. Exact
        rational arithmetic: with bucket (b, q) and rate
        r = num/den quote per base, total value is
        q + b*r; the base payout is
        floor(bounty * b / total_value) base cents (the
        rate cancels) and the quote payout
        floor(bounty * q / total_value). A bucket worth
        at most the cap pays out whole, exactly."""
        bucket = self._keeper_bucket
        if bucket == [0, 0] \
                or self._keeper_bounty_cap_quote_cents == 0:
            return [0, 0]
        rate = Fraction(new_rate_num, new_rate_den)
        total_value = bucket[1] + bucket[0] * rate
        bounty_value = min(
            total_value,
            Fraction(self._keeper_bounty_cap_quote_cents))
        return [int(bounty_value * bucket[0] / total_value),
                int(bounty_value * bucket[1] / total_value)]

    def claim_recentre_keeper_fees(self, keeper_id):
        """Pay the keeper's whole claimable bounty bucket
        in kind per currency; return (base_cents,
        quote_cents). Mirrors claim_lp_fees: the fee
        balances drop by exactly the payout -- the LP
        net, insurance and protocol slices, the keeper
        bucket reserve and recentre dust are untouched
        -- and the bucket zeroes. A malformed keeper_id,
        an unknown keeper, or a known keeper whose
        total claimable is zero (including a second
        claim after payout) refuses whole and mutates
        and journals nothing. The caller receives
        nothing beyond the named bucket: identity is a
        caller assertion, unauthenticated here, exactly
        as the roll keeper's is (section 17 decides the
        trigger -- permissionless, unpaid -- the rollup
        destination binding that proves the payee, and
        the advisory cadence judged in bound_amm.py,
        gating nothing). Never breaker-gated: it prices
        nothing."""
        self._check_keeper_id(keeper_id, required=True)
        claimable = self._keeper_claimable.get(keeper_id)
        if claimable is None:
            raise AmmError(
                f"unknown re-centring keeper {keeper_id!r}: "
                "never credited a bounty in this pool; "
                "refusing the claim whole")
        payout = list(claimable)
        if payout == [0, 0]:
            raise AmmError(
                f"keeper {keeper_id!r} has no re-centring "
                "bounty claimable; refusing the zero claim "
                "whole")
        for idx in (0, 1):
            self._keeper_claimable[keeper_id][idx] = 0
            self._fees[idx] -= payout[idx]
            self._keeper_fees_paid[idx] += payout[idx]
        self._append({
            "kind": "claim_recentre_keeper_fees",
            "keeper_id": keeper_id,
            "base_payout_cents": payout[0],
            "quote_payout_cents": payout[1],
            "fee_base_cents": self._fees[0],
            "fee_quote_cents": self._fees[1]})
        return payout[0], payout[1]

    def _apply_recentre(self, new_rate_num, new_rate_den, *,
                        keeper_id=None,
                        keeper_due_reason=None,
                        legacy=False, fixing_at=None):
        # Class B: only a strictly newer fixing recentres,
        # so replaying an old fixing can never reopen a
        # paused pool; other pools carry no fixing time.
        if self._feed_class == "B":
            if not _is_int(fixing_at) \
                    or fixing_at <= self._centre_fixing_at:
                raise AmmError(
                    "class-B re-centring requires fixing_at "
                    "strictly newer than the centre fixing")
        elif fixing_at is not None:
            raise AmmError("fixing_at belongs to a class-B pool only")
        old = (self._rate_num, self._rate_den, self._cl[0],
               self._cl[1])
        with localcontext() as ctx:
            ctx.prec = 60
            rate = Decimal(new_rate_num) / Decimal(new_rate_den)
            # Pool value at the new rate, in quote cents. The
            # centred position holds half its value per side
            # (quote reserve = rate * base reserve at centre).
            value = Decimal(self._cl[1]) + Decimal(self._cl[0]) * rate
            new_base = _floor_cents(value / (2 * rate))
            new_quote = _floor_cents(value / 2)
            dust = _floor_cents(
                value - new_quote - Decimal(new_base) * rate)
        if new_base <= 0 or new_quote <= 0:
            raise AmmError(
                "CL pool is too small to re-centre without "
                "rounding a side to zero; refusing whole")
        # The rebalanced position must sit inside its new range;
        # checked before anything mutates.
        self._cl_liquidity([new_base, new_quote], rate)
        # Keeper bounty (section 14), computed before
        # anything mutates: due reason plus a named
        # keeper pays from the bucket; anything else
        # pays 0 and preserves it. A legacy entry pays 0
        # by shape. Crediting claimable does not move
        # the fee balances -- the cents stay in the pool
        # until claim_recentre_keeper_fees pays them
        # out -- so conservation is bucket -> claimable
        # here, claimable -> paid at claim.
        bounty = [0, 0]
        if not legacy and keeper_id is not None \
                and keeper_due_reason in \
                RECENTRE_KEEPER_DUE_REASONS:
            bounty = self._keeper_bounty(new_rate_num,
                                         new_rate_den)
        self._cl = [new_base, new_quote]
        if self._feed_class == "B":
            self._centre_fixing_at = fixing_at
        self._fees[1] += dust
        self._rate_num, self._rate_den = new_rate_num, new_rate_den
        if bounty != [0, 0]:
            claimable = self._keeper_claimable.setdefault(
                keeper_id, [0, 0])
            for idx in (0, 1):
                self._keeper_bucket[idx] -= bounty[idx]
                claimable[idx] += bounty[idx]
        entry = {
            "kind": "recentre", "old_rate_num": old[0],
            "old_rate_den": old[1], "new_rate_num": new_rate_num,
            "new_rate_den": new_rate_den,
            "old_cl_base_cents": old[2],
            "old_cl_quote_cents": old[3],
            "new_cl_base_cents": new_base,
            "new_cl_quote_cents": new_quote,
            "dust_fee_quote_cents": dust,
            "fee_base_cents": self._fees[0],
            "fee_quote_cents": self._fees[1]}
        if not legacy:
            entry.update({
                "keeper_id": keeper_id,
                "keeper_due_reason": keeper_due_reason,
                "keeper_bounty_base_cents": bounty[0],
                "keeper_bounty_quote_cents": bounty[1],
                "keeper_bucket_base_cents":
                    self._keeper_bucket[0],
                "keeper_bucket_quote_cents":
                    self._keeper_bucket[1]})
        if self._feed_class == "B":
            entry["fixing_at"] = fixing_at
        return self._append(entry)

    def _append(self, body):
        entry = {"seq": len(self._journal),
                 "prev_hash": self._journal[-1]["entry_hash"]
                 if self._journal else GENESIS_PREV_HASH,
                 **body}
        entry["entry_hash"] = _entry_hash(entry)
        self._journal.append(entry)
        return entry

    # -- serialization -------------------------------------------------

    def to_dict(self):
        return {"version": AMM_VERSION, "kind": AMM_KIND,
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data):
        """Strict load: the genesis terms rebuild the pool and
        every later entry replays with every amount recomputed
        from the recorded inputs, so a forged amount or fee
        fails to load even with the hash chain recomputed.
        Anything a live pool could not have produced raises
        AmmError."""
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "journal"}:
            raise AmmError("AMM state is not the exact writer shape")
        if data["version"] != AMM_VERSION \
                or isinstance(data["version"], bool) \
                or data["kind"] != AMM_KIND:
            raise AmmError("AMM version/kind mismatch")
        if not isinstance(data["journal"], list) or not data["journal"]:
            raise AmmError("AMM journal is not a non-empty list")
        entries = [cls._checked_entry(raw) for raw in data["journal"]]
        genesis = entries[0]
        if genesis["kind"] != "genesis":
            raise AmmError("AMM journal does not start with genesis")
        try:
            pool = cls(
                genesis["base_currency"], genesis["quote_currency"],
                oracle_rate_num=genesis["oracle_rate_num"],
                oracle_rate_den=genesis["oracle_rate_den"],
                cl_base_cents=genesis["cl_base_cents"],
                cl_quote_cents=genesis["cl_quote_cents"],
                cl_range_bps=genesis["cl_range_bps"],
                ss_base_cents=genesis["ss_base_cents"],
                ss_quote_cents=genesis["ss_quote_cents"],
                ss_amplification=genesis["ss_amplification"],
                genesis_lp_holder=genesis["genesis_lp_holder"],
                # Legacy genesis: no carve terms, carve 0
                # forever (section 14).
                recentre_keeper_carve_percent=genesis.get(
                    "recentre_keeper_carve_percent"),
                recentre_keeper_bounty_cap_quote_cents=
                genesis.get(
                    "recentre_keeper_bounty_cap_quote_cents"),
                daily_fixing_pair=genesis.get("daily_fixing_pair", False),
                weekend_surcharge_bps=genesis.get(
                    "weekend_surcharge_bps", 0),
                feed_class=genesis.get("feed_class"),
                centre_fixing_at=genesis.get("centre_fixing_at"))
        except AmmError as exc:
            raise AmmError(f"stored genesis does not load: {exc}") \
                from exc
        if pool._journal[0] != genesis:
            raise AmmError("stored genesis does not recompute")
        for entry in entries[1:]:
            pool._load_entry(entry)
        return pool

    @staticmethod
    def _checked_entry(raw):
        if not isinstance(raw, dict):
            raise AmmError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind"))
        if fields is None or set(raw) not in fields:
            raise AmmError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            return json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise AmmError(
                f"journal entry does not canonicalize: {exc}") from exc

    def _load_entry(self, entry):
        if entry["kind"] == "genesis":
            raise AmmError("stored journal has a second genesis")
        if entry["seq"] != len(self._journal) \
                or isinstance(entry["seq"], bool):
            raise AmmError("journal seq breaks the chain order")
        if entry["prev_hash"] != self._journal[-1]["entry_hash"]:
            raise AmmError("journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise AmmError("journal entry_hash does not recompute")
        try:
            if entry["kind"] == "swap":
                priced = self._quote(entry["direction"],
                                     entry["amount_in_cents"],
                                     entry["min_amount_out_cents"],
                                     now=entry.get("now"))
                self._apply_swap(priced, entry["min_amount_out_cents"])
            elif entry["kind"] == "deposit":
                self.deposit(entry["holder"], entry["base_cents"],
                             entry["quote_cents"],
                             now=entry.get("now"))
            elif entry["kind"] == "withdraw":
                self.withdraw(entry["holder"], entry["shares"])
            elif entry["kind"] == "claim_lp_fees":
                self.claim_lp_fees(entry["holder"])
            elif entry["kind"] == "claim_insurance_fees":
                self.claim_insurance_fees()
            elif entry["kind"] == \
                    "claim_recentre_keeper_fees":
                self.claim_recentre_keeper_fees(
                    entry["keeper_id"])
            else:
                self._check_rate(entry["new_rate_num"],
                                 entry["new_rate_den"])
                if "keeper_id" in entry:
                    # Replay recomputes the bounty from
                    # the recorded keeper/reason and the
                    # bucket state; a forged bounty or
                    # bucket fails the entry comparison
                    # below even rechained. (The reason
                    # itself is re-judged in bound_amm.py,
                    # where its inputs are journaled.)
                    self._check_keeper_id(entry["keeper_id"])
                    self._check_keeper_due_reason(
                        entry["keeper_due_reason"])
                    self._apply_recentre(
                        entry["new_rate_num"],
                        entry["new_rate_den"],
                        keeper_id=entry["keeper_id"],
                        keeper_due_reason=
                        entry["keeper_due_reason"],
                        fixing_at=entry.get("fixing_at"))
                else:
                    # Legacy entry: keeper None, payout 0,
                    # bucket preserved (section 14).
                    self._apply_recentre(
                        entry["new_rate_num"],
                        entry["new_rate_den"], legacy=True)
        except AmmError as exc:
            raise AmmError(
                f"stored {entry['kind']} does not replay: {exc}") \
                from exc
        if self._journal[-1] != entry:
            raise AmmError(
                "journal entry does not recompute from the "
                "genesis terms and recorded inputs: the label "
                "was forged or tampered with")
