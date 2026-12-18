# SFD Phase 2 emulated keeper composition: insurance +
# auto-roll + swap router sharing one engine, plus the
# Phase 4 forwards book when handed in (whitepaper
# sections 3.2/4.1/4.2/4.4/4.5/7/8/9).
#
# Why this module exists. insurance.InsuranceKeeper,
# autoroll.AutoRollKeeper and router.Router each owned an
# engine, and each bypassed the others: an auto-roll rolled
# through engine.roll directly, so the vault's stability
# payable never accrued to the roll time and never carried
# to the successor, and a router backstop swap redeemed and
# minted through the engine directly, so neither fee routed
# to the insurance fund, the payable never settled, and the
# output vault was never tracked -- and the insurance
# journal, which requires every applied engine
# mint/redeem/roll consumed exactly once, no longer loaded
# either way. This keeper composes all three over ONE
# engine, emulated in one process under the
# only-us-and-code rule, so none bypasses another:
#
# - mint, redeem, gap_settle, manual roll, accrue, draw,
#   draw_in_kind, claim_unallocated_insurance,
#   claim_unallocated_lp, claim_unallocated_lp_for,
#   claim_keeper_fees and claim_hp_fees go through the
#   insurance keeper (fees routed, stability accrued,
#   settled at redeem, carried at roll, gap settlements
#   deriving the section 19 obligation draw/draw_in_kind
#   pay by reference only into the holder-settlement
#   escrow, in-kind cents drawn only on that residual,
#   the insurance
#   slice of the unallocated mint/redeem half claimed
#   into that currency's fund, the LP slice of that
#   half attributed to individual pool holders here
#   and claimed per holder -- or, collectively, only
#   its exact pre-pool/out-of-pair bucket -- out of
#   accrual into the LP-paid ledger (below),
#   the accrued roll-fee keeper remainder claimed out
#   of accrual into the executing keeper's paid bucket
#   (roll/step record the optional keeper_id; a claim
#   naming no keeper claims only the unattributed
#   bucket, exactly as insurance.py defines),
#   and the accrued hedge-provider stability-fee
#   remainder claimed out of accrual into that hedge
#   provider's paid bucket (redeem and a backstop swap
#   record the optional hp_id; a claim naming no hedge
#   provider claims only the unattributed bucket, exactly
#   as insurance.py defines);
# - watch, unwatch and step go through the auto-roll keeper
#   (due flagging on the +-30% trigger or maturity,
#   deterministic successor, exactly as autoroll.py
#   defines), except that
#   a due step reaching booking rolls through
#   InsuranceKeeper.roll via autoroll's roll_fn hook instead
#   of engine.roll. The payable therefore accrues to the
#   step's now at the step's explicit rate_bps and carries
#   to the successor, which the auto-roll keeper then
#   watches at the next generation;
# - swap and quote_swap go through the router (bound AMM vs
#   mint/redeem backstop, better net wins, tie to the AMM,
#   exactly as router.py defines) when a bound pool is
#   handed in, except that the backstop legs run through
#   the insurance keeper via router's stability_payable_fn
#   and leg_fn hooks instead of the engine. Quoting prices
#   the input vault's stability payable after accruing to
#   the swap's now at its explicit rate_bps, so the
#   backstop is fundable only if collateral plus mint fee
#   fits the redeem proceeds after settling that payable
#   (paid = min(payable, user net)), and the leftover is
#   computed from user net after stability; a quote itself
#   accrues, books and journals nothing. Execution keeps
#   the router's trial-clone atomicity, with the trial legs
#   run on a trial insurance keeper over the cloned engine:
#   a refused mint leg is presented alone for real, so the
#   input vault stays open and unburned and nothing accrues
#   or routes; a refused redeem leg is presented alone, so
#   its accrual to now stands and nothing settles or
#   routes; the other leg is never presented, no round is
#   burned, and there is no silent reverse fallback to the
#   AMM after a backstop booking refusal. An applied
#   backstop routes both fees, settles the payable and
#   tracks the output vault open, so it can then be
#   watched, stepped or redeemed through here. The AMM
#   route is unchanged and its swap fee stays in the pool,
#   allocated on the decided split as claims (DECISIONS.md
#   section 8): the LP slice is paid out only on an LP fee
#   claim through here (below), the insurance slice only
#   on an insurance fee claim through here (below; paid
#   in kind and credited in the same operation to the
#   insurance keeper's per-currency in-kind cents ledger,
#   segregated from its sats fund -- by DECISIONS.md
#   section 12 it counts zero toward coverage/target
#   and is never converted into sats), the
#   protocol slice is 0% decided and stays outstanding
#   at zero with no claim mechanism. The pool is
#   optional: without one there is no router and
#   swap/quote_swap/open_pool/recentre_pool refuse, while
#   every other operation is exactly the
#   insurance + auto-roll composition. A handed-in pool
#   must be unopened with an empty journal (composition
#   starts clean, below); open it through open_pool
#   (reserves explicit; A/range and the keeper carve/cap
#   terms default to the decided genesis values) and
#   re-centre through recentre_pool (optional keeper_id
#   recorded here and in the bound slice), so every
#   bound-AMM booking and journal entry is evidenced
#   here. An unopened pool still routes: the AMM
#   refuses and the backstop executes (section 4.1).
#   LP deposit/withdraw and the fee claims are exposed
#   here too (deposit_pool/withdraw_pool/
#   claim_pool_lp_fees/claim_pool_insurance_fees/
#   claim_pool_recentre_keeper_fees, plus the optional
#   genesis_lp_holder and keeper terms on open_pool and
#   the LP/insurance/keeper accessors), delegating to
#   the bound layer unchanged
#   and journaled here by slice like every other subsystem
#   transition, so an LP transition or fee claim inside a
#   composed system is evidenced rather than a bypass
#   that fails replay; the router still deliberately does
#   not expose LP transitions or the claims (bound_amm.py
#   header: no route to choose, a router entry would
#   duplicate the evidence). Withdraw pays the
#   proportional reserve slice and never fees; the accrued
#   LP fee claim is separate and claim_pool_lp_fees pays
#   it in kind (amm.py/bound_amm.py accrual and payout,
#   delegated unchanged, claimable after a full exit), and
#   claim_pool_insurance_fees pays the outstanding
#   insurance allocation in kind and credits each
#   positive per-currency payout to that currency's
#   in-kind ledger in the insurance keeper, atomically
#   in the same composed journal slice (the caller
#   receives nothing, so no caller authorization is
#   invented or needed; a zero side credits nothing and
#   journals no credit; the in-kind cents count zero
#   toward coverage/target and are never converted
#   into the sats-denominated fund, section 12),
#   while the protocol slice is 0% decided and has no
#   claim mechanism. Inside the LP slice the
#   re-centring keeper is paid by the LP (section 14):
#   a pre-funded bucket carved from the LP slice at
#   accrual (genesis terms, default 5% of the LP slice,
#   200 quote-cent cap) pays a capped bounty only on a
#   due re-centring to the keeper recorded at that
#   recentre, eligibility judged in the bound layer
#   from journaled inputs and re-judged on replay;
#   claim_pool_recentre_keeper_fees pays the named
#   keeper's whole claimable bucket in kind. Swaps and
#   LP deposits pause during
#   a breaker until a stress-tier re-centring
#   (DECISIONS.md section 10, bound_amm.py header):
#   deposit_pool takes the same breaker context and
#   journals it, and the router quotes the AMM leg under
#   it. Withdraw and the claims never pause, for the
#   bound layer's stated reasons (a claim only pays fees
#   already accrued, so refusing it would trap earned
#   fees -- the fund's included, and withdraw prices
#   nothing). The decided re-centring cadence
#   (DECISIONS.md section 11) is exposed as the advisory
#   pool_recentre_due accessor, delegating to the bound
#   pool's recentre_due unchanged: it journals nothing
#   here or there and gates nothing itself. Who pays
#   the keeper is decided (section 14) and
#   recentre_pool's bound layer judges payout
#   eligibility from journaled inputs; partial cadence
#   enforcement (section 15) is likewise the bound
#   layer's: a breaker_hold or inside-the-interval
#   below-hard re-centring refuses there pre-booking,
#   raising ComposedError here and journaling nothing
#   in either journal (bound_amm.py header). The swap's
#   input vault must
#   be tracked
#   open by the insurance keeper (minted
#   through here) even when the AMM wins, because quoting
#   always prices the backstop against its payable; a
#   watched input vault may swap through the backstop as
#   exit, stranding its watch exactly as a watched redeem
#   does, until unwatch() cleans the stranded watch up;
# - open_forward, check_forward, settle_forward and
#   roll_forward go through the forwards book
#   (forwards.ForwardBook, section 4.4) when one is handed
#   in, with every term explicit exactly as forwards.py
#   requires: strike and premium are required agreed
#   inputs with no default, collateral is derived (or
#   explicit excess validated) there, the successor premium
#   on a roll is again a required explicit input, and no
#   premium model, forward-points model, fee or other
#   policy is invented here. The book is optional: without
#   one the forward operations refuse and every other
#   operation, journal entry and serialized shape is
#   exactly as before this slice. A handed-in book must be
#   clean-start (empty journal, no forwards, empty booking
#   ledger); forwards are opened through open_forward here
#   so every pin, booking and journal entry is evidenced
#   in the composed journal. The forwards booking ledger
#   stays separate from the engine and bound ledgers: the
#   same signed round is a public attestation reusable
#   across contracts, and single-use is enforced per
#   ledger/purpose exactly as today -- composing the book
#   does not merge the ledgers or burn a round across
#   them. Forwards launch stays Phase 4, after spot is
#   proven; this is emulation of the book layer only;
# - mint and the backstop mint leg of a swap are gated by
#   the per-currency supply-cap ladder
#   (cap_ladder.CapLadder, ROADMAP.md Phases 3-4) when one
#   is handed in: mint(), swap() and quote_swap() then
#   derive every USD-equivalent figure before anything
#   accrues, books or journals (audit P0-4) -- supply
#   from the engine, the mint (for a swap, the potential
#   backstop output mint) from the vault terms, both at
#   the attested round, and the insurance fund from the
#   insurance ledger's sats at that round's BTC/USD
#   TWAP, exactly as advance_cap_tier derives it;
#   caller figures, if supplied, must equal the derived
#   ones. A mint that would take the currency over its
#   effective cap -- min(tier cap, max(tier-0 cap, fund
#   / 2.5%)), DECISIONS.md section 24, judged before
#   this mint's own fee lands so a mint never funds its
#   own permission -- refuses whole, journaling nothing
#   anywhere. The fund figure and effective cap journal
#   with the cap facts; replay recomputes the effective
#   cap from tier and fund and refuses the pre-section-24
#   shape after the first fund-carrying entry, but the
#   round itself is not journaled (its hash is), so
#   replay cannot re-derive the figures from prices. The cap check runs before route choice on
#   a swap, so an over-cap backstop mint refuses the
#   whole swap even if the AMM leg could have filled --
#   conservative, and recorded: the cap facts are
#   journaled on the swap entry whether or not the
#   backstop route applies, like the recorded hp_id.
#   _backstop_leg re-checks the pending cap facts on the
#   mint leg itself, so no internal path mints past the
#   gate. A roll/step successor is a continuation of the
#   same supply, not a new mint, and is not cap-checked.
#   Ladder evidence (record_cap_draw, record_cap_depeg,
#   record_cap_post_mortem, advance_cap_tier) is recorded
#   through here, journaled by slice like every other
#   subsystem transition, so the tier a mint was judged
#   against recomputes on replay from the ladder journal
#   prefix the composed journal tiles. The ladder is
#   optional: without one, mint/swap/quote_swap take no
#   cap figures (supplying them refuses, rather than
#   silently ignoring a cap figure) and every operation,
#   journal entry and serialized shape is exactly as
#   before this slice. A handed-in ladder must be
#   clean-start (its genesis entry only); adopting a
#   ladder with evidence already recorded is refused,
#   like a mid-life pool or forwards book.
#
# Individual attribution of the unallocated-half LP
# slice (DECISIONS.md section 13, council 3-0) is
# derived state in this module only -- insurance.py
# learns no shares, amm.py learns no sats. Per currency
# a fee-per-share index in sats (scale 10^18, mirroring
# amm.py) plus reward debt / settled / paid per known
# holder (the genesis holder and every depositor,
# surviving a full exit). Every mint/redeem applied
# through here -- direct, or a backstop swap's redeem
# and mint legs -- credits the LP-slice increment
# split(credited_after).lp - split(credited_before).lp
# of that currency's unallocated half to the index over
# the open pool's total_shares (locked genesis shares
# included, their portion stranded like the swap-fee
# genesis portion), when the pool is open and contains
# the currency; with no open pool, or a currency
# outside the pair, the increment goes to an exact
# unattributed bucket per currency, never
# retro-attributed, never blocking the mint/redeem and
# never attributed to another pair. open_pool registers
# the genesis holder at zero debt; deposit_pool and
# withdraw_pool settle pending accrual before adjusting
# the debt for the share change, mirroring amm.py, so a
# late depositor earns zero of the past (no snapshot
# capture) and an exited holder keeps the claim.
# claim_unallocated_lp_for(holder, currency) claims
# that holder's whole claimable for the currency (no
# amount argument; unknown/malformed holder, unknown
# currency or zero claimable refuses whole, journaling
# nothing) through insurance.py's internal partial
# claim, journaled here as claim_unallocated_lp_for by
# slice; the caller receives no sats -- claimable
# moves to that holder's paid ledger, the identity is a
# caller assertion, and real sats transfer awaits
# authenticated identity/rollup (keeper/hp precedent).
# The collective claim_unallocated_lp(currency) is
# restricted to the exact unattributed bucket
# (pre-pool/out-of-pair increments only): it never
# sweeps a holder's claimable, and never the
# locked-genesis/index-dust residual, because index
# dust can still attribute to holders on later flow --
# sweeping it would pay the same sats twice. With no
# pool ever opened the exact bucket is the whole
# outstanding slice, so the legacy collective claim is
# unchanged there. Conservation per currency, exact:
# cumulative LP allocation == holder paid total +
# holder claimable total + unattributed (exact bucket
# + locked-genesis/index-dust residual) + collective
# paid; equivalently the insurance outstanding slice ==
# holder claimable total + unattributed. The index,
# debt, settled, paid and buckets are never serialized
# and no existing journal entry changes shape: replay
# recomputes them in journal order from the insurance
# mint_fee/redeem slices and bound genesis/deposit/
# withdraw slices each composed entry tiles, and a
# claim entry whose amount is not the derived holder
# claimable (or exact bucket, collectively) at that
# point fails load even rechained. A legacy journal
# with no pool replays identical, its collective claim
# included; a legacy journal that opened a pool,
# attributed flow to holders by this derivation and
# then swept the whole slice collectively no longer
# loads composed -- the sweep amount is not the exact
# bucket -- rather than double-paying holders (the
# insurance journal alone still loads; honest limits).
#
# The full lifecycle is: open vaults through keeper.engine,
# mint through here, watch the minted vault, step check
# rounds until due, step a fresh round to auto-roll, and
# redeem the successor through here. A manual roll of a
# watched vault is refused (watched vaults roll through
# step, so the due-flag discipline cannot be bypassed);
# unwatch(vault_id) removes the lineage through the
# auto-roll keeper, journaled here by slice like watch,
# after which a manual roll of that vault is allowed
# again. Redeeming a watched vault is allowed -- exit
# instead of rolling is the holder's choice, and no policy
# here forbids it -- and its then-stranded watch is
# cleaned up by unwatch() afterwards (stepping it raises
# until then). Unwatching discards the due flag, recorded
# in both journals: a due vault unwatched will not
# auto-roll, which is the caller's responsibility; no
# cadence or policy is invented here.
#
# No policy is invented. The executing keeper's identity
# is the same kind of explicit caller input: roll() and
# step() take an optional keeper_id (None unattributed,
# recorded on the composed entry and, when a roll
# applies, in the insurance roll_carry it must match on
# replay; unused on a check step, like the recorded
# rate), and claim_keeper_fees takes the bucket to claim.
# The hedge provider's identity is likewise explicit:
# redeem() and swap() take an optional hp_id (None
# unattributed, recorded on the composed entry and, when
# a redeem settlement applies -- directly or as a
# backstop swap leg -- in the insurance redeem entry it
# must match on replay; unused when no settlement
# applies, like the recorded rate, and a quote takes no
# hp_id because it settles nothing), and claim_hp_fees
# takes the bucket to claim.
# The stability rate is the same
# explicit caller/governance input insurance.py validates
# to [100, 800] bps with its decided default of 300; step()
# takes it and records it, and a check step (not due) or a
# pre-check refusal (collision, CET range, lapse) accrues
# nothing, so the recorded rate is unused there. No roll
# fee, keeper reward or cadence is added, and the fee
# splits are insurance.py's decided ones.
#
# Pre-checks run before booking, as in every keeper, so a
# caller error (bad rate, now before the accrual checkpoint,
# unwatched or untracked vault, unwatch of an unwatched
# vault, manual roll of a watched vault, an untracked swap
# input vault) raises
# ComposedError with nothing accrued, booked or journaled
# in any journal, and the round is not burned. The
# same holds for forwards: a caller error or pre-check
# refusal (bad terms, unknown or non-open forward, early
# settlement, a roll inside the +-30% band or at/after
# maturity) raises ComposedError with nothing pinned,
# booked or journaled anywhere, while a forwards booking
# rejection is journaled by the book itself and recorded
# here faithfully as the refused outcome, state unchanged
# and retryable with a fresh (or, after the breaker, the
# same tier-correct) round. A swap no
# route can execute -- including a backstop made unfundable
# by its stability settlement while the AMM also cannot
# fill or nets below the minimum -- likewise raises and
# changes nothing; stability-unfundable alone is a backstop
# refusal the AMM can still beat. A booking refusal is
# recorded in the composed journal and in whichever
# sub-journal the refusal belongs to, the due flag and the
# payable stay correct (a refused due roll leaves the
# accrual to its now standing, as insurance.py defines, and
# carries nothing), and the attempt is retryable with fresh
# rounds once the breaker clears.
#
# Composition starts clean: the engine handed in may hold
# opened vaults only -- any booking or non-open journal
# entry refuses construction, because a mint/redeem/roll
# made before composition cannot be consumed by the
# insurance journal and a booking made outside the composed
# journal cannot be accounted for; a handed-in pool must
# likewise be unopened with an empty journal and a pin-only
# booking ledger, a handed-in forwards book must be
# clean-start (empty journal, no forwards, empty booking
# ledger), and a handed-in cap ladder must hold its
# genesis entry only, refused rather than adopted
# mid-life. Adopting
# a mid-life keeper state is a later slice, not silently
# approximated.
#
# The composed journal is hash-chained evidence of the
# linkage, not a third copy of the amounts: each entry
# records the operation, its explicit inputs (now, rate,
# round hash), the booking/engine seqs it consumed, the
# outcome, the one cross-keeper amount (payable carried,
# stability paid), and the sub-journal lengths before and
# after -- insurance/auto-roll always, plus router/bound
# when a pool is composed, forwards when a book is
# composed and cap-ladder when a ladder is composed
# (without a pool, a book or a ladder the entries and the
# serialized shape are exactly as before those slices). A
# mint or swap entry under a composed ladder additionally
# records the cap-check facts (currency, tier, cap and
# the caller-supplied USD-equivalent supply/mint figures)
# it was judged by, and a cap-evidence entry records the
# ladder event it claims. A
# forward entry additionally records its explicit terms
# (strike, premium, tenor, collateral, successor premium),
# outcome, due flag/reason or payout/top-up amounts, cap
# flags and the consumed pin/booking seqs. A swap entry
# additionally
# records direction, amount, minimum, both vault ids and
# round hashes, both route quotes or refusals, the chosen
# route, the stability payable/paid/after amounts and the
# leftover. to_dict stores the sub-keeper states (each
# embedding the engine; the router state embeds the bound
# pool too) plus this journal. from_dict requires every
# embedded engine to be identical, loads each sub-keeper
# strictly (their loaders re-judge every booking and
# recompute every amount, flag, split, quote and route),
# rebinds them to the one loaded engine and the hooks,
# then replays this journal requiring the recorded length
# ranges to tile every sub-journal exactly in order, every
# engine and bound booking-ledger booking and every
# forwards booking-ledger entry (pins and bookings alike)
# to be referenced exactly once, every engine roll_check to be consumed by
# an auto-roll check step, the tracked stability state
# (collateral, checkpoint, payable) to recompute each
# swap's recorded payable from its explicit now and rate,
# a refused backstop leg to be the first leg a re-trial on
# the quote-time engine prefix refuses, and each entry's
# inputs, outcome and amount to recompute from the
# sub-journal slice it claims -- a forged carried or
# stability amount, route, rate, flag or linkage, a
# swapped sub-journal, or a transition made by bypassing
# this keeper fails to load even with every hash chain
# recomputed.
#
# Honest limits. Emulation in one process: balances are
# ledger numbers, the fund is not section 7's separate DLC
# vault, no CET is completed or broadcast, and booking
# remains keeper policy, not an L1 lock. The WP6 on-chain
# roll (manual, hedge-provider top-up verified on chain)
# is still the Phase 1 path and waits for the 2026-12-22
# maturity. The backstop still swaps whole-vault
# denominations only, the output vault is pre-opened and
# pre-sized by the caller, no user wallet balances are
# modelled, and the pool opens only through here with
# caller-supplied terms. There is one
# keeper with no consensus or persistence discipline beyond
# to_dict/from_dict. There is no mid-life adoption of a
# pool or a forwards book. The forwards
# booking ledger remains separate from the engine/bound
# ledgers (the same signed round is a public attestation
# reusable across contracts; single-use is enforced per
# ledger/purpose as today), forwards collateral/premium/
# payouts are ledger numbers, not DLC custody, and
# forwards launch stays Phase 4. The sub-keepers are not
# exposed: reaching keeper.engine directly to mint,
# redeem, roll or roll-check, a retained auto-roll
# reference to watch, unwatch or step, a retained pool
# reference to open, re-centre, swap, deposit, withdraw
# or claim LP, insurance or keeper fees, or a retained
# forwards-book reference to open, check, settle or roll
# a forward, or a retained cap-ladder reference to record
# evidence or advance a tier, bypasses the composition
# and the state then fails to load, exactly as bypassing
# any keeper alone did. The cap wiring is opt-in
# prototype code, not Phase 3's immutable mainnet cap:
# the USD-equivalent supply/mint figures and the ladder
# evidence facts (timestamps, draws, depegs,
# post-mortems) are unauthenticated caller assertions, so
# replay binds the tier and cap to the ladder journal and
# re-judges the recorded figures against that cap, but
# cannot authenticate the figures themselves -- a forged
# figure lowered within the cap is undetectable here,
# exactly as a forged evidence fact is in cap_ladder.py.
# Phase 3 audits and any mainnet remain future and
# owner-gated. The fee split and A/range genesis defaults are
# the council decision recorded in DECISIONS.md
# section 8 (amm.py), mirrored here, not invented; LP
# shares and the fee claims are the pool's
# (amm.py/bound_amm.py), exposed here unchanged, the
# re-centring keeper bucket is carved from the LP
# slice under section 14 (identity a caller assertion
# here; who triggers its claim, what proves the payee
# and at what cadence are decided in section 17 --
# permissionless and unpaid, authentication binding
# identity to payout destination on the rollup, due
# advisedly at 5,000 quote cents of claimable value at
# the booked centre or a 30-day-old accrual, judged by
# pool_recentre_keeper_claim_due() and gating nothing;
# an empty bucket at launch pays 0 with LP self-service
# the fallback), the
# insurance payout is credited in kind per currency to
# the insurance.py in-kind ledger (segregated cents,
# creditable in the same currency only, drawable only
# on a section 19 obligation residual after its sats
# draw: by section 12 no conversion into the sats fund
# exists and in-kind counts zero toward coverage and
# the 500 bps target -- wrong-way risk, it is the
# insured currency's own token; the mirrored
# in_kind_coverage_bps / coverage_bps_including_in_kind
# accessors are hypothetical face-size reporting only
# and gate nothing, while decided_coverage_bps /
# coverage_target_met / coverage_shortfall_bps /
# in_kind_counted_cents mirror the decided figures), the
# protocol slice is 0%
# decided with no claim mechanism, who triggers the
# insurance claim in production is decided (section
# 16: anyone, permissionlessly and unpaid, the duty
# piggybacking on the re-centring keeper process at
# the advisory cadence pool_insurance_claim_due()
# judges -- 10,000 quote cents of claimable value at
# the centre rate or a 30-day-old unclaimed accrual --
# with no enforcement gate), the keeper
# roll-fee remainder is
# claimable out of accrual (claim_keeper_fees) into the
# executing keeper's paid bucket when roll/step recorded
# a keeper_id (the unattributed bucket otherwise, with
# no collective sweep of attributed accrual); the
# identity is an unauthenticated caller assertion here,
# and who triggers the claim, what proves the payee and
# at what cadence are decided in section 17 --
# permissionless and unpaid, authentication binding
# identity to payout destination on the rollup (the
# unattributed bucket has no payee and is never the
# triggerer's), due advisedly at 100,000 sats claimable
# or a 30-day-old accrual, judged by keeper_claim_due()
# and gating nothing -- the
# hedge-provider stability-fee remainder is claimable
# out of accrual (claim_hp_fees) into that hedge
# provider's paid bucket when redeem/swap recorded an
# hp_id (the unattributed bucket otherwise, with no
# collective sweep of attributed accrual); the identity
# is an unauthenticated caller assertion here, and the
# claim's trigger, payee proof and cadence are decided
# in section 17 on the same terms as the keeper claim
# above, judged by hp_claim_due(), the LP slice of the
# unallocated
# mint/redeem half is attributed to individual pool
# holders by the fee-per-share accumulator above
# (DECISIONS.md section 13) and claimable per holder
# (claim_unallocated_lp_for) or, collectively, only
# its exact pre-pool/out-of-pair bucket
# (claim_unallocated_lp), but the holder identity is
# an unauthenticated caller assertion here, the caller
# receives no sats (claimable moves to the holder's
# paid ledger; real transfer awaits the rollup
# destination binding of section 17, which also decides
# these claims' trigger, payee proof and cadence:
# permissionless and unpaid, due advisedly at 100,000
# sats claimable or, for a holder, a 365-day-old
# accrual -- the dispersed-small-holder reminder --
# judged by unallocated_lp_claim_due_for() and
# unallocated_insurance_claim_due() (the insurance slice
# piggybacking unpaid on the re-centring keeper, its
# sats counting toward coverage once claimed) and
# gating nothing), flow before the pool
# opens or outside the pair is never retro-attributed
# to later holders, the locked-genesis/index-dust
# residual is stranded and swept by nobody, and a
# legacy pool-era journal whose collective claim swept
# holder-attributed accrual no longer loads composed
# (above),
# and no pool closure,
# roll/keeper fee, premium model or forward-points model
# is invented; the breaker swap/deposit pause is the
# council's section 10 rule, enforced in bound_amm.py.
# EUR/USD only, width frozen. Signet/test design only: no
# mainnet, no token, no real funds.

import copy
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import amm  # noqa: E402
import attributed_claim_policy  # noqa: E402
import autoroll  # noqa: E402
import booking  # noqa: E402
import bound_amm  # noqa: E402
import cap_ladder as cap_ladder_module  # noqa: E402
import engine  # noqa: E402
import forwards  # noqa: E402
import insurance  # noqa: E402
import router  # noqa: E402

COMPOSED_VERSION = 1
COMPOSED_KIND = "sfd_composed"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-composed-v1\n"

_RANGES = {"insurance_len_before", "insurance_len_after",
           "autoroll_len_before", "autoroll_len_after"}
_ROUTER_RANGES = {"router_len_before", "router_len_after",
                  "bound_len_before", "bound_len_after"}
_FORWARD_RANGES = {"forwards_len_before", "forwards_len_after"}
_CAP_RANGES = {"cap_ladder_len_before", "cap_ladder_len_after"}
# Cap-check facts recorded on a mint/swap entry judged by
# a composed ladder (header): the currency whose tier
# judged it, that tier and cap, the derived
# USD-equivalent current-supply and mint figures, and
# (DECISIONS.md section 24) the derived insurance-fund
# figure and the effective fund-gated cap it produced.
_CAP_FUND_FACTS = {"cap_fund_usd_cents",
                   "cap_effective_usd_cents"}
_CAP_FACTS = {"cap_currency", "cap_tier", "cap_usd_cents",
              "cap_supply_usd_cents",
              "cap_mint_usd_cents"} | _CAP_FUND_FACTS
_BASE_FIELDS = {
    "mint": {"seq", "prev_hash", "kind", "vault_id",
             "round_hash", "booking_seq", "applied", "failures",
             "engine_journal_seq", "now", "entry_hash"} | _RANGES,
    "watch": {"seq", "prev_hash", "kind", "vault_id",
              "entry_hash"} | _RANGES,
    "unwatch": {"seq", "prev_hash", "kind", "vault_id",
                "root_id", "generation", "due_before",
                "vault_status", "entry_hash"} | _RANGES,
    "step": {"seq", "prev_hash", "kind", "vault_id",
             "successor_vault_id", "watched_vault_id_after",
             "generation_after", "action", "due_after",
             "round_hash", "booking_seq", "engine_journal_seq",
             "failures", "now", "rate_bps", "keeper_id",
             "payable_carried_sats", "entry_hash"} | _RANGES,
    "redeem": {"seq", "prev_hash", "kind", "vault_id",
               "round_hash", "booking_seq", "applied",
               "failures", "engine_journal_seq", "now",
               "rate_bps", "hp_id", "stability_paid_sats",
               "entry_hash"} | _RANGES,
    "roll": {"seq", "prev_hash", "kind", "vault_id",
             "successor_vault_id", "round_hash", "booking_seq",
             "applied", "failures", "engine_journal_seq", "now",
             "rate_bps", "keeper_id", "payable_carried_sats",
             "entry_hash"} | _RANGES,
    "accrue": {"seq", "prev_hash", "kind", "vault_id", "now",
               "rate_bps", "amount_sats", "payable_after_sats",
               "entry_hash"} | _RANGES,
    # Section 19: gap_settle journals the derived
    # obligation; draw/draw_in_kind name only its
    # reference, every amount derived in the insurance
    # slice. Legacy asserted-amount shapes load via
    # _LEGACY_FIELDS below, only pre-cutover (the
    # insurance loader enforces the cutover).
    "gap_settle": {"seq", "prev_hash", "kind", "vault_id",
                   "round_hash", "booking_seq", "applied",
                   "failures", "engine_journal_seq", "now",
                   "rate_bps", "stability_unpaid_sats",
                   "obligation_ref", "shortfall_sats",
                   "entry_hash"} | _RANGES,
    "draw": {"seq", "prev_hash", "kind", "currency",
             "obligation_ref", "shortfall_sats",
             "covered_sats", "uncovered_sats",
             "escrow_balance_after",
             "entry_hash"} | _RANGES,
    "draw_in_kind": {"seq", "prev_hash", "kind", "currency",
                     "obligation_ref", "obligation_cents",
                     "amount_cents", "uncovered_cents",
                     "in_kind_balance_after",
                     "escrow_in_kind_balance_after",
                     "entry_hash"} | _RANGES,
    "claim_unallocated_insurance": {
        "seq", "prev_hash", "kind", "currency",
        "amount_sats", "unallocated_balance_after",
        "fund_balance_after", "entry_hash"} | _RANGES,
    "claim_unallocated_lp": {
        "seq", "prev_hash", "kind", "currency",
        "amount_sats", "unallocated_balance_after",
        "lp_paid_after", "entry_hash"} | _RANGES,
    # New kind for the individual holder claim
    # (DECISIONS.md section 13); every pre-existing kind
    # keeps its exact shape, the collective claim above
    # included.
    "claim_unallocated_lp_for": {
        "seq", "prev_hash", "kind", "holder", "currency",
        "amount_sats", "unallocated_balance_after",
        "lp_paid_after", "holder_paid_after",
        "entry_hash"} | _RANGES,
    "claim_keeper_fees": {
        "seq", "prev_hash", "kind", "currency",
        "amount_sats", "keeper_claimable_balance_after",
        "keeper_paid_after", "keeper_id",
        "keeper_paid_for_after", "entry_hash"} | _RANGES,
    "claim_hp_fees": {
        "seq", "prev_hash", "kind", "currency",
        "amount_sats", "hp_claimable_balance_after",
        "hp_paid_after", "hp_id", "hp_paid_for_after",
        "entry_hash"} | _RANGES,
    "pool_open": {"seq", "prev_hash", "kind", "round_hash",
                  "now", "stress_fired", "breaker_active",
                  "cl_base_cents", "cl_quote_cents",
                  "cl_range_bps", "ss_base_cents",
                  "ss_quote_cents", "ss_amplification",
                  "genesis_lp_holder", "genesis_shares",
                  "recentre_keeper_carve_percent",
                  "recentre_keeper_bounty_cap_quote_cents",
                  "booking_seq", "applied", "failures",
                  "bound_journal_seq", "entry_hash"}
    | _RANGES | _ROUTER_RANGES,
    "pool_deposit": {"seq", "prev_hash", "kind", "holder",
                     "base_cents", "quote_cents",
                     "breaker_active", "now",
                     "shares_minted", "holder_shares",
                     "total_shares", "bound_journal_seq",
                     "entry_hash"} | _RANGES | _ROUTER_RANGES,
    "pool_withdraw": {"seq", "prev_hash", "kind", "holder",
                      "shares", "base_payout_cents",
                      "quote_payout_cents", "holder_shares",
                      "total_shares", "bound_journal_seq",
                      "entry_hash"} | _RANGES | _ROUTER_RANGES,
    "pool_claim_lp_fees": {"seq", "prev_hash", "kind",
                           "holder", "base_payout_cents",
                           "quote_payout_cents",
                           "holder_shares", "total_shares",
                           "bound_journal_seq", "entry_hash"}
    | _RANGES | _ROUTER_RANGES,
    "pool_claim_insurance_fees": {
        "seq", "prev_hash", "kind", "base_payout_cents",
        "quote_payout_cents",
        "base_insurance_allocation_cents",
        "quote_insurance_allocation_cents",
        "base_in_kind_credited_cents",
        "quote_in_kind_credited_cents",
        "bound_journal_seq", "entry_hash"}
    | _RANGES | _ROUTER_RANGES,
    "pool_recentre": {"seq", "prev_hash", "kind", "round_hash",
                      "now", "stress_fired", "breaker_active",
                      "keeper_id",
                      "booking_seq", "applied", "failures",
                      "bound_journal_seq", "entry_hash"}
    | _RANGES | _ROUTER_RANGES,
    # New kind for the re-centring keeper bounty claim
    # (DECISIONS.md section 14); every pre-existing kind
    # keeps its exact shape.
    "pool_claim_recentre_keeper_fees": {
        "seq", "prev_hash", "kind", "keeper_id",
        "base_payout_cents", "quote_payout_cents",
        "bound_journal_seq", "entry_hash"}
    | _RANGES | _ROUTER_RANGES,
    "swap": {"seq", "prev_hash", "kind", "direction",
             "amount_in_cents", "min_amount_out_cents",
             "input_vault_id", "output_vault_id",
             "redeem_round", "mint_round",
             "stress_fired", "breaker_active", "now",
             "rate_bps", "hp_id", "route", "applied",
             "failures",
             "rejected_leg", "booking_seq",
             "redeem_booking_seq", "mint_booking_seq",
             "router_journal_seq", "bound_journal_seq",
             "engine_journal_len", "amm_net_out_cents",
             "amm_refusal", "backstop_net_out_cents",
             "backstop_refusal", "net_out_cents",
             "stability_payable_sats", "stability_paid_sats",
             "user_net_after_stability_sats", "leftover_sats",
             "entry_hash"} | _RANGES | _ROUTER_RANGES,
    "forward_open": {"seq", "prev_hash", "kind",
                     "forward_id", "hedger_id", "hp_id",
                     "eur_notional_cents", "strike_micro",
                     "inception_btc_usd_cents",
                     "premium_sats", "tenor_days",
                     "inception_at", "maturity",
                     "hedger_required_sats",
                     "hp_required_sats",
                     "hedger_collateral_sats",
                     "hp_collateral_sats", "oracle_set_id",
                     "tier_pubkeys", "booking_pin_seq",
                     "forwards_journal_seq", "entry_hash"}
    | _RANGES | _FORWARD_RANGES,
    "forward_check": {"seq", "prev_hash", "kind",
                      "forward_id", "round_hash",
                      "stress_fired", "breaker_active",
                      "now", "booking_seq", "applied",
                      "failures", "action", "due_after",
                      "due_reason", "forwards_journal_seq",
                      "entry_hash"}
    | _RANGES | _FORWARD_RANGES,
    "forward_settle": {"seq", "prev_hash", "kind",
                       "forward_id", "round_hash",
                       "stress_fired", "breaker_active",
                       "now", "booking_seq", "applied",
                       "failures", "action", "pnl_sats",
                       "hedger_payout_sats",
                       "hp_payout_sats", "premium_sats",
                       "spot_capped", "btc_capped",
                       "forwards_journal_seq", "entry_hash"}
    | _RANGES | _FORWARD_RANGES,
    "forward_roll": {"seq", "prev_hash", "kind",
                     "forward_id", "successor_forward_id",
                     "premium_sats", "round_hash",
                     "stress_fired", "breaker_active", "now",
                     "booking_seq", "successor_pin_seq",
                     "applied", "failures", "action",
                     "pnl_sats", "hedger_payout_sats",
                     "hp_payout_sats",
                     "successor_strike_micro",
                     "successor_hedger_required_sats",
                     "successor_hp_required_sats",
                     "hedger_top_up_sats",
                     "hedger_excess_sats", "hp_top_up_sats",
                     "hp_excess_sats", "forwards_journal_seq",
                     "entry_hash"}
    | _RANGES | _FORWARD_RANGES,
    "cap_draw": {"seq", "prev_hash", "kind", "currency",
                 "now", "tier_after", "clean_since_after",
                 "scaling_paused_after",
                 "cap_ladder_journal_seq", "entry_hash"}
    | _RANGES,
    "cap_depeg": {"seq", "prev_hash", "kind", "currency",
                  "magnitude_bps", "duration_seconds", "now",
                  "disqualifying", "tier_after",
                  "clean_since_after",
                  "scaling_paused_after",
                  "cap_ladder_journal_seq", "entry_hash"}
    | _RANGES,
    "cap_post_mortem": {"seq", "prev_hash", "kind",
                        "currency", "now", "tier_after",
                        "clean_since_after",
                        "scaling_paused_after",
                        "cap_ladder_journal_seq",
                        "entry_hash"} | _RANGES,
    "cap_advance": {"seq", "prev_hash", "kind", "currency",
                    "now", "tier_before", "tier_after",
                    "cap_usd_cents_after",
                    "clean_since_after",
                    "scaling_paused_after",
                    "cap_ladder_journal_seq", "entry_hash"}
    | _RANGES,
}
# Kinds that exist only with a composed pool/router or
# forwards book; every other kind also loads in its
# pre-router / pre-forwards shape (no router/forwards
# ranges), so a pool-less, book-less composition
# serializes exactly as before those slices.
_ROUTER_KINDS = {"pool_open", "pool_recentre", "swap",
                 "pool_deposit", "pool_withdraw",
                 "pool_claim_lp_fees",
                 "pool_claim_insurance_fees",
                 "pool_claim_recentre_keeper_fees"}
_FORWARD_KINDS = {"forward_open", "forward_check",
                  "forward_settle", "forward_roll"}
# Kinds that exist only with a composed cap ladder; mint
# and swap additionally carry the cap facts then, and
# every kind carries the cap-ladder ranges then.
_CAP_KINDS = {"cap_draw", "cap_depeg", "cap_post_mortem",
              "cap_advance"}
_CAP_SUB_KINDS = {"cap_draw": "draw", "cap_depeg": "depeg",
                  "cap_post_mortem": "post_mortem",
                  "cap_advance": "advance"}


# Pre-in-kind-crediting shape of pool_claim_insurance_fees
# (no credited fields, empty insurance slice): journals
# written before crediting was wired load unchanged, and
# only that exact legacy shape may claim an empty
# insurance slice -- a current-shape entry must claim
# credit entries equalling its payouts (replay check).
_LEGACY_FIELDS = {
    "pool_claim_insurance_fees":
        {"base_in_kind_credited_cents",
         "quote_in_kind_credited_cents"},
    # Pre-decision deposits carry no breaker context
    # (DECISIONS.md section 10).
    "pool_deposit": {"breaker_active", "now"},
    # Pre-section-14 pool_open entries carry no keeper
    # carve terms (legacy genesis, carve 0 forever) and
    # pool_recentre entries no keeper identity (no
    # bounty); only those exact legacy shapes load
    # without them, and only against a legacy bound
    # slice (replay check).
    "pool_open": {"recentre_keeper_carve_percent",
                  "recentre_keeper_bounty_cap_quote_cents"},
    "pool_recentre": {"keeper_id"},
    # Pre-attribution roll/step/claim entries carry no
    # keeper identity (the unattributed bucket); only
    # that exact legacy shape loads without it, and only
    # against a legacy insurance slice (replay check).
    "roll": {"keeper_id"},
    "step": {"keeper_id"},
    "claim_keeper_fees": {"keeper_id",
                          "keeper_paid_for_after"},
    # Pre-attribution redeem/swap/claim entries carry no
    # hedge-provider identity (the unattributed bucket);
    # only that exact legacy shape loads without it, and
    # only against a legacy insurance slice where a
    # settlement applies (replay check).
    "redeem": {"hp_id"},
    "swap": {"hp_id"},
    "claim_hp_fees": {"hp_id", "hp_paid_for_after"},
    # Pre-section-19 draw entries carry a caller-asserted
    # amount and no obligation reference; only that exact
    # legacy shape loads without it, and only against a
    # legacy insurance slice before the cutover (replay
    # check; the insurance loader refuses legacy shapes
    # after the first gap settlement / current draw).
    "draw": {"obligation_ref", "escrow_balance_after"},
    "draw_in_kind": {"obligation_ref", "obligation_cents",
                     "uncovered_cents",
                     "escrow_in_kind_balance_after"}}


def _field_variants(kind, fields):
    variants = []
    for with_router in (False, True):
        if kind in _ROUTER_KINDS and not with_router:
            continue
        for with_forwards in (False, True):
            if kind in _FORWARD_KINDS and not with_forwards:
                continue
            for with_cap in (False, True):
                if kind in _CAP_KINDS and not with_cap:
                    continue
                variant = set(fields)
                if with_router and kind not in _ROUTER_KINDS:
                    variant |= _ROUTER_RANGES
                if with_forwards \
                        and kind not in _FORWARD_KINDS:
                    variant |= _FORWARD_RANGES
                if with_cap:
                    variant |= _CAP_RANGES
                    if kind in ("mint", "swap"):
                        variant |= _CAP_FACTS
                shapes = [variant]
                if with_cap and kind in ("mint", "swap"):
                    # Pre-section-24 cap facts carry no fund
                    # figure; only that exact legacy shape
                    # loads without it, and replay refuses it
                    # after the first fund-carrying cap entry
                    # (cutover, _check_cap_facts).
                    shapes.append(variant - _CAP_FUND_FACTS)
                legacy = _LEGACY_FIELDS.get(kind)
                if legacy:
                    shapes += [shape - legacy
                               for shape in shapes]
                variants += shapes
    return tuple(variants)


_FIELDS = {kind: _field_variants(kind, fields)
           for kind, fields in _BASE_FIELDS.items()}
_POOL_TERMS = ("cl_base_cents", "cl_quote_cents",
               "cl_range_bps", "ss_base_cents",
               "ss_quote_cents", "ss_amplification")
# Step actions whose insurance slice is empty: checks and
# pre-check refusals accrue nothing (header).
_NO_ACCRUAL_ACTIONS = {
    autoroll.ACTION_CHECKED_NOT_DUE,
    autoroll.ACTION_DUE_FLAGGED,
    autoroll.ACTION_CHECK_REFUSED,
    autoroll.ACTION_DUE_LAPSED,
    autoroll.ACTION_BLOCKED_OUT_OF_RANGE,
}


class ComposedError(Exception):
    """Caller error or unloadable composed state (never a
    booking verdict: a well-formed attempt the booking rule
    refuses is returned as the sub-keeper's rejected result
    and recorded, not raised)."""


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class _UnallocatedLpAttribution:
    """Derived individual attribution of the LP slice of
    the unallocated mint/redeem half (DECISIONS.md
    section 13; module header). State lives only here:
    per currency a fee-per-share index in sats (scale
    amm.LP_FEE_PER_SHARE_SCALE = 10^18), the cumulative
    unallocated half credited and LP allocation, the
    exact unattributed bucket (pre-pool/out-of-pair
    increments) and collective paid; per known holder
    (genesis holder, every depositor, surviving a full
    exit) reward debt / settled claimable / paid per
    pair currency, mirroring amm.py's swap-fee claim.
    Never serialized: live transitions and journal
    replay feed the same methods from the same slices
    (insurance mint_fee/redeem, bound genesis/deposit/
    withdraw), so the derived state recomputes in
    journal order and a claim amount that is not the
    derived claimable at that point fails replay."""

    def __init__(self):
        self._opened = False
        self._pair = None
        self._total_shares = 0
        self._locked_shares = 0
        self._shares = {}
        self._holders = {}
        self._currencies = {}

    # -- derived-state transitions (live and replay) ----

    def _currency_state(self, currency):
        return self._currencies.setdefault(currency, {
            "index": 0, "credited_half_sats": 0,
            "allocation_sats": 0,
            "exact_unattributed_sats": 0,
            "collective_paid_sats": 0})

    @staticmethod
    def _fresh_holder_state():
        return {"settled_sats": 0, "reward_debt": 0,
                "paid_sats": 0}

    def open_pool(self, base_currency, quote_currency,
                  genesis_lp_holder, genesis_shares):
        if self._opened:
            raise ComposedError(
                "stored genesis after the pool already "
                "opened; unallocated-LP attribution cannot "
                "register a second genesis")
        self._opened = True
        self._pair = (base_currency, quote_currency)
        self._total_shares = genesis_shares
        self._locked_shares = genesis_shares \
            if genesis_lp_holder is None else 0
        if genesis_lp_holder is not None:
            # Genesis debt is zero: the index is still
            # zero, because every increment before the
            # pool opened went to the exact bucket.
            self._shares[genesis_lp_holder] = genesis_shares
            self._holders[genesis_lp_holder] = {
                currency: self._fresh_holder_state()
                for currency in self._pair}

    def deposit(self, holder, shares_minted):
        if holder not in self._holders:
            self._holders[holder] = {
                currency: self._fresh_holder_state()
                for currency in self._pair}
            self._shares.setdefault(holder, 0)
        # Settle pending accrual on the old shares (a
        # first-time depositor starts empty, earning zero
        # of the past), then charge the reward debt for
        # the minted shares at the current index.
        for currency in self._pair:
            self._settle(holder, currency)
            self._holders[holder][currency]["reward_debt"] \
                += shares_minted \
                * self._currency_state(currency)["index"]
        self._shares[holder] += shares_minted
        self._total_shares += shares_minted

    def withdraw(self, holder, shares):
        if holder not in self._holders:
            raise ComposedError(
                f"stored withdraw names LP holder "
                f"{holder!r} the attribution never knew")
        # Settle pending accrual on the pre-burn shares
        # into the settled balance (kept even on a full
        # exit, claimable afterwards), then release the
        # reward debt of the burned shares.
        for currency in self._pair:
            self._settle(holder, currency)
            self._holders[holder][currency]["reward_debt"] \
                -= shares \
                * self._currency_state(currency)["index"]
        self._shares[holder] -= shares
        self._total_shares -= shares

    def credit_unallocated(self, currency,
                           unallocated_sats):
        """Credit one applied mint/redeem event's
        unallocated half: the LP-slice increment of the
        cumulative split goes to the fee-per-share index
        over total_shares (locked genesis included) when
        the pool is open and contains the currency, else
        to the exact unattributed bucket -- never
        retro-attributed, never another pair's pool."""
        state = self._currency_state(currency)
        before = state["credited_half_sats"]
        after = before + unallocated_sats
        delta_lp = (amm.split_fee_amount(after)["lp"]
                    - amm.split_fee_amount(before)["lp"])
        state["credited_half_sats"] = after
        state["allocation_sats"] += delta_lp
        if not delta_lp:
            return
        if not self._opened or currency not in self._pair:
            state["exact_unattributed_sats"] += delta_lp
        else:
            state["index"] += delta_lp \
                * amm.LP_FEE_PER_SHARE_SCALE \
                // self._total_shares

    def apply_insurance_slice(self, slice_):
        for sub in slice_:
            if sub["kind"] in ("mint_fee", "redeem"):
                self.credit_unallocated(
                    sub["currency"], sub["unallocated_sats"])

    def apply_bound_slice(self, slice_):
        for sub in slice_:
            if sub["kind"] == "genesis":
                self.open_pool(
                    sub["base_currency"],
                    sub["quote_currency"],
                    sub["genesis_lp_holder"],
                    sub["genesis_shares"])
            elif sub["kind"] == "deposit":
                self.deposit(sub["holder"],
                             sub["shares_minted"])
            elif sub["kind"] == "withdraw":
                self.withdraw(sub["holder"], sub["shares"])

    def apply_claim_for(self, holder, currency, amount):
        """Move a holder's whole claimable to their paid
        ledger; the caller (live claim or replay check)
        has already validated amount == claimable > 0."""
        self._settle(holder, currency)
        state = self._holders[holder][currency]
        if state["settled_sats"] != amount:
            raise ComposedError(
                f"unallocated LP claim of {amount} sats "
                f"for holder {holder!r} in {currency} is "
                f"not the derived claimable "
                f"{state['settled_sats']}")
        state["settled_sats"] = 0
        state["paid_sats"] += amount
        return state["paid_sats"]

    def apply_collective(self, currency, amount):
        """Sweep the exact unattributed bucket; the
        caller has validated amount == that bucket."""
        state = self._currency_state(currency)
        if amount != state["exact_unattributed_sats"]:
            raise ComposedError(
                f"collective unallocated LP claim of "
                f"{amount} sats in {currency} is not the "
                f"exact unattributed bucket "
                f"{state['exact_unattributed_sats']}")
        state["exact_unattributed_sats"] = 0
        state["collective_paid_sats"] += amount

    # -- reporting ---------------------------------------

    @staticmethod
    def _require_holder_name(holder):
        if not isinstance(holder, str) or not holder:
            raise ComposedError(
                "holder is not a non-empty string; "
                "refusing before booking or journaling "
                "anything")

    def _require_known_holder(self, holder):
        self._require_holder_name(holder)
        if holder not in self._holders:
            raise ComposedError(
                f"unknown unallocated LP holder "
                f"{holder!r}: not the genesis holder and "
                "never deposited")

    def known_holders(self):
        """Sorted holders the attribution knows: the
        genesis holder and every depositor, exited
        holders included."""
        return tuple(sorted(self._holders))

    def _pending(self, holder, currency):
        state = self._holders.get(holder, {}).get(currency)
        if state is None:
            return 0
        index = self._currencies.get(currency, {}).get(
            "index", 0)
        return (self._shares.get(holder, 0) * index
                - state["reward_debt"]) \
            // amm.LP_FEE_PER_SHARE_SCALE

    def _settle(self, holder, currency):
        pending = self._pending(holder, currency)
        state = self._holders[holder][currency]
        state["settled_sats"] += pending
        # Charge only the whole sats settled; the sub-sat
        # remainder stays in the debt and carries toward
        # the next sat, as in amm.py.
        state["reward_debt"] += pending \
            * amm.LP_FEE_PER_SHARE_SCALE

    def claimable(self, holder, currency):
        self._require_known_holder(holder)
        state = self._holders[holder].get(currency)
        settled = state["settled_sats"] if state else 0
        return settled + self._pending(holder, currency)

    def paid(self, holder, currency):
        self._require_known_holder(holder)
        state = self._holders[holder].get(currency)
        return state["paid_sats"] if state else 0

    def claimable_total(self, currency):
        return sum(self.claimable(holder, currency)
                   for holder in self._holders)

    def paid_total(self, currency):
        return sum(self.paid(holder, currency)
                   for holder in self._holders)

    def allocation(self, currency):
        return self._currency_state(
            currency)["allocation_sats"]

    def collective_claimable(self, currency):
        """The exact unattributed bucket: what the
        collective claim sweeps, and nothing else."""
        return self._currency_state(
            currency)["exact_unattributed_sats"]

    def collective_paid(self, currency):
        return self._currency_state(
            currency)["collective_paid_sats"]

    def unattributed(self, currency):
        """LP outstanding not claimable by any known
        holder: the exact bucket plus the
        locked-genesis/index-dust residual, so allocation
        == paid total + claimable total + unattributed +
        collective paid per currency (module header).
        Reporting only beyond the exact bucket: the
        residual is stranded and swept by nobody, because
        index dust can still attribute on later flow."""
        return (self.allocation(currency)
                - self.collective_paid(currency)
                - self.paid_total(currency)
                - self.claimable_total(currency))


class ComposedKeeper:
    """Insurance + auto-roll (+ router, when a bound pool is
    handed in; + forwards book, when one is handed in;
    + supply-cap ladder gating mint, when one is handed
    in) over one engine (see header). Open vaults through
    keeper.engine, then mint, watch, unwatch, step,
    redeem, gap_settle, roll, accrue, draw, draw_in_kind,
    claim_unallocated_insurance, claim_unallocated_lp,
    claim_unallocated_lp_for, claim_keeper_fees,
    claim_hp_fees, swap and the forward
    operations through here so no keeper bypasses
    another."""

    def __init__(self, eng, bound_pool=None, forward_book=None,
                 cap_ladder=None):
        if not isinstance(eng, engine.Engine):
            raise ComposedError("eng is not an Engine")
        if any(e["kind"] != "open" for e in eng.journal) \
                or any(e["kind"] == "booking"
                       for e in eng.booking_ledger.entries):
            raise ComposedError(
                "engine already holds bookings or transitions; "
                "composition starts before any booking (opened "
                "vaults only), so every transition is consumed "
                "by the composed journal -- adopting mid-life "
                "state is not approximated")
        if bound_pool is not None:
            if not isinstance(bound_pool, bound_amm.BoundAmm):
                raise ComposedError(
                    "bound_pool is not a BoundAmm")
            if bound_pool.opened or bound_pool.journal \
                    or any(e["kind"] == "booking" for e in
                           bound_pool.booking_ledger.entries):
                raise ComposedError(
                    "pool already holds bookings or journal "
                    "entries; composition starts with an "
                    "unopened pool, opened through open_pool "
                    "here so every bound booking is consumed "
                    "by the composed journal -- adopting "
                    "mid-life state is not approximated")
        self._insurance = insurance.InsuranceKeeper(eng)
        self._pending_rate_bps = None
        self._pending_keeper_id = None
        self._pending_hp_id = None
        self._pending_cap_facts = None
        self._trial_keeper = None
        # Derived individual attribution of the
        # unallocated-half LP slice (section 13, header):
        # never serialized, recomputed on replay.
        self._unallocated_lp = _UnallocatedLpAttribution()
        self._autoroll = autoroll.AutoRollKeeper(
            eng, roll_fn=self._roll_via_insurance)
        if forward_book is not None:
            if not isinstance(forward_book,
                              forwards.ForwardBook):
                raise ComposedError(
                    "forward_book is not a ForwardBook")
            if forward_book.journal or forward_book._forwards \
                    or forward_book.booking_ledger.entries:
                raise ComposedError(
                    "forwards book already holds forwards, "
                    "journal entries or booking-ledger "
                    "entries; composition starts clean, with "
                    "forwards opened through open_forward "
                    "here so every pin and booking is "
                    "consumed by the composed journal -- "
                    "adopting mid-life state is not "
                    "approximated")
        if cap_ladder is not None:
            if not isinstance(cap_ladder,
                              cap_ladder_module.CapLadder):
                raise ComposedError(
                    "cap_ladder is not a CapLadder")
            ladder_journal = cap_ladder.journal
            if len(ladder_journal) != 1 \
                    or ladder_journal[0]["kind"] != "genesis":
                raise ComposedError(
                    "cap ladder already holds evidence "
                    "entries; composition starts clean, with "
                    "the genesis entry only and ladder "
                    "evidence recorded through here so every "
                    "tier a mint is judged against is "
                    "consumed by the composed journal -- "
                    "adopting mid-life state is not "
                    "approximated")
        self._router = router.Router(
            bound_pool, eng,
            stability_payable_fn=self._stability_payable,
            leg_fn=self._backstop_leg) \
            if bound_pool is not None else None
        self._forwards = forward_book
        self._cap_ladder = cap_ladder
        self._journal = []

    # -- reporting -----------------------------------------------------

    @property
    def engine(self):
        return self._insurance.engine

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    @property
    def insurance_journal(self):
        return self._insurance.journal

    @property
    def autoroll_journal(self):
        return self._autoroll.journal

    @property
    def router_journal(self):
        """Router journal, or None without a composed pool."""
        return self._router.journal \
            if self._router is not None else None

    @property
    def bound_journal(self):
        """Bound-AMM journal, or None without a composed
        pool."""
        return self._router.bound_amm.journal \
            if self._router is not None else None

    @property
    def forwards_journal(self):
        """Forwards journal, or None without a composed
        book."""
        return self._forwards.journal \
            if self._forwards is not None else None

    @property
    def cap_ladder_journal(self):
        """Cap-ladder journal, or None without a composed
        ladder."""
        return self._cap_ladder.journal \
            if self._cap_ladder is not None else None

    def _require_cap_ladder(self, action):
        if self._cap_ladder is None:
            raise ComposedError(
                f"no cap ladder was composed, so there is "
                f"no ladder for {action}; hand a clean-start "
                "CapLadder to the constructor to compose "
                "the supply-cap gate -- nothing booked or "
                "journaled")
        return self._cap_ladder

    def cap_tier(self, currency):
        """Current supply-cap tier of a currency
        (cap_ladder.py)."""
        try:
            return self._require_cap_ladder(
                "reading a cap tier").tier(currency)
        except cap_ladder_module.CapLadderError as exc:
            raise ComposedError(str(exc)) from exc

    def cap_usd_cents(self, currency):
        """Current supply cap of a currency, in
        USD-equivalent cents (cap_ladder.py)."""
        try:
            return self._require_cap_ladder(
                "reading a supply cap").cap_usd_cents(
                    currency)
        except cap_ladder_module.CapLadderError as exc:
            raise ComposedError(str(exc)) from exc

    def cap_scaling_paused(self, currency):
        """Whether scaling is paused for a currency after
        an insurance draw (cap_ladder.py)."""
        try:
            return self._require_cap_ladder(
                "reading cap scaling").scaling_paused(
                    currency)
        except cap_ladder_module.CapLadderError as exc:
            raise ComposedError(str(exc)) from exc

    def _usd_cents(self, currency, cents, rnd, purpose="mint"):
        """Ceil USD-equivalent of currency cents at the
        attested round (audit P0-4): BTC/USD TWAP over the
        currency's attested BTC price. None if unreadable."""
        if not isinstance(rnd, dict):
            return None
        usd = rnd.get("btc_usd_twap_cents")
        try:
            price = engine._price_cents(currency, rnd, purpose)
        except Exception:
            return None
        if not _is_int(usd) or usd <= 0 or not _is_int(price) \
                or price <= 0:
            return None
        return -(-cents * usd // price)

    def _cap_check(self, currency, current_supply_usd_cents,
                   mint_usd_cents, action, rnd=None,
                   mint_cents=None):
        """The supply-cap gate (header). Returns the cap
        facts to journal, or None without a composed
        ladder. Caller errors -- figures supplied with no
        ladder to judge them, figures missing or malformed
        under a ladder, or a mint over the currency's
        effective cap -- raise ComposedError before
        anything accrues, books or journals anywhere. Every
        figure is derived, never asserted (audit P0-4):
        supply and mint from the engine and the attested
        round, and the insurance fund exactly as
        advance_cap_tier derives it (fund sats times the
        round's BTC/USD TWAP, floor), so the section 24
        fund gate judges the ledger's own fund."""
        if self._cap_ladder is None:
            if current_supply_usd_cents is not None \
                    or mint_usd_cents is not None:
                raise ComposedError(
                    "USD-equivalent cap figures were supplied "
                    f"for {action} but no cap ladder was "
                    "composed to judge them; refusing rather "
                    "than silently ignoring a cap figure -- "
                    "nothing accrued, booked or journaled")
            return None
        derived_supply = self._usd_cents(
            currency, self.engine.supply_cents(currency), rnd)
        derived_mint = self._usd_cents(currency, mint_cents, rnd) \
            if _is_int(mint_cents) else None
        if derived_supply is None or derived_mint is None:
            raise ComposedError(
                f"a cap ladder is composed, so {action} "
                "requires an attested round pricing "
                f"{currency} to derive supply/mint; refusing "
                "before accruing, booking or journaling")
        for name, manual, derived in (
                ("current_supply_usd_cents",
                 current_supply_usd_cents, derived_supply),
                ("mint_usd_cents", mint_usd_cents, derived_mint)):
            if manual is not None and manual != derived:
                raise ComposedError(
                    f"{name}={manual!r} contradicts the value "
                    f"derived from engine supply and the "
                    f"attested round ({derived}); the cap "
                    "figures are derived, not asserted "
                    "(audit P0-4); refusing whole")
        current_supply_usd_cents = derived_supply
        mint_usd_cents = derived_mint
        # The fund, derived exactly as advance_cap_tier
        # derives it: the insurance ledger's sats at the
        # attested round's BTC/USD TWAP, floor. derived_*
        # above already proved the TWAP a positive int.
        # Judged before this mint's own fee lands, so a
        # mint never funds its own permission.
        fund_usd_cents = self._insurance.fund_sats(currency) \
            * rnd["btc_usd_twap_cents"] // 100_000_000
        try:
            fits = self._cap_ladder.check_mint(
                currency, current_supply_usd_cents,
                mint_usd_cents,
                fund_usd_cents=fund_usd_cents)
            tier = self._cap_ladder.tier(currency)
            cap = self._cap_ladder.cap_usd_cents(currency)
            effective = self._cap_ladder \
                .effective_cap_usd_cents(currency,
                                         fund_usd_cents)
        except cap_ladder_module.CapLadderError as exc:
            raise ComposedError(
                f"{exc}; refusing {action} before accruing, "
                "booking or journaling anything") from exc
        if not fits:
            raise ComposedError(
                f"mint of {mint_usd_cents} USD-equivalent "
                f"cents on current {currency} supply of "
                f"{current_supply_usd_cents} USD-equivalent "
                f"cents exceeds the effective supply cap "
                f"of {effective} USD-equivalent cents "
                f"(tier {tier} cap {cap}, insurance fund "
                f"{fund_usd_cents} USD-equivalent cents, "
                f"DECISIONS.md section 24); refusing "
                f"{action} whole, journaling nothing "
                f"anywhere")
        return {"cap_currency": currency, "cap_tier": tier,
                "cap_usd_cents": cap,
                "cap_supply_usd_cents":
                    current_supply_usd_cents,
                "cap_mint_usd_cents": mint_usd_cents,
                "cap_fund_usd_cents": fund_usd_cents,
                "cap_effective_usd_cents": effective}

    def forward(self, forward_id):
        """Forward state, or None if not in the composed
        book (forwards.py)."""
        return self._require_forwards(
            "reading a forward").forward(forward_id)

    def forward_is_due(self, forward_id):
        """Due flag of a composed forward (forwards.py);
        named apart from is_due, the auto-roll vault flag."""
        try:
            return self._require_forwards(
                "reading a forward due flag").is_due(forward_id)
        except forwards.ForwardError as exc:
            raise ComposedError(str(exc)) from exc

    def _require_forwards(self, action):
        if self._forwards is None:
            raise ComposedError(
                f"no forwards book was composed, so there is "
                f"no book for {action}; hand a clean-start "
                "ForwardBook to the constructor to compose "
                "forwards -- nothing booked or journaled")
        return self._forwards

    @property
    def pool_opened(self):
        return self._router.bound_amm.opened \
            if self._router is not None else False

    def pool_fee_balances(self):
        """AMM swap fees accumulated in the pool (allocated
        on the decided split, header; the LP and insurance
        slices leave only on their fee claims)."""
        self._require_router("reading pool fees")
        try:
            return self._router.bound_amm.fee_balances
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_fee_split_balances(self):
        """Decided-split allocation of the pool's cumulative
        swap fees (DECISIONS.md section 7)."""
        self._require_router("reading pool fees")
        try:
            return self._router.bound_amm.fee_split_balances
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def _pool_lp(self, action):
        return self._require_router(action).bound_amm

    def pool_genesis_lp_holder(self):
        """Named genesis LP holder, or None when the genesis
        shares are locked/unowned (bound_amm.py)."""
        try:
            return self._pool_lp(
                "reading pool LP shares").genesis_lp_holder
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_total_shares(self):
        """All LP shares, locked genesis shares included."""
        try:
            return self._pool_lp(
                "reading pool LP shares").total_shares
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_locked_shares(self):
        """Genesis shares no one owns or can withdraw."""
        try:
            return self._pool_lp(
                "reading pool LP shares").locked_shares
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_lp_holders(self):
        """{holder: shares} for holders with a positive
        balance; locked shares appear under no holder."""
        try:
            return self._pool_lp(
                "reading pool LP shares").lp_holders
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_lp_shares(self, holder):
        """Shares held by holder (0 when unknown)."""
        try:
            return self._pool_lp(
                "reading pool LP shares").lp_shares(holder)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_fee_claim_balances(self):
        """Paid/outstanding view of the pool's decided fee
        split (bound_amm.py); the protocol slice is 0%
        decided and has no claim mechanism."""
        try:
            return self._pool_lp(
                "reading pool fees").fee_claim_balances
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_lp_claimable(self, holder):
        """{currency: cents} the holder could claim now
        (bound_amm.py). An unknown holder raises
        ComposedError, mutating nothing."""
        try:
            return self._pool_lp(
                "reading pool LP fee claims").lp_claimable(
                    holder)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_lp_claimable_total(self):
        """{currency: cents} sum of every known holder's
        pool LP claim, exited holders included
        (bound_amm.py). Reporting only."""
        try:
            return self._pool_lp(
                "reading pool LP fee claims"
            ).lp_claimable_total
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_lp_unattributed(self):
        """{currency: cents} pool LP outstanding not
        currently claimable by any known holder -- the
        locked-genesis portion plus accumulator rounding
        (bound_amm.py). Reporting only; nothing
        redistributes or sweeps it."""
        try:
            return self._pool_lp(
                "reading pool LP fee claims").lp_unattributed
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_insurance_claimable(self):
        """{currency: cents} claim_pool_insurance_fees
        would pay now (bound_amm.py)."""
        try:
            return self._pool_lp(
                "reading pool insurance fee claims"
            ).insurance_claimable
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_insurance_claim_due(
            self, *, unclaimed_age_seconds=None):
        """Whether a pool insurance claim is due under the
        decided cadence (DECISIONS.md section 16), judged
        by the bound pool, which derives the claimable
        amounts and the booked centre rate itself
        (bound_amm.py). Advisory only: it gates neither
        claim_pool_insurance_fees nor anything else,
        journals nothing, and mutates nothing; the
        optional unclaimed-accrual age is a caller
        assertion. The production duty piggybacks on the
        re-centring keeper process, unpaid, and anyone
        may trigger the claim at any time. No composed
        pool, an unopened pool, or a malformed age raises
        ComposedError."""
        try:
            return self._pool_lp(
                "judging the pool insurance claim cadence"
            ).insurance_claim_due(
                unclaimed_age_seconds=unclaimed_age_seconds)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_keeper_carve_percent(self):
        """Genesis keeper carve term (bound_amm.py,
        section 14; 0 for a legacy genesis)."""
        try:
            return self._pool_lp(
                "reading pool keeper terms"
            ).recentre_keeper_carve_percent
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_keeper_bounty_cap_quote_cents(self):
        """Genesis keeper bounty cap term, quote cents
        (bound_amm.py, section 14)."""
        try:
            return self._pool_lp(
                "reading pool keeper terms"
            ).recentre_keeper_bounty_cap_quote_cents
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_keeper_bucket(self):
        """{currency: cents} pre-funded keeper bucket
        not yet paid as a bounty (bound_amm.py)."""
        try:
            return self._pool_lp(
                "reading pool keeper bucket"
            ).recentre_keeper_bucket
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_keeper_allocation(self):
        """{currency: cents} cumulative keeper carve
        allocation (bound_amm.py)."""
        try:
            return self._pool_lp(
                "reading pool keeper bucket"
            ).recentre_keeper_allocation
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_keeper_claimable_total(self):
        """{currency: cents} bounty credited to keepers
        and not yet claimed, summed over keepers."""
        try:
            return self._pool_lp(
                "reading pool keeper claims"
            ).recentre_keeper_claimable_total
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_keeper_paid(self):
        """{currency: cents} cumulative bounty claimed
        out by keepers."""
        try:
            return self._pool_lp(
                "reading pool keeper claims"
            ).recentre_keeper_paid
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_keeper_ids(self):
        """Sorted keeper ids with a claimable bucket."""
        try:
            return self._pool_lp(
                "reading pool keeper claims"
            ).recentre_keeper_ids
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_keeper_claimable(self, keeper_id):
        """{currency: cents} the keeper could claim now
        (bound_amm.py). A malformed or unknown keeper
        raises ComposedError, mutating nothing."""
        try:
            return self._pool_lp(
                "reading pool keeper claims"
            ).recentre_keeper_claimable(keeper_id)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_keeper_claim_due(
            self, keeper_id, *, unclaimed_age_seconds=None):
        """Whether the named re-centring keeper's bounty
        claim is due under the decided cadence
        (DECISIONS.md section 17), judged by the bound
        pool, which derives that keeper's claimable cents
        and the booked centre rate itself (bound_amm.py).
        Advisory only: the trigger is permissionless and
        unpaid, authentication binds the keeper identity
        to its payout destination on the rollup (not the
        trigger), and this accessor gates neither
        claim_pool_recentre_keeper_fees nor anything
        else, journals nothing, and mutates nothing; the
        optional unclaimed-accrual age is a caller
        assertion. No composed pool, an unopened pool, a
        malformed or unknown keeper (None included: the
        unattributed bucket has no payee), or a malformed
        age raises ComposedError."""
        try:
            return self._pool_lp(
                "judging the pool re-centring keeper claim "
                "cadence"
            ).recentre_keeper_claim_due(
                keeper_id,
                unclaimed_age_seconds=unclaimed_age_seconds)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def pool_recentre_due(self, oracle_rate_num,
                          oracle_rate_den, *, now,
                          breaker_active=False,
                          fees_accrued_cents=None,
                          keeper_cost_cents=None):
        """Whether a pool re-centring is due under the
        decided cadence (DECISIONS.md section 11),
        judged by the bound pool, which derives the
        centre, half-width, centre age and
        booked-during-breaker flag itself
        (bound_amm.py). Advisory only: it gates neither
        recentre_pool nor anything else, journals
        nothing, and mutates nothing; the oracle rate,
        now, breaker flag and optional fees/cost pair
        are caller assertions. Who pays the keeper is
        decided (section 14, the LP through the
        pre-funded bucket); recentre_pool judges payout
        eligibility from journaled inputs. No composed
        pool, an unopened
        pool, or malformed caller input raises
        ComposedError."""
        try:
            return self._pool_lp(
                "judging the pool cadence").recentre_due(
                    oracle_rate_num, oracle_rate_den, now=now,
                    breaker_active=breaker_active,
                    fees_accrued_cents=fees_accrued_cents,
                    keeper_cost_cents=keeper_cost_cents)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc

    def _require_router(self, action):
        if self._router is None:
            raise ComposedError(
                f"no bound pool was composed, so there is no "
                f"router for {action}; hand an unopened "
                "BoundAmm to the constructor to compose the "
                "swap router -- nothing booked or journaled")
        return self._router

    def watched(self):
        return self._autoroll.watched()

    def is_due(self, vault_id):
        try:
            return self._autoroll.is_due(vault_id)
        except autoroll.AutoRollError as exc:
            raise ComposedError(str(exc)) from exc

    def balances(self, currency):
        return self._report(self._insurance.balances, currency)

    def fund_sats(self, currency):
        return self._report(self._insurance.fund_sats, currency)

    def in_kind_cents(self, currency):
        """In-kind insurance balance in cents of currency
        (insurance.py ledger, segregated from sats)."""
        return self._report(
            self._insurance.in_kind_cents, currency)

    def in_kind_credited_cents(self, currency):
        """Cumulative in-kind cents credited to currency."""
        return self._report(
            self._insurance.in_kind_credited_cents, currency)

    def in_kind_drawn_cents(self, currency):
        """Cumulative in-kind cents drawn from currency."""
        return self._report(
            self._insurance.in_kind_drawn_cents, currency)

    def unallocated_sats(self, currency):
        return self._report(
            self._insurance.unallocated_sats, currency)

    def unallocated_split_sats(self, currency):
        """Outstanding decided-split allocation of the
        unallocated half of mint/redeem fees
        (DECISIONS.md section 8; insurance.py)."""
        return self._report(
            self._insurance.unallocated_split_sats, currency)

    def unallocated_credited_sats(self, currency):
        """Cumulative unallocated half of mint/redeem fees
        ever credited to the currency (insurance.py).
        Reporting only: credited == balance + insurance
        claimed + LP paid."""
        return self._report(
            self._insurance.unallocated_credited_sats,
            currency)

    def unallocated_insurance_claimable_sats(self, currency):
        """Insurance slice of the unallocated half not yet
        claimed into the fund (insurance.py)."""
        return self._report(
            self._insurance
            .unallocated_insurance_claimable_sats, currency)

    def unallocated_insurance_claimed_sats(self, currency):
        """Cumulative insurance slice of the unallocated
        half claimed into the fund (insurance.py).
        Reporting only: allocation == claimable +
        claimed."""
        return self._report(
            self._insurance
            .unallocated_insurance_claimed_sats, currency)

    def unallocated_lp_claimable_sats(self, currency):
        """LP slice of the unallocated half not yet
        claimed out of accrual (insurance.py outstanding
        slice): holder claimable total plus unattributed
        (section 13; header)."""
        return self._report(
            self._insurance
            .unallocated_lp_claimable_sats, currency)

    def unallocated_lp_paid_sats(self, currency):
        """Cumulative LP slice of the unallocated half
        claimed out of accrual (insurance.py ledger):
        holder paid total plus collective paid
        (section 13; header)."""
        return self._report(
            self._insurance.unallocated_lp_paid_sats,
            currency)

    def unallocated_lp_holders(self):
        """Sorted holders the unallocated-LP attribution
        knows: the genesis holder and every depositor,
        exited holders included (section 13). Reporting
        only."""
        return self._unallocated_lp.known_holders()

    def unallocated_lp_claimable_sats_for(self, currency,
                                          holder):
        """One holder's claimable LP slice of the
        unallocated half for the currency, settled plus
        pending accrual (section 13). An unknown or
        malformed holder, or an unknown currency, raises
        ComposedError, mutating nothing."""
        self._report(self._insurance.balances, currency)
        return self._unallocated_lp.claimable(holder,
                                              currency)

    def unallocated_lp_paid_sats_for(self, currency,
                                     holder):
        """Cumulative LP slice of the unallocated half
        claimed into one holder's paid ledger for the
        currency (section 13; the caller received no
        sats). Unknown/malformed holder or unknown
        currency raises ComposedError."""
        self._report(self._insurance.balances, currency)
        return self._unallocated_lp.paid(holder, currency)

    def unallocated_lp_claimable_total_sats(self,
                                            currency):
        """Sum of every known holder's claimable LP slice
        of the unallocated half for the currency, exited
        holders included (section 13). Reporting only:
        outstanding == claimable total + unattributed."""
        self._report(self._insurance.balances, currency)
        return self._unallocated_lp.claimable_total(
            currency)

    def unallocated_lp_unattributed_sats(self, currency):
        """LP slice outstanding not claimable by any
        known holder for the currency: the exact
        pre-pool/out-of-pair bucket plus the
        locked-genesis/index-dust residual (section 13).
        Reporting only; only the exact bucket below is
        sweepable, the residual is stranded."""
        self._report(self._insurance.balances, currency)
        return self._unallocated_lp.unattributed(currency)

    def unallocated_lp_collective_claimable_sats(
            self, currency):
        """The exact unattributed bucket for the
        currency -- pre-pool/out-of-pair LP increments
        not yet swept, which is all the collective
        claim_unallocated_lp moves (section 13).
        Reporting only."""
        self._report(self._insurance.balances, currency)
        return self._unallocated_lp.collective_claimable(
            currency)

    def keeper_claimable_sats(self, currency):
        """Roll-fee remainder owed to executing keepers,
        still in accrual (insurance.py)."""
        return self._report(
            self._insurance.keeper_claimable_sats, currency)

    def keeper_credited_sats(self, currency):
        """Cumulative roll-fee remainder ever credited to
        the currency (insurance.py collective total).
        Reporting only: credited == claimable + paid."""
        return self._report(
            self._insurance.keeper_credited_sats, currency)

    def keeper_paid_sats(self, currency):
        """Cumulative roll-fee remainder claimed out of
        accrual (insurance.py collective ledger)."""
        return self._report(
            self._insurance.keeper_paid_sats, currency)

    def keeper_ids(self, currency):
        """Sorted attributed keeper ids this currency has
        credited a roll-fee remainder to (insurance.py).
        Reporting only."""
        return self._report(
            self._insurance.keeper_ids, currency)

    def keeper_credited_sats_for(self, currency,
                                 keeper_id=None):
        """Cumulative roll-fee remainder ever credited to
        one keeper bucket; keeper_id=None is the
        unattributed bucket (insurance.py). Reporting
        only: buckets plus unattributed sum to the
        collective totals."""
        return self._report(
            self._insurance.keeper_credited_sats_for,
            currency, keeper_id)

    def keeper_claimable_sats_for(self, currency,
                                  keeper_id=None):
        """Roll-fee remainder owed to one keeper bucket,
        still in accrual; keeper_id=None is the
        unattributed bucket (insurance.py)."""
        return self._report(
            self._insurance.keeper_claimable_sats_for,
            currency, keeper_id)

    def keeper_paid_sats_for(self, currency, keeper_id=None):
        """Cumulative roll-fee remainder claimed out of
        accrual from one keeper bucket; keeper_id=None is
        the unattributed bucket (insurance.py)."""
        return self._report(
            self._insurance.keeper_paid_sats_for,
            currency, keeper_id)

    def hp_claimable_sats(self, currency):
        """Hedge-provider stability-fee remainder owed,
        still in accrual (insurance.py)."""
        return self._report(
            self._insurance.hp_claimable_sats, currency)

    def hp_credited_sats(self, currency):
        """Cumulative hedge-provider stability-fee
        remainder ever credited to the currency
        (insurance.py collective total). Reporting only:
        credited == claimable + paid."""
        return self._report(
            self._insurance.hp_credited_sats, currency)

    def hp_paid_sats(self, currency):
        """Cumulative hedge-provider stability-fee
        remainder claimed out of accrual (insurance.py
        collective ledger)."""
        return self._report(
            self._insurance.hp_paid_sats, currency)

    def hp_ids(self, currency):
        """Sorted attributed hedge-provider ids this
        currency has credited a stability-fee remainder
        to (insurance.py). Reporting only."""
        return self._report(
            self._insurance.hp_ids, currency)

    def hp_credited_sats_for(self, currency, hp_id=None):
        """Cumulative stability-fee remainder ever
        credited to one hedge-provider bucket; hp_id=None
        is the unattributed bucket (insurance.py).
        Reporting only: buckets plus unattributed sum to
        the collective totals."""
        return self._report(
            self._insurance.hp_credited_sats_for,
            currency, hp_id)

    def hp_claimable_sats_for(self, currency, hp_id=None):
        """Stability-fee remainder owed to one
        hedge-provider bucket, still in accrual;
        hp_id=None is the unattributed bucket
        (insurance.py)."""
        return self._report(
            self._insurance.hp_claimable_sats_for,
            currency, hp_id)

    def hp_paid_sats_for(self, currency, hp_id=None):
        """Cumulative stability-fee remainder claimed out
        of accrual from one hedge-provider bucket;
        hp_id=None is the unattributed bucket
        (insurance.py)."""
        return self._report(
            self._insurance.hp_paid_sats_for,
            currency, hp_id)

    # -- attributed-claim cadence (section 17) -----------------------
    #
    # Advisory judges only, mirroring pool_insurance_
    # claim_due (section 16): they derive the claimable
    # sats from the existing accessors, journal nothing,
    # mutate nothing and gate nothing -- a claim below
    # the threshold, at any age, still applies exactly as
    # before section 17. The trigger is permissionless
    # and unpaid; authentication binds the named identity
    # to its payout destination on the rollup, not the
    # trigger, which this prototype cannot enforce (the
    # claims are ledger moves, not payment). The optional
    # unclaimed-accrual age is a caller assertion: the
    # journals record no claim timestamps.

    @staticmethod
    def _judge_sats_claim(claimable_sats,
                          unclaimed_age_seconds,
                          max_unclaimed_age_seconds=
                          attributed_claim_policy
                          .MAX_UNCLAIMED_AGE_SECONDS):
        try:
            return attributed_claim_policy.judge_sats_claim(
                claimable_sats,
                unclaimed_age_seconds=unclaimed_age_seconds,
                max_unclaimed_age_seconds=
                max_unclaimed_age_seconds)
        except attributed_claim_policy \
                .AttributedClaimPolicyError as exc:
            raise ComposedError(str(exc)) from exc

    def keeper_claim_due(self, currency, keeper_id, *,
                         unclaimed_age_seconds=None):
        """Whether the named executing keeper's roll-fee
        remainder claim for the currency is due under the
        decided cadence (DECISIONS.md section 17: 100,000
        sats claimable or a 30-day-old unclaimed accrual,
        judged advisedly, gating nothing). keeper_id=None
        raises ComposedError: the unattributed bucket has
        no payee and is never the triggerer's. An unknown
        currency, a malformed or unknown keeper, or a
        malformed age likewise raises ComposedError,
        mutating and journaling nothing."""
        if keeper_id is None:
            raise ComposedError(
                "keeper_claim_due needs a named keeper: the "
                "unattributed bucket has no payee and is "
                "never the triggerer's (section 17); "
                "refusing whole, mutating nothing")
        return self._judge_sats_claim(
            self.keeper_claimable_sats_for(currency,
                                           keeper_id),
            unclaimed_age_seconds)

    def hp_claim_due(self, currency, hp_id, *,
                     unclaimed_age_seconds=None):
        """Whether the named hedge provider's stability-
        fee remainder claim for the currency is due under
        the decided cadence (DECISIONS.md section 17:
        100,000 sats claimable or a 30-day-old unclaimed
        accrual, judged advisedly, gating nothing).
        hp_id=None raises ComposedError: the unattributed
        bucket has no payee and is never the triggerer's.
        An unknown currency, a malformed or unknown hedge
        provider, or a malformed age likewise raises
        ComposedError, mutating and journaling nothing."""
        if hp_id is None:
            raise ComposedError(
                "hp_claim_due needs a named hedge provider: "
                "the unattributed bucket has no payee and "
                "is never the triggerer's (section 17); "
                "refusing whole, mutating nothing")
        return self._judge_sats_claim(
            self.hp_claimable_sats_for(currency, hp_id),
            unclaimed_age_seconds)

    def unallocated_insurance_claim_due(
            self, currency, *, unclaimed_age_seconds=None):
        """Whether the unallocated insurance slice claim
        into the currency's fund is due under the decided
        cadence (DECISIONS.md section 17: 100,000 sats
        claimable or a 30-day-old unclaimed accrual,
        judged advisedly, gating nothing; the production
        duty piggybacks unpaid on the re-centring keeper
        process, like section 16, and these sats count
        toward coverage once claimed, unlike section 16's
        in-kind cents). An unknown currency or a
        malformed age raises ComposedError, mutating and
        journaling nothing."""
        return self._judge_sats_claim(
            self.unallocated_insurance_claimable_sats(
                currency),
            unclaimed_age_seconds)

    def unallocated_lp_claim_due_for(
            self, currency, holder, *,
            unclaimed_age_seconds=None):
        """Whether one holder's unallocated-LP slice
        claim for the currency is due under the decided
        cadence (DECISIONS.md section 17: 100,000 sats
        claimable or a 365-day-old unclaimed accrual --
        the dispersed-small-holder reminder, not the
        30-day rule -- judged advisedly, gating nothing).
        An unknown currency, a malformed or unknown holder
        (None included: no payee), or a malformed age
        raises ComposedError, mutating and journaling
        nothing."""
        return self._judge_sats_claim(
            self.unallocated_lp_claimable_sats_for(
                currency, holder),
            unclaimed_age_seconds,
            attributed_claim_policy
            .UNALLOCATED_LP_MAX_UNCLAIMED_AGE_SECONDS)

    def draw_count(self, currency):
        return self._report(self._insurance.draw_count, currency)

    def drawn_sats(self, currency):
        """Cumulative covered part of draw() shortfalls
        for the currency (insurance.py). Reporting only:
        drawn + uncovered == sum of all draw()
        shortfalls."""
        return self._report(self._insurance.drawn_sats, currency)

    def uncovered_sats(self, currency):
        """Cumulative uncovered part of draw() shortfalls
        for the currency, the recorded pro-rata haircut
        amount (insurance.py). Reporting only; the
        per-holder allocation of one draw's amount is
        haircut_allocation_sats below (section 18)."""
        return self._report(
            self._insurance.uncovered_sats, currency)

    def haircut_allocation_sats(self, currency, uncovered_sats,
                                holder_balances_cents,
                                supply_at_draw_cents, draw_seq):
        """Per-holder pro-rata allocation of one draw's
        uncovered sats (insurance.py, DECISIONS.md
        section 18): largest-remainder exact-sum over
        the event-time holder snapshot. Reporting only:
        mutates and journals nothing, debits nobody. A
        malformed snapshot, an amount over the currency's
        cumulative uncovered total, or an unknown
        currency raises ComposedError."""
        return self._report(
            self._insurance.haircut_allocation_sats, currency,
            uncovered_sats, holder_balances_cents,
            supply_at_draw_cents, draw_seq)

    def holder_settlement_escrow_sats(self, currency):
        """Covered sats in the currency's holder-settlement
        escrow (insurance.py, DECISIONS.md section 19).
        Reporting only."""
        return self._report(
            self._insurance.holder_settlement_escrow_sats,
            currency)

    def holder_settlement_escrow_cents(self, currency):
        """In-kind cents in the currency's holder-settlement
        escrow (insurance.py, section 19). Reporting only."""
        return self._report(
            self._insurance.holder_settlement_escrow_cents,
            currency)

    def obligation(self, obligation_ref):
        """One derived section 19 obligation by reference,
        or None (insurance.py). Reporting only."""
        return self._report(self._insurance.obligation,
                            obligation_ref)

    def obligations(self, currency=None):
        """Every derived section 19 obligation, keyed by
        reference (insurance.py). Reporting only."""
        return self._report(self._insurance.obligations,
                            currency)

    def stability_unpaid_sats(self, currency):
        """Cumulative stability unpaid at redeem
        settlements for the currency (insurance.py).
        Reporting only: a shortfall candidate, never
        automatically drawn."""
        return self._report(
            self._insurance.stability_unpaid_sats, currency)

    def target_cents(self, currency):
        return self._report(self._insurance.target_cents, currency)

    def coverage_bps(self, currency, price_cents):
        return self._report(
            self._insurance.coverage_bps, currency, price_cents)

    def in_kind_coverage_bps(self, currency):
        """In-kind balance as bps of the same currency's
        supply, cents against cents (insurance.py).
        Hypothetical reporting only: in-kind counts zero
        toward decided coverage, the target and every
        transition (section 12); this only shows its
        face size."""
        return self._report(
            self._insurance.in_kind_coverage_bps, currency)

    def coverage_bps_including_in_kind(self, currency,
                                       price_cents):
        """Hypothetical face sum if in-kind counted
        (insurance.py). Reporting only: section 12
        decided this is not coverage; never used by any
        transition, claim, draw or target gate."""
        return self._report(
            self._insurance.coverage_bps_including_in_kind,
            currency, price_cents)

    def in_kind_counted_cents(self, currency):
        """In-kind cents counted toward coverage/target:
        always 0 (insurance.py, section 12)."""
        return self._report(
            self._insurance.in_kind_counted_cents, currency)

    def decided_coverage_bps(self, currency, price_cents):
        """Official decided coverage, sats only with
        in-kind counted at zero (insurance.py,
        section 12). Reporting only."""
        return self._report(
            self._insurance.decided_coverage_bps,
            currency, price_cents)

    def coverage_target_met(self, currency, price_cents):
        """Whether decided coverage reaches the 500 bps
        target; in-kind cannot meet it (insurance.py,
        section 12). Reporting only, None at zero
        supply."""
        return self._report(
            self._insurance.coverage_target_met,
            currency, price_cents)

    def coverage_shortfall_bps(self, currency, price_cents):
        """Bps of decided coverage missing to the
        500 bps target; in-kind closes none of it
        (insurance.py, section 12). Reporting only,
        None at zero supply."""
        return self._report(
            self._insurance.coverage_shortfall_bps,
            currency, price_cents)

    def stability(self, vault_id):
        return self._insurance.stability(vault_id)

    def payable_sats(self, vault_id):
        return self._report(self._insurance.payable_sats, vault_id)

    @staticmethod
    def _report(fn, *args):
        try:
            return fn(*args)
        except insurance.InsuranceError as exc:
            raise ComposedError(str(exc)) from exc

    # -- transitions ---------------------------------------------------

    def mint(self, vault_id, rnd, *, stress_fired, breaker_active,
             now, current_supply_usd_cents=None,
             mint_usd_cents=None):
        """Mint through the insurance keeper (fee routed).
        Under a composed cap ladder the caller-supplied
        USD-equivalent figures are required and judged
        against the vault currency's current tier cap
        before anything books or journals, and the cap
        facts are journaled on the mint entry (header);
        without a ladder the figures must be absent."""
        cap_facts = None
        if self._cap_ladder is not None:
            state = self.engine.vault(vault_id) \
                if isinstance(vault_id, str) else None
            if state is None:
                raise ComposedError(
                    f"vault {vault_id!r} is not open in the "
                    "engine, so its currency's supply cap "
                    "cannot judge this mint; refusing before "
                    "booking or journaling anything")
            cap_facts = self._cap_check(
                state["currency"], current_supply_usd_cents,
                mint_usd_cents, "minting", rnd=rnd,
                mint_cents=state["mint_cents"])
        else:
            self._cap_check(None, current_supply_usd_cents,
                            mint_usd_cents, "minting")
        round_hash = self._round_hash(rnd)
        before = self._lens()
        result = self._call(self._insurance.mint, vault_id, rnd,
                            stress_fired=stress_fired,
                            breaker_active=breaker_active, now=now)
        # Attribute the applied mint's LP-slice increment
        # (section 13; a refused mint journals no
        # mint_fee and attributes nothing).
        self._unallocated_lp.apply_insurance_slice(
            self._insurance.journal[before[0]:])
        body = {
            "kind": "mint", "vault_id": vault_id,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "engine_journal_seq": result.engine_journal_seq,
            "now": now}
        if cap_facts is not None:
            body.update(cap_facts)
        self._append(before, body)
        return result

    # -- cap-ladder evidence (header) --------------------------------

    def _cap_evidence(self, kind, method, *args):
        ladder = self._require_cap_ladder(
            f"recording {kind} evidence")
        before = self._lens()
        try:
            entry = method(ladder, *args)
        except cap_ladder_module.CapLadderError as exc:
            raise ComposedError(str(exc)) from exc
        body = {"kind": kind,
                "cap_ladder_journal_seq": entry["seq"]}
        for field in _BASE_FIELDS[kind]:
            if field in entry and field not in (
                    "seq", "prev_hash", "kind", "entry_hash"):
                body[field] = entry[field]
        self._append(before, body)
        return entry

    def record_cap_draw(self, currency, now):
        """Record an insurance-fund draw on the composed
        cap ladder: scaling pauses for the currency until
        a post-mortem (cap_ladder.py). Journaled here by
        slice; refusals journal nothing anywhere."""
        return self._cap_evidence(
            "cap_draw",
            cap_ladder_module.CapLadder.record_draw,
            currency, now)

    def record_cap_depeg(self, currency, magnitude_bps,
                         duration_seconds, now):
        """Record an observed depeg on the composed cap
        ladder (cap_ladder.py). Journaled here by slice;
        refusals journal nothing anywhere."""
        return self._cap_evidence(
            "cap_depeg",
            cap_ladder_module.CapLadder.record_depeg,
            currency, magnitude_bps, duration_seconds, now)

    def record_cap_post_mortem(self, currency, now):
        """Record the public post-mortem clearing a
        currency's scaling pause on the composed cap
        ladder (cap_ladder.py). Journaled here by slice;
        refusals journal nothing anywhere."""
        return self._cap_evidence(
            "cap_post_mortem",
            cap_ladder_module.CapLadder.record_post_mortem,
            currency, now)

    def advance_cap_tier(self, currency, now, rnd=None):
        """Promote a currency one supply-cap tier on the
        composed cap ladder iff its clean period elapsed
        (cap_ladder.py). Journaled here by slice; an
        unmet advance refuses whole, journaling nothing
        anywhere."""
        supply = self.engine.supply_cents(currency) \
            if isinstance(currency, str) else 0
        if supply == 0:
            fund_usd = supply_usd = 0
        else:
            supply_usd = self._usd_cents(currency, supply, rnd)
            usd = rnd.get("btc_usd_twap_cents") \
                if isinstance(rnd, dict) else None
            if supply_usd is None or not _is_int(usd):
                raise ComposedError(
                    "advancing a cap with outstanding supply "
                    "requires an attested round to value fund "
                    "and supply (SOL-03 gate)")
            fund_usd = self._insurance.fund_sats(currency) \
                * usd // 100_000_000
        ladder = self._require_cap_ladder("recording cap_advance evidence")
        before = self._lens()
        try:
            entry = ladder.advance(currency, now,
                                   fund_usd_cents=fund_usd,
                                   supply_usd_cents=supply_usd)
        except cap_ladder_module.CapLadderError as exc:
            raise ComposedError(str(exc)) from exc
        body = {"kind": "cap_advance",
                "cap_ladder_journal_seq": entry["seq"]}
        for field in _BASE_FIELDS["cap_advance"]:
            if field in entry and field not in (
                    "seq", "prev_hash", "kind", "entry_hash"):
                body[field] = entry[field]
        self._append(before, body)
        return entry

    def watch(self, vault_id):
        """Watch a vault minted through here for auto-roll.
        A vault the insurance keeper does not track as open
        refuses before anything is journaled: watching it
        would strand its payable at the first roll."""
        state = self._insurance.stability(vault_id)
        if state is None or state["status"] != "open":
            raise ComposedError(
                f"vault {vault_id!r} is not tracked open by the "
                "insurance keeper; mint it through here before "
                "watching, so its stability payable is never "
                "stranded by an auto-roll")
        before = self._lens()
        entry = self._call(self._autoroll.watch, vault_id)
        self._append(before, {"kind": "watch", "vault_id": vault_id})
        return entry

    def unwatch(self, vault_id):
        """Remove a watched lineage through the auto-roll
        keeper, journaled here by slice like watch. Works
        for a still-open vault and for a stranded watch
        (redeemed/settled or bypass-rolled); the discarded
        due flag is recorded. An unwatched, unknown or
        non-string vault refuses and mutates and records
        nothing. After unwatch a manual roll of the vault
        is allowed again. Returns the auto-roll journal
        entry, as watch does."""
        before = self._lens()
        entry = self._call(self._autoroll.unwatch, vault_id)
        self._append(before, {
            "kind": "unwatch", "vault_id": vault_id,
            "root_id": entry["root_id"],
            "generation": entry["generation"],
            "due_before": entry["due_before"],
            "vault_status": entry["vault_status"]})
        return entry

    def step(self, vault_id, rnd, *, stress_fired, breaker_active,
             now, rate_bps=insurance.STABILITY_DEFAULT_BPS,
             keeper_id=None):
        """Present one round to the auto-roll keeper. A due
        step reaching booking rolls through the insurance
        keeper: stability accrues to now at rate_bps, the
        payable carries to the successor and the roll-fee
        remainder credits keeper_id's bucket (None
        unattributed; header). A malformed keeper_id
        refuses before anything books or journals; on a
        check step the identity is recorded and unused,
        like the rate."""
        self._require_rate(rate_bps)
        self._require_keeper_id(keeper_id)
        round_hash = self._round_hash(rnd)
        before = self._lens()
        self._pending_rate_bps = rate_bps
        self._pending_keeper_id = keeper_id
        try:
            result = self._call(
                self._autoroll.step, vault_id, rnd,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now)
        finally:
            self._pending_rate_bps = None
            self._pending_keeper_id = None
        carried = None
        if result.action == autoroll.ACTION_ROLLED:
            carried = self._insurance.journal[-1][
                "payable_carried_sats"]
        self._append(before, {
            "kind": "step", "vault_id": vault_id,
            "successor_vault_id": result.successor_vault_id,
            "watched_vault_id_after": result.watched_vault_id,
            "generation_after": result.generation,
            "action": result.action, "due_after": result.due,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "engine_journal_seq":
                result.entry["engine_journal_seq"],
            "failures": list(result.failures), "now": now,
            "rate_bps": rate_bps, "keeper_id": keeper_id,
            "payable_carried_sats": carried})
        return result

    def redeem(self, vault_id, rnd, *, stress_fired,
               breaker_active, now,
               rate_bps=insurance.STABILITY_DEFAULT_BPS,
               hp_id=None):
        """Redeem through the insurance keeper (accrue to now,
        route the fee, settle the payable into hp_id's
        bucket, None unattributed; header). A malformed
        hp_id refuses before anything accrues, books or
        journals. A watched vault may redeem; its watch is
        then stranded until unwatch() cleans it up
        (header)."""
        self._require_hp_id(hp_id)
        round_hash = self._round_hash(rnd)
        before = self._lens()
        result = self._call(
            self._insurance.redeem, vault_id, rnd,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            rate_bps=rate_bps, hp_id=hp_id)
        # Attribute the applied redeem's LP-slice
        # increment (section 13; a refused redeem leaves
        # only its accrual, which attributes nothing).
        self._unallocated_lp.apply_insurance_slice(
            self._insurance.journal[before[0]:])
        self._append(before, {
            "kind": "redeem", "vault_id": vault_id,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "engine_journal_seq": result.engine_journal_seq,
            "now": now, "rate_bps": rate_bps,
            "hp_id": hp_id,
            "stability_paid_sats":
                result.entry["stability_paid_sats"]
                if result.applied else None})
        return result

    def gap_settle(self, vault_id, rnd, *, stress_fired,
                   breaker_active, now,
                   rate_bps=insurance.STABILITY_DEFAULT_BPS):
        """Gap-settle through the insurance keeper (accrue
        to now, whole collateral to the user side, derived
        section 19 obligation journaled; insurance.py
        header). A watched vault may gap-settle; its watch
        is then stranded until unwatch() cleans it up,
        like a watched redeem."""
        round_hash = self._round_hash(rnd)
        before = self._lens()
        result = self._call(
            self._insurance.gap_settle, vault_id, rnd,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            rate_bps=rate_bps)
        self._append(before, {
            "kind": "gap_settle", "vault_id": vault_id,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "engine_journal_seq": result.engine_journal_seq,
            "now": now, "rate_bps": rate_bps,
            "stability_unpaid_sats":
                result.entry["stability_unpaid_sats"]
                if result.applied else None,
            "obligation_ref":
                result.entry["obligation_ref"]
                if result.applied else None,
            "shortfall_sats":
                result.entry["shortfall_sats"]
                if result.applied else None})
        return result

    def roll(self, vault_id, successor_vault_id, rnd, *,
             stress_fired, breaker_active, now,
             rate_bps=insurance.STABILITY_DEFAULT_BPS,
             keeper_id=None):
        """Manual roll through the insurance keeper, for an
        unwatched vault only: a watched vault rolls through
        step() so its due-flag discipline is not bypassed
        (unwatch() it first to roll manually). The roll-fee
        remainder credits keeper_id's bucket (None
        unattributed; header); a malformed keeper_id
        refuses before anything accrues, books or
        journals."""
        self._require_keeper_id(keeper_id)
        if isinstance(vault_id, str) \
                and vault_id in self._autoroll.watched():
            raise ComposedError(
                f"vault {vault_id!r} is watched; roll it "
                "through step() so the due flag, successor "
                "naming and payable carry stay composed -- "
                "nothing accrued, booked or journaled")
        round_hash = self._round_hash(rnd)
        before = self._lens()
        result = self._call(
            self._insurance.roll, vault_id, successor_vault_id,
            rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now,
            rate_bps=rate_bps, keeper_id=keeper_id)
        self._append(before, {
            "kind": "roll", "vault_id": vault_id,
            "successor_vault_id": successor_vault_id,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "engine_journal_seq": result.engine_journal_seq,
            "now": now, "rate_bps": rate_bps,
            "keeper_id": keeper_id,
            "payable_carried_sats":
                result.entry["payable_carried_sats"]
                if result.applied else None})
        return result

    def accrue(self, vault_id, now,
               rate_bps=insurance.STABILITY_DEFAULT_BPS):
        """Accrue stability through the insurance keeper."""
        before = self._lens()
        entry = self._call(self._insurance.accrue, vault_id, now,
                           rate_bps=rate_bps)
        self._append(before, {
            "kind": "accrue", "vault_id": vault_id, "now": now,
            "rate_bps": rate_bps,
            "amount_sats": entry["amount_sats"],
            "payable_after_sats": entry["payable_after_sats"]})
        return entry

    def draw(self, obligation_ref):
        """Draw on one derived obligation by reference only
        (insurance.py draw, DECISIONS.md section 19),
        journaled here by slice. Permissionless and unpaid;
        covered sats land in the currency's
        holder-settlement escrow, never with the caller.
        Refusals -- malformed/unknown/future reference,
        reuse -- raise ComposedError and mutate and record
        nothing."""
        before = self._lens()
        entry = self._call(self._insurance.draw,
                           obligation_ref)
        self._append(before, {
            "kind": "draw", "currency": entry["currency"],
            "obligation_ref": obligation_ref,
            "shortfall_sats": entry["shortfall_sats"],
            "covered_sats": entry["covered_sats"],
            "uncovered_sats": entry["uncovered_sats"],
            "escrow_balance_after":
                entry["escrow_balance_after"]})
        return entry

    def draw_in_kind(self, obligation_ref):
        """Draw in kind on one obligation's uncovered
        residual by reference only (insurance.py
        draw_in_kind, DECISIONS.md section 19), journaled
        here by slice like draw. Only after the same
        obligation's sats draw, partial payment into the
        holder-settlement in-kind escrow, single-shot.
        Refusals raise ComposedError and mutate and record
        nothing."""
        before = self._lens()
        entry = self._call(self._insurance.draw_in_kind,
                           obligation_ref)
        self._append(before, {
            "kind": "draw_in_kind",
            "currency": entry["currency"],
            "obligation_ref": obligation_ref,
            "obligation_cents": entry["obligation_cents"],
            "amount_cents": entry["amount_cents"],
            "uncovered_cents": entry["uncovered_cents"],
            "in_kind_balance_after":
                entry["in_kind_balance_after"],
            "escrow_in_kind_balance_after":
                entry["escrow_in_kind_balance_after"]})
        return entry

    def claim_unallocated_insurance(self, currency):
        """Claim the insurance slice of the unallocated
        half of mint/redeem fees into this currency's fund
        (insurance.py claim_unallocated_insurance),
        journaled here by slice like draw. Refusals --
        unknown currency, or nothing claimable (no fees
        yet, or a second claim with no new fees) -- raise
        ComposedError and mutate and record nothing. The
        caller receives nothing. Section 17 decides the
        trigger (permissionless, unpaid, piggybacking on
        the re-centring keeper process) and the advisory
        cadence unallocated_insurance_claim_due judges,
        gating nothing, so a below-threshold claim still
        applies."""
        before = self._lens()
        entry = self._call(
            self._insurance.claim_unallocated_insurance,
            currency)
        self._append(before, {
            "kind": "claim_unallocated_insurance",
            "currency": currency,
            "amount_sats": entry["amount_sats"],
            "unallocated_balance_after":
                entry["unallocated_balance_after"],
            "fund_balance_after": entry["fund_balance_after"]})
        return entry

    def claim_unallocated_lp(self, currency):
        """Collectively claim the exact unattributed
        bucket of the LP slice of the unallocated half
        of mint/redeem fees (DECISIONS.md section 13;
        header): only increments credited with no open
        pool containing the currency (pre-pool or
        out-of-pair), through insurance.py's internal
        partial claim, journaled here by slice like draw
        in the unchanged claim_unallocated_lp shape. It
        never sweeps a holder's attributed claimable
        (claim_unallocated_lp_for claims that per holder)
        and never the locked-genesis/index-dust residual
        (index dust can still attribute on later flow, so
        sweeping it would pay the same sats twice; the
        residual is stranded). With no pool ever opened
        the bucket is the whole outstanding slice, so
        the legacy collective claim is unchanged there.
        Refusals -- unknown currency, or an empty bucket
        (no pre-pool/out-of-pair fees, or a second claim
        with no new such fees) -- raise ComposedError
        and mutate and record nothing. The caller
        receives nothing. Section 17 decides the trigger
        (permissionless, unpaid; this unattributed bucket
        has no payee and is never the triggerer's) and
        the advisory cadence, gating nothing."""
        self._report(self._insurance.balances, currency)
        amount = self._unallocated_lp.collective_claimable(
            currency)
        if amount == 0:
            raise ComposedError(
                f"no exact unattributed (pre-pool or "
                f"out-of-pair) LP slice is claimable for "
                f"{currency}; holder-attributed accrual is "
                "claimed per holder by "
                "claim_unallocated_lp_for and the "
                "locked-genesis/index-dust residual is "
                "stranded, so the collective claim sweeps "
                "neither -- refusing the claim whole")
        if amount > self.unallocated_lp_claimable_sats(
                currency):
            raise ComposedError(
                f"exact unattributed LP bucket of {amount} "
                f"sats exceeds the outstanding LP slice "
                f"for {currency}; refusing the claim whole")
        before = self._lens()
        entry = self._call(
            self._insurance._claim_unallocated_lp_amount,
            currency, amount)
        self._unallocated_lp.apply_collective(currency,
                                              amount)
        self._append(before, {
            "kind": "claim_unallocated_lp",
            "currency": currency,
            "amount_sats": entry["amount_sats"],
            "unallocated_balance_after":
                entry["unallocated_balance_after"],
            "lp_paid_after": entry["lp_paid_after"]})
        return entry

    def claim_unallocated_lp_for(self, holder, currency):
        """Claim one holder's whole claimable LP slice
        of the unallocated half of mint/redeem fees for
        the currency (DECISIONS.md section 13; header),
        through insurance.py's internal partial claim,
        journaled here by slice as
        claim_unallocated_lp_for. No amount argument
        exists: the claim is the holder's derived
        claimable (settled plus pending fee-per-share
        accrual), exactly. Refusals -- malformed or
        unknown holder (not the genesis holder, never
        deposited), unknown currency, or zero claimable
        (no attributed flow yet, or a second claim with
        no new flow) -- raise ComposedError and mutate
        and record nothing. The caller receives no sats:
        claimable moves to that holder's paid ledger
        (unallocated_lp_paid_sats_for), the identity is
        a caller assertion here, and real sats transfer
        awaits the rollup destination binding of section
        17, which decides the trigger (permissionless,
        unpaid) and the advisory cadence
        unallocated_lp_claim_due_for judges, gating
        nothing. Works after a full exit."""
        self._unallocated_lp._require_holder_name(holder)
        self._report(self._insurance.balances, currency)
        amount = self._unallocated_lp.claimable(holder,
                                                currency)
        if amount == 0:
            raise ComposedError(
                f"no unallocated LP slice is claimable "
                f"for holder {holder!r} in {currency}; "
                "refusing the claim whole")
        if amount > self.unallocated_lp_claimable_sats(
                currency):
            raise ComposedError(
                f"holder {holder!r} claimable LP slice "
                f"of {amount} sats exceeds the "
                f"outstanding LP slice for {currency}; "
                "refusing the claim whole")
        before = self._lens()
        entry = self._call(
            self._insurance._claim_unallocated_lp_amount,
            currency, amount)
        holder_paid_after = \
            self._unallocated_lp.apply_claim_for(
                holder, currency, amount)
        self._append(before, {
            "kind": "claim_unallocated_lp_for",
            "holder": holder,
            "currency": currency,
            "amount_sats": entry["amount_sats"],
            "unallocated_balance_after":
                entry["unallocated_balance_after"],
            "lp_paid_after": entry["lp_paid_after"],
            "holder_paid_after": holder_paid_after})
        return entry

    def claim_keeper_fees(self, currency, keeper_id=None):
        """Claim one keeper bucket's accrued roll-fee
        remainder for this currency out of accrual
        (insurance.py claim_keeper_fees), journaled here
        by slice like draw. keeper_id=None claims only
        the unattributed bucket; there is no collective
        sweep of attributed accrual. Refusals -- unknown
        currency, malformed keeper_id, or nothing
        claimable for that bucket (no charged roll yet, or
        a second claim with no new roll fee) -- raise
        ComposedError and mutate and record nothing. The
        caller receives nothing. Section 17 decides the
        trigger (permissionless, unpaid; authentication
        binds identity to payout destination on the
        rollup) and the advisory cadence keeper_claim_due
        judges, gating nothing (insurance.py)."""
        self._require_keeper_id(keeper_id)
        before = self._lens()
        entry = self._call(
            self._insurance.claim_keeper_fees, currency,
            keeper_id)
        self._append(before, {
            "kind": "claim_keeper_fees",
            "currency": currency,
            "amount_sats": entry["amount_sats"],
            "keeper_claimable_balance_after":
                entry["keeper_claimable_balance_after"],
            "keeper_paid_after": entry["keeper_paid_after"],
            "keeper_id": entry["keeper_id"],
            "keeper_paid_for_after":
                entry["keeper_paid_for_after"]})
        return entry

    def claim_hp_fees(self, currency, hp_id=None):
        """Claim one hedge-provider bucket's accrued
        stability-fee remainder for this currency out of
        accrual (insurance.py claim_hp_fees), journaled
        here by slice like draw. hp_id=None claims only
        the unattributed bucket; there is no collective
        sweep of attributed accrual. Refusals -- unknown
        currency, malformed hp_id, or nothing claimable
        for that bucket (no stability settlement yet, or a
        second claim with no new settlement) -- raise
        ComposedError and mutate and record nothing. The
        caller receives nothing. Section 17 decides the
        trigger (permissionless, unpaid; authentication
        binds identity to payout destination on the
        rollup) and the advisory cadence hp_claim_due
        judges, gating nothing (insurance.py)."""
        self._require_hp_id(hp_id)
        before = self._lens()
        entry = self._call(
            self._insurance.claim_hp_fees, currency, hp_id)
        self._append(before, {
            "kind": "claim_hp_fees",
            "currency": currency,
            "amount_sats": entry["amount_sats"],
            "hp_claimable_balance_after":
                entry["hp_claimable_balance_after"],
            "hp_paid_after": entry["hp_paid_after"],
            "hp_id": entry["hp_id"],
            "hp_paid_for_after": entry["hp_paid_for_after"]})
        return entry

    def open_pool(self, rnd, *, stress_fired, breaker_active,
                  now, cl_base_cents, cl_quote_cents,
                  cl_range_bps=amm.GENESIS_CL_RANGE_BPS,
                  ss_base_cents, ss_quote_cents,
                  ss_amplification=amm.GENESIS_SS_AMPLIFICATION,
                  genesis_lp_holder=None,
                  recentre_keeper_carve_percent=
                  amm.GENESIS_RECENTRE_KEEPER_CARVE_PERCENT,
                  recentre_keeper_bounty_cap_quote_cents=
                  amm.GENESIS_RECENTRE_KEEPER_BOUNTY_CAP_QUOTE_CENTS):
        """Open the composed pool at the presented round's
        rate; reserves are explicit terms, A and the CL
        range default to the council-decided genesis values
        (DECISIONS.md section 7, bound_amm.py), the
        optional genesis_lp_holder names who owns the
        genesis shares (default None: locked/unowned,
        exactly as before), and the keeper carve/cap
        genesis terms (section 14) default to 5% of the
        LP slice and a 200 quote-cent bounty cap,
        journaled here and in the bound slice. A rejected
        booking leaves the pool unopened and is recorded
        here and in the bound booking ledger; caller
        errors raise journaling nothing."""
        bound = self._require_router("opening the pool").bound_amm
        if genesis_lp_holder is not None and (
                not isinstance(genesis_lp_holder, str)
                or not genesis_lp_holder):
            raise ComposedError(
                "genesis_lp_holder is not None or a non-empty "
                "string; refusing before booking or "
                "journaling anything")
        if type(recentre_keeper_carve_percent) is not int \
                or not 0 <= recentre_keeper_carve_percent \
                <= 100:
            raise ComposedError(
                "recentre_keeper_carve_percent is not an "
                "integer in [0, 100]; refusing before "
                "booking or journaling anything")
        if type(recentre_keeper_bounty_cap_quote_cents) \
                is not int \
                or recentre_keeper_bounty_cap_quote_cents < 0:
            raise ComposedError(
                "recentre_keeper_bounty_cap_quote_cents is "
                "not a non-negative integer; refusing "
                "before booking or journaling anything")
        round_hash = self._round_hash(rnd)
        terms = {"cl_base_cents": cl_base_cents,
                 "cl_quote_cents": cl_quote_cents,
                 "cl_range_bps": cl_range_bps,
                 "ss_base_cents": ss_base_cents,
                 "ss_quote_cents": ss_quote_cents,
                 "ss_amplification": ss_amplification,
                 "recentre_keeper_carve_percent":
                     recentre_keeper_carve_percent,
                 "recentre_keeper_bounty_cap_quote_cents":
                     recentre_keeper_bounty_cap_quote_cents}
        before = self._lens()
        try:
            result = bound.open(
                rnd, stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                genesis_lp_holder=genesis_lp_holder, **terms)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc
        # Register the genesis holder at zero debt
        # (section 13; a refused open journals no genesis
        # and registers nothing).
        self._unallocated_lp.apply_bound_slice(
            bound.journal[before[3]:])
        self._append(before, {
            "kind": "pool_open", "round_hash": round_hash,
            "now": now, "stress_fired": stress_fired,
            "breaker_active": breaker_active, **terms,
            "genesis_lp_holder": genesis_lp_holder,
            "genesis_shares": result.entry["genesis_shares"]
            if result.applied else None,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "bound_journal_seq": result.journal_seq})
        return result

    def recentre_pool(self, rnd, *, stress_fired,
                      breaker_active, now, keeper_id=None):
        """Re-centre the composed pool on the presented
        round (bound_amm.py). A rejected booking leaves the
        pool unchanged and is recorded; caller errors raise
        journaling nothing. keeper_id optionally names the
        re-centring keeper for the section 14 bounty
        (None: no bounty); it is recorded here and, when
        the re-centring applies, in the bound slice it
        must match on replay, so a keeper transition made
        by bypassing this keeper fails load. Eligibility
        is judged in the bound layer from journaled
        inputs; a malformed keeper_id refuses whole
        before booking or journaling, as does a
        re-centring partial cadence enforcement refuses
        (DECISIONS.md section 15: breaker_hold, or
        inside the 30-minute interval below the hard
        threshold) -- ComposedError, round unburned,
        nothing journaled here or in the bound slice."""
        bound = self._require_router(
            "re-centring the pool").bound_amm
        self._require_keeper_id(keeper_id)
        round_hash = self._round_hash(rnd)
        before = self._lens()
        try:
            result = bound.recentre(
                rnd, stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                keeper_id=keeper_id)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc
        self._append(before, {
            "kind": "pool_recentre", "round_hash": round_hash,
            "now": now, "stress_fired": stress_fired,
            "breaker_active": breaker_active,
            "keeper_id": keeper_id,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "bound_journal_seq": result.journal_seq})
        return result

    def deposit_pool(self, holder, base_cents, quote_cents, *,
                     breaker_active=False, now=None):
        """Deposit base/quote cents into the composed pool,
        minting LP shares priced at the last booked centre
        (bound_amm.py, delegated unchanged). During a
        breaker the section 10 gate pauses the deposit with
        swaps; the context is journaled. Returns the bound
        layer's DepositResult. Any refusal raises
        ComposedError and mutates and records nothing -- no
        round is presented, so nothing books."""
        bound = self._require_router(
            "depositing into the pool").bound_amm
        before = self._lens()
        try:
            result = bound.deposit(holder, base_cents,
                                   quote_cents,
                                   breaker_active=breaker_active,
                                   now=now)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc
        # Settle and charge the deposit's reward debt
        # (section 13), mirroring amm.py.
        self._unallocated_lp.apply_bound_slice(
            bound.journal[before[3]:])
        self._append(before, {
            "kind": "pool_deposit", "holder": holder,
            "base_cents": base_cents,
            "quote_cents": quote_cents,
            "breaker_active": breaker_active, "now": now,
            "shares_minted": result.shares_minted,
            "holder_shares": result.holder_shares,
            "total_shares": result.total_shares,
            "bound_journal_seq": result.journal_seq})
        return result

    def withdraw_pool(self, holder, shares):
        """Burn LP shares for the proportional slice of each
        sub-pool's reserves, floored; fee balances are
        never paid on withdraw (the accrued LP fee claim
        is separate and stays claimable -- header).
        Returns the bound layer's WithdrawResult. Any
        refusal raises ComposedError and mutates and
        records nothing; pool closure / last-LP full exit
        refuses in the pool. Withdraw never pauses during
        a breaker (header)."""
        bound = self._require_router(
            "withdrawing from the pool").bound_amm
        before = self._lens()
        try:
            result = bound.withdraw(holder, shares)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc
        # Settle the pre-burn accrual and release the
        # burned shares' reward debt (section 13); the
        # settled claim survives a full exit.
        self._unallocated_lp.apply_bound_slice(
            bound.journal[before[3]:])
        self._append(before, {
            "kind": "pool_withdraw", "holder": holder,
            "shares": shares,
            "base_payout_cents": result.base_payout_cents,
            "quote_payout_cents": result.quote_payout_cents,
            "holder_shares": result.holder_shares,
            "total_shares": result.total_shares,
            "bound_journal_seq": result.journal_seq})
        return result

    def claim_pool_lp_fees(self, holder):
        """Pay the holder's accrued LP fee claim in kind per
        currency (bound_amm.py, delegated unchanged; works
        after a full exit). Returns the bound layer's
        ClaimLpFeesResult. Any refusal -- unknown holder,
        zero total claimable, a second claim after payout
        -- raises ComposedError and mutates and records
        nothing; no round is presented, so nothing books.
        Claims never pause during a breaker (header)."""
        bound = self._require_router(
            "claiming pool LP fees").bound_amm
        before = self._lens()
        try:
            result = bound.claim_lp_fees(holder)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc
        self._append(before, {
            "kind": "pool_claim_lp_fees", "holder": holder,
            "base_payout_cents": result.base_payout_cents,
            "quote_payout_cents": result.quote_payout_cents,
            "holder_shares": result.holder_shares,
            "total_shares": result.total_shares,
            "bound_journal_seq": result.journal_seq})
        return result

    def claim_pool_insurance_fees(self):
        """Pay the pool's outstanding insurance allocation
        in kind per currency (bound_amm.py, delegated
        unchanged) and credit each positive payout to that
        currency's in-kind ledger in the insurance keeper
        (insurance.py credit_in_kind), atomically in this
        operation's journal slice: credited == paid per
        currency, no sats balance moves, no conversion or
        price is invented, and a zero side credits and
        journals nothing. The caller receives nothing --
        the payout is to the insurance fund, so no caller
        authorization is invented or needed. Returns the
        bound layer's ClaimInsuranceFeesResult. Zero
        outstanding, a second claim after payout, or an
        unopened/absent pool raises ComposedError and
        mutates and records nothing (the pool currencies
        are validated against the fund before claiming, so
        a credit cannot fail after the payout); no round
        is presented, so nothing books. Claims never pause
        during a breaker (header)."""
        bound = self._require_router(
            "claiming pool insurance fees").bound_amm
        # Pre-validate both pool currencies against the
        # fund so the credit leg cannot fail after the
        # payout leg has mutated the pool.
        for currency in (bound.base_currency,
                         bound.quote_currency):
            self._report(self._insurance.balances, currency)
        before = self._lens()
        try:
            result = bound.claim_insurance_fees()
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc
        for currency, payout in (
                (bound.base_currency, result.base_payout_cents),
                (bound.quote_currency,
                 result.quote_payout_cents)):
            if payout > 0:
                self._insurance.credit_in_kind(currency, payout)
        self._append(before, {
            "kind": "pool_claim_insurance_fees",
            "base_payout_cents": result.base_payout_cents,
            "quote_payout_cents": result.quote_payout_cents,
            "base_insurance_allocation_cents":
                result.base_insurance_allocation_cents,
            "quote_insurance_allocation_cents":
                result.quote_insurance_allocation_cents,
            "base_in_kind_credited_cents":
                result.base_payout_cents,
            "quote_in_kind_credited_cents":
                result.quote_payout_cents,
            "bound_journal_seq": result.journal_seq})
        return result

    def claim_pool_recentre_keeper_fees(self, keeper_id):
        """Pay the named keeper's whole claimable
        re-centring bounty bucket in kind per currency
        (bound_amm.py, delegated unchanged; section 14).
        Returns the bound layer's
        ClaimRecentreKeeperFeesResult, journaled here by
        slice. A malformed keeper_id, an unknown keeper,
        zero total claimable, a second claim after
        payout, or an unopened/absent pool raises
        ComposedError and mutates and records nothing;
        no round is presented, so nothing books. The
        caller receives nothing beyond the named bucket;
        identity is a caller assertion here (section 17:
        permissionless unpaid trigger, authentication
        binding identity to payout destination on the
        rollup, advisory cadence judged by
        pool_recentre_keeper_claim_due, gating nothing).
        Claims never pause during a breaker (header); the
        router deliberately does not expose the claim."""
        bound = self._require_router(
            "claiming pool re-centring keeper fees").bound_amm
        if not isinstance(keeper_id, str) \
                or not keeper_id.strip():
            raise ComposedError(
                f"keeper_id {keeper_id!r} is not a "
                "non-empty string; refusing before "
                "journaling anything")
        before = self._lens()
        try:
            result = bound.claim_recentre_keeper_fees(
                keeper_id)
        except bound_amm.BoundAmmError as exc:
            raise ComposedError(str(exc)) from exc
        self._append(before, {
            "kind": "pool_claim_recentre_keeper_fees",
            "keeper_id": keeper_id,
            "base_payout_cents": result.base_payout_cents,
            "quote_payout_cents": result.quote_payout_cents,
            "bound_journal_seq": result.journal_seq})
        return result

    def open_forward(self, forward_id, *, hedger_id, hp_id,
                     eur_notional_cents, strike_micro,
                     inception_btc_usd_cents, premium_sats,
                     tenor_days, inception_at, oracle_set_id,
                     tier_pubkeys,
                     hedger_collateral_sats=None,
                     hp_collateral_sats=None):
        """Open a forward through the composed book with
        explicit terms (forwards.py): strike and premium
        are required agreed inputs with no default, no
        premium/forward-points model is invented, and
        collateral is derived there (explicit excess
        validated). Caller errors raise journaling nothing
        anywhere; returns the forwards journal entry."""
        book = self._require_forwards("opening a forward")
        before = self._lens()
        try:
            entry = book.open_forward(
                forward_id, hedger_id=hedger_id, hp_id=hp_id,
                eur_notional_cents=eur_notional_cents,
                strike_micro=strike_micro,
                inception_btc_usd_cents=inception_btc_usd_cents,
                premium_sats=premium_sats,
                tenor_days=tenor_days,
                inception_at=inception_at,
                oracle_set_id=oracle_set_id,
                tier_pubkeys=tier_pubkeys,
                hedger_collateral_sats=hedger_collateral_sats,
                hp_collateral_sats=hp_collateral_sats)
        except forwards.ForwardError as exc:
            raise ComposedError(str(exc)) from exc
        self._append(before, {
            "kind": "forward_open",
            "forward_id": entry["forward_id"],
            "hedger_id": entry["hedger_id"],
            "hp_id": entry["hp_id"],
            "eur_notional_cents": entry["eur_notional_cents"],
            "strike_micro": entry["strike_micro"],
            "inception_btc_usd_cents":
                entry["inception_btc_usd_cents"],
            "premium_sats": entry["premium_sats"],
            "tenor_days": entry["tenor_days"],
            "inception_at": entry["inception_at"],
            "maturity": entry["maturity"],
            "hedger_required_sats":
                entry["hedger_required_sats"],
            "hp_required_sats": entry["hp_required_sats"],
            "hedger_collateral_sats":
                entry["hedger_collateral_sats"],
            "hp_collateral_sats":
                entry["hp_collateral_sats"],
            "oracle_set_id": entry["oracle_set_id"],
            "tier_pubkeys": copy.deepcopy(
                entry["tier_pubkeys"]),
            "booking_pin_seq": entry["booking_pin_seq"],
            "forwards_journal_seq": entry["seq"]})
        return entry

    def _forward_attempt(self, kind, forward_id, rnd, call,
                         extra):
        """Shared check/settle/roll delegation: caller
        errors and pre-check refusals raise before anything
        is journaled here; a booking rejection is journaled
        by the book and recorded here faithfully, retryable
        (header)."""
        book = self._require_forwards(
            f"a forward {kind}")
        round_hash = self._round_hash(rnd)
        before = self._lens()
        try:
            result = call(book)
        except forwards.ForwardError as exc:
            raise ComposedError(str(exc)) from exc
        entry = result.entry
        self._append(before, {
            "kind": f"forward_{kind}",
            "forward_id": forward_id,
            "round_hash": round_hash,
            "booking_seq": result.booking_seq,
            "applied": result.applied,
            "failures": list(result.failures),
            "action": result.action,
            "forwards_journal_seq": result.journal_seq,
            **extra(result, entry)})
        return result

    def check_forward(self, forward_id, rnd, *, stress_fired,
                      breaker_active, now):
        """Book a roll_check round through the composed
        book and record the due flag/evidence (forwards.py)."""
        return self._forward_attempt(
            "check", forward_id, rnd,
            lambda book: book.check(
                forward_id, rnd, stress_fired=stress_fired,
                breaker_active=breaker_active, now=now),
            lambda result, entry: {
                "stress_fired": stress_fired,
                "breaker_active": breaker_active, "now": now,
                "due_after": entry["due_after"],
                "due_reason": entry["due_reason"]})

    def settle_forward(self, forward_id, rnd, *, stress_fired,
                       breaker_active, now):
        """Settle a forward at/after maturity through the
        composed book (forwards.py)."""
        return self._forward_attempt(
            "settle", forward_id, rnd,
            lambda book: book.settle(
                forward_id, rnd, stress_fired=stress_fired,
                breaker_active=breaker_active, now=now),
            lambda result, entry: {
                "stress_fired": stress_fired,
                "breaker_active": breaker_active, "now": now,
                "pnl_sats": entry["pnl_sats"],
                "hedger_payout_sats":
                    entry["hedger_payout_sats"],
                "hp_payout_sats": entry["hp_payout_sats"],
                "premium_sats": entry["premium_sats"],
                "spot_capped": entry["spot_capped"],
                "btc_capped": entry["btc_capped"]})

    def roll_forward(self, forward_id, rnd, *, premium_sats,
                     stress_fired, breaker_active, now):
        """Re-anchoring +-30% roll through the composed
        book (forwards.py). The successor premium is a
        required explicit input; no roll fee is invented."""
        return self._forward_attempt(
            "roll", forward_id, rnd,
            lambda book: book.roll(
                forward_id, rnd, premium_sats=premium_sats,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now),
            lambda result, entry: {
                "successor_forward_id":
                    entry["successor_forward_id"],
                "premium_sats": premium_sats,
                "stress_fired": stress_fired,
                "breaker_active": breaker_active, "now": now,
                "successor_pin_seq":
                    entry["successor_pin_seq"],
                "pnl_sats": entry["pnl_sats"],
                "hedger_payout_sats":
                    entry["hedger_payout_sats"],
                "hp_payout_sats": entry["hp_payout_sats"],
                "successor_strike_micro":
                    entry["successor_strike_micro"],
                "successor_hedger_required_sats":
                    entry["successor_hedger_required_sats"],
                "successor_hp_required_sats":
                    entry["successor_hp_required_sats"],
                "hedger_top_up_sats":
                    entry["hedger_top_up_sats"],
                "hedger_excess_sats":
                    entry["hedger_excess_sats"],
                "hp_top_up_sats": entry["hp_top_up_sats"],
                "hp_excess_sats": entry["hp_excess_sats"]})

    def _swap_output_currency(self, direction):
        bound = self._router.bound_amm
        if direction == amm.BASE_TO_QUOTE:
            return bound.quote_currency
        if direction == amm.QUOTE_TO_BASE:
            return bound.base_currency
        raise ComposedError(
            f"direction {direction!r} is not one of "
            f"{(amm.BASE_TO_QUOTE, amm.QUOTE_TO_BASE)}, so "
            "the backstop output currency's supply cap "
            "cannot judge this swap; refusing before "
            "quoting, booking or journaling anything")

    def _precheck_swap(self, input_vault_id, redeem_round,
                       mint_round, now, rate_bps,
                       direction=None,
                       current_supply_usd_cents=None,
                       mint_usd_cents=None,
                       output_vault_id=None):
        """Caller errors raise before quoting, booking,
        accruing or journaling anything (header): composed
        pool present, rate in band, now valid and not before
        the input vault's accrual checkpoint, input vault
        tracked open, rounds strict JSON, and -- under a
        composed cap ladder -- the potential backstop
        output mint inside its currency's current tier
        cap. Returns the cap facts to journal (None
        without a ladder)."""
        self._require_router("swapping")
        if self._cap_ladder is not None:
            out = self.engine.vault(output_vault_id) \
                if isinstance(output_vault_id, str) else None
            cap_facts = self._cap_check(
                self._swap_output_currency(direction),
                current_supply_usd_cents, mint_usd_cents,
                "swapping", rnd=mint_round,
                mint_cents=out["mint_cents"] if out else None)
        else:
            cap_facts = self._cap_check(
                None, current_supply_usd_cents,
                mint_usd_cents, "swapping")
        self._require_rate(rate_bps)
        if not _is_int(now) or now < 0:
            raise ComposedError(
                "now is not a non-negative integer; refusing "
                "before booking or journaling anything")
        state = self._insurance.stability(input_vault_id)
        if state is None or state["status"] != "open":
            raise ComposedError(
                f"input vault {input_vault_id!r} is not "
                "tracked open by the insurance keeper; mint "
                "it through here before swapping, so the "
                "backstop quote can price its stability "
                "payable and its legs cannot bypass insurance "
                "-- nothing accrued, booked or journaled")
        if now < state["checkpoint"]:
            raise ComposedError(
                f"now {now} is before the accrual checkpoint "
                f"{state['checkpoint']} for input vault "
                f"{input_vault_id!r}; refusing before "
                "accruing, booking or journaling anything")
        self._round_hash(redeem_round)
        self._round_hash(mint_round)
        return cap_facts

    def quote_swap(self, direction, amount_in_cents, *,
                   input_vault_id, output_vault_id,
                   redeem_round, mint_round, now,
                   rate_bps=insurance.STABILITY_DEFAULT_BPS,
                   min_amount_out_cents=0, breaker_active=False,
                   stress_fired=False,
                   current_supply_usd_cents=None,
                   mint_usd_cents=None):
        """Price both swap routes through the router, with
        the backstop fundability and leftover net of the
        stability settlement at now/rate_bps (header).
        Under a composed cap ladder the potential backstop
        output mint's USD-equivalent figures are required
        and judged before quoting, exactly as execution
        judges them, so a quote never prices a backstop
        mint the cap would refuse. A quote accrues, books
        and journals nothing; caller errors raise."""
        self._precheck_swap(
            input_vault_id, redeem_round, mint_round, now,
            rate_bps, direction=direction,
            current_supply_usd_cents=current_supply_usd_cents,
            mint_usd_cents=mint_usd_cents,
            output_vault_id=output_vault_id)
        try:
            return self._router.quote(
                direction, amount_in_cents,
                input_vault_id=input_vault_id,
                output_vault_id=output_vault_id,
                redeem_round=redeem_round,
                mint_round=mint_round,
                min_amount_out_cents=min_amount_out_cents,
                now=now, rate_bps=rate_bps,
                breaker_active=breaker_active,
                stress_fired=stress_fired)
        except router.RouterError as exc:
            raise ComposedError(str(exc)) from exc

    def swap(self, direction, amount_in_cents, *,
             input_vault_id, output_vault_id, redeem_round,
             mint_round, stress_fired, breaker_active, now,
             rate_bps=insurance.STABILITY_DEFAULT_BPS,
             min_amount_out_cents=0, hp_id=None,
             current_supply_usd_cents=None,
             mint_usd_cents=None):
        """Execute the better swap route through the router
        (header). The AMM route is unchanged, its fee stays
        in the pool and nothing routes to insurance. The
        backstop legs run through the insurance keeper:
        stability accrues to now at rate_bps and settles
        from the redeem proceeds into hp_id's bucket
        (None unattributed; recorded and unused when no
        backstop settlement applies, like the rate; a
        malformed hp_id refuses before anything books or
        journals), both fees route, and the output vault
        is tracked open. A watched input vault
        may exit through the backstop, stranding its watch.
        Raises ComposedError, changing and journaling
        nothing, on caller errors and when no route can
        execute; a backstop booking refusal is returned as
        the router's rejected result and recorded here, with
        no silent fallback to the AMM. Under a composed cap
        ladder the potential backstop output mint's
        USD-equivalent figures are required and judged
        before route choice (header): an over-cap mint
        refuses the whole swap, journaling nothing, even
        if the AMM leg could have filled, and the cap
        facts are journaled on the swap entry either
        route."""
        self._require_hp_id(hp_id)
        cap_facts = self._precheck_swap(
            input_vault_id, redeem_round, mint_round, now,
            rate_bps, direction=direction,
            current_supply_usd_cents=current_supply_usd_cents,
            mint_usd_cents=mint_usd_cents,
            output_vault_id=output_vault_id)
        if not isinstance(stress_fired, bool) \
                or not isinstance(breaker_active, bool):
            raise ComposedError(
                "stress_fired/breaker_active must be "
                "booleans; refusing before booking or "
                "journaling anything")
        before = self._lens()
        engine_len = len(self.engine.journal)
        self._pending_hp_id = hp_id
        self._pending_cap_facts = cap_facts
        try:
            result = self._router.swap(
                direction, amount_in_cents,
                input_vault_id=input_vault_id,
                output_vault_id=output_vault_id,
                redeem_round=redeem_round,
                mint_round=mint_round,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                min_amount_out_cents=min_amount_out_cents,
                rate_bps=rate_bps)
        except router.RouterError as exc:
            raise ComposedError(str(exc)) from exc
        finally:
            self._pending_hp_id = None
            self._pending_cap_facts = None
        # Attribute an applied backstop's redeem and mint
        # LP-slice increments in journal order (section
        # 13). The trial legs ran on a trial keeper, an
        # AMM swap routes nothing to insurance, and a
        # refused leg journals at most its accrual, so
        # only applied backstop legs attribute here.
        self._unallocated_lp.apply_insurance_slice(
            self._insurance.journal[before[0]:])
        quoted = result.quote
        stability = quoted.backstop_stability
        router_entry = result.entry
        body = {
            "kind": "swap", "direction": direction,
            "amount_in_cents": amount_in_cents,
            "min_amount_out_cents": min_amount_out_cents,
            "input_vault_id": input_vault_id,
            "output_vault_id": output_vault_id,
            "redeem_round": json.loads(_canonical(redeem_round)),
            "mint_round": json.loads(_canonical(mint_round)),
            "stress_fired": stress_fired,
            "breaker_active": breaker_active, "now": now,
            "rate_bps": rate_bps, "hp_id": hp_id,
            "route": result.route,
            "applied": result.applied,
            "failures": list(result.failures),
            "rejected_leg": result.rejected_leg,
            "booking_seq": result.booking_seq,
            "redeem_booking_seq":
                router_entry["redeem_booking_seq"]
                if router_entry and result.route
                == router.ROUTE_BACKSTOP else None,
            "mint_booking_seq":
                router_entry["mint_booking_seq"]
                if router_entry and result.route
                == router.ROUTE_BACKSTOP else None,
            "router_journal_seq": result.journal_seq,
            "bound_journal_seq":
                router_entry["bound_journal_seq"]
                if router_entry and result.route
                == router.ROUTE_AMM else None,
            "engine_journal_len": engine_len,
            "amm_net_out_cents": quoted.amm.net_out_cents
            if quoted.amm else None,
            "amm_refusal": quoted.amm_refusal,
            "backstop_net_out_cents":
                quoted.backstop.net_out_cents
                if quoted.backstop else None,
            "backstop_refusal": quoted.backstop_refusal,
            "net_out_cents": quoted.net_out_cents,
            "stability_payable_sats":
                stability.payable_sats if stability else None,
            "stability_paid_sats":
                stability.paid_sats if stability else None,
            "user_net_after_stability_sats":
                stability.user_net_after_stability_sats
                if stability else None,
            "leftover_sats": quoted.backstop.leftover_sats
            if quoted.backstop else None}
        if cap_facts is not None:
            body.update(cap_facts)
        self._append(before, body)
        return result

    # -- wiring --------------------------------------------------------

    def _roll_via_insurance(self, vault_id, successor_vault_id,
                            rnd, *, stress_fired, breaker_active,
                            now):
        """autoroll roll_fn: roll through the insurance keeper
        at the step's explicit rate, so stability accrues to
        now and the payable carries to the successor. Caller
        errors become AutoRollError before anything is booked
        or journaled by the auto-roll keeper."""
        if self._pending_rate_bps is None:
            raise autoroll.AutoRollError(
                "composed roll reached outside step(); the "
                "stability rate is an explicit step input")
        try:
            result = self._insurance.roll(
                vault_id, successor_vault_id, rnd,
                stress_fired=stress_fired,
                breaker_active=breaker_active, now=now,
                rate_bps=self._pending_rate_bps,
                keeper_id=self._pending_keeper_id)
        except (insurance.InsuranceError,
                engine.EngineError) as exc:
            raise autoroll.AutoRollError(str(exc)) from exc
        return autoroll.RollOutcome(
            result.applied, result.failures, result.booking_seq,
            result.engine_journal_seq, result.engine_entry)

    def _stability_payable(self, vault_id, now, rate_bps):
        """router stability_payable_fn: the input vault's
        payable after accruing to now at rate_bps, computed
        without accruing anything (a quote books, accrues
        and journals nothing). Caller errors raise
        RouterError before anything is booked."""
        try:
            self._require_rate(rate_bps)
        except ComposedError as exc:
            raise router.RouterError(str(exc)) from exc
        state = self._insurance.stability(vault_id)
        if state is None or state["status"] != "open":
            raise router.RouterError(
                f"input vault {vault_id!r} is not tracked "
                "open by the insurance keeper; mint it "
                "through the composed keeper before swapping")
        if not _is_int(now) or now < state["checkpoint"]:
            raise router.RouterError(
                f"now {now!r} is before the accrual "
                f"checkpoint {state['checkpoint']} for input "
                f"vault {vault_id!r}")
        return state["payable_sats"] + \
            insurance.stability_accrual(
                state["collateral_sats_per_side"], rate_bps,
                now - state["checkpoint"],
                state.get("payable_remainder_num", 0))[0]

    def _backstop_leg(self, kind, vault_id, rnd, *,
                      stress_fired, breaker_active, now,
                      rate_bps, trial_engine):
        """router leg_fn: present one backstop leg through
        the insurance keeper, so the redeem accrues to now
        at rate_bps, routes its fee and settles the payable,
        and the mint routes its fee and tracks the output
        vault open. A trial leg runs on a trial insurance
        keeper rebuilt over the router's cloned engine (the
        redeem trial builds it, the mint trial reuses it, so
        the trial accrual and settlement are the real ones
        in miniature); the real presentation of a refused
        leg is the only real touch, exactly as router.py
        defines. Caller errors raise RouterError before
        anything is booked or journaled by the router."""
        if trial_engine is None:
            keeper = self._insurance
        elif kind == "redeem":
            state = self._insurance.to_dict()
            state["engine"] = trial_engine.to_dict()
            try:
                keeper = insurance.InsuranceKeeper.from_dict(
                    state)
            except insurance.InsuranceError as exc:
                raise router.RouterError(
                    f"trial insurance keeper does not load "
                    f"over the cloned engine: {exc}") from exc
            # The loader built its own copy of the identical
            # cloned engine state; trial on the router's
            # clone object itself.
            keeper._engine = trial_engine
            self._trial_keeper = keeper
        else:
            keeper = self._trial_keeper
            if keeper is None or keeper.engine is not trial_engine:
                raise router.RouterError(
                    "trial mint leg reached without its trial "
                    "redeem leg; the legs trial in order on "
                    "one cloned engine")
        if kind == "mint" and self._cap_ladder is not None:
            # Defense in depth (header): swap() judged the
            # cap before route choice and left the facts
            # pending; the mint leg itself refuses if they
            # are absent or judge another currency, so no
            # internal path mints past the gate.
            facts = self._pending_cap_facts
            state = keeper.engine.vault(vault_id)
            if facts is None or state is None \
                    or facts["cap_currency"] \
                    != state["currency"] \
                    or facts["cap_supply_usd_cents"] \
                    + facts["cap_mint_usd_cents"] \
                    > facts["cap_effective_usd_cents"]:
                raise router.RouterError(
                    "backstop mint leg reached without cap "
                    "facts judging its currency inside its "
                    "supply cap; refusing before booking or "
                    "journaling anything")
        try:
            if kind == "redeem":
                result = keeper.redeem(
                    vault_id, rnd, stress_fired=stress_fired,
                    breaker_active=breaker_active, now=now,
                    rate_bps=rate_bps,
                    hp_id=self._pending_hp_id)
            else:
                result = keeper.mint(
                    vault_id, rnd, stress_fired=stress_fired,
                    breaker_active=breaker_active, now=now)
        except (insurance.InsuranceError,
                engine.EngineError) as exc:
            raise router.RouterError(str(exc)) from exc
        return router.LegOutcome(
            result.applied, result.failures, result.booking_seq,
            result.engine_journal_seq, result.engine_entry)

    @staticmethod
    def _require_rate(rate_bps):
        if not _is_int(rate_bps) \
                or not insurance.STABILITY_MIN_BPS <= rate_bps \
                <= insurance.STABILITY_MAX_BPS:
            raise ComposedError(
                f"rate_bps {rate_bps!r} is outside the section "
                f"7/8 range [{insurance.STABILITY_MIN_BPS}, "
                f"{insurance.STABILITY_MAX_BPS}]; refusing "
                "before booking or journaling anything")

    @staticmethod
    def _require_keeper_id(keeper_id):
        if keeper_id is not None and (
                not isinstance(keeper_id, str)
                or not keeper_id.strip()):
            raise ComposedError(
                f"keeper_id {keeper_id!r} is not None "
                "(unattributed) or a non-empty string; "
                "refusing before booking or journaling "
                "anything")

    @staticmethod
    def _require_hp_id(hp_id):
        if hp_id is not None and (
                not isinstance(hp_id, str)
                or not hp_id.strip()):
            raise ComposedError(
                f"hp_id {hp_id!r} is not None "
                "(unattributed) or a non-empty string; "
                "refusing before booking or journaling "
                "anything")

    @staticmethod
    def _round_hash(rnd):
        if not isinstance(rnd, dict):
            raise ComposedError(
                f"round is not an object ({type(rnd).__name__}); "
                "refusing before booking or journaling anything")
        try:
            return booking.round_hash(rnd)
        except (booking.BookingError, TypeError, ValueError) \
                as exc:
            raise ComposedError(
                f"round does not canonicalize as strict JSON: "
                f"{exc}") from exc

    @staticmethod
    def _call(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (insurance.InsuranceError, autoroll.AutoRollError,
                engine.EngineError) as exc:
            raise ComposedError(str(exc)) from exc

    def _lens(self):
        return (len(self._insurance.journal),
                len(self._autoroll.journal),
                len(self._router.journal)
                if self._router is not None else 0,
                len(self._router.bound_amm.journal)
                if self._router is not None else 0,
                len(self._forwards.journal)
                if self._forwards is not None else 0,
                len(self._cap_ladder.journal)
                if self._cap_ladder is not None else 0)

    def _append(self, before, body):
        after = self._lens()
        entry = {"seq": len(self._journal),
                 "prev_hash": self._journal[-1]["entry_hash"]
                 if self._journal else GENESIS_PREV_HASH,
                 **body,
                 "insurance_len_before": before[0],
                 "insurance_len_after": after[0],
                 "autoroll_len_before": before[1],
                 "autoroll_len_after": after[1]}
        if self._router is not None:
            entry.update({
                "router_len_before": before[2],
                "router_len_after": after[2],
                "bound_len_before": before[3],
                "bound_len_after": after[3]})
        if self._forwards is not None:
            entry.update({
                "forwards_len_before": before[4],
                "forwards_len_after": after[4]})
        if self._cap_ladder is not None:
            entry.update({
                "cap_ladder_len_before": before[5],
                "cap_ladder_len_after": after[5]})
        entry["entry_hash"] = _entry_hash(entry)
        self._journal.append(entry)
        return entry

    # -- serialization -------------------------------------------------

    def to_dict(self):
        state = {"version": COMPOSED_VERSION,
                 "kind": COMPOSED_KIND,
                 "insurance": self._insurance.to_dict(),
                 "autoroll": self._autoroll.to_dict(),
                 "journal": copy.deepcopy(self._journal)}
        if self._router is not None:
            state["router"] = self._router.to_dict()
        if self._forwards is not None:
            state["forwards"] = self._forwards.to_dict()
        if self._cap_ladder is not None:
            state["cap_ladder"] = self._cap_ladder.to_dict()
        return state

    @classmethod
    def from_dict(cls, data):
        """Strict load (header): identical embedded engines,
        every sub-keeper re-judged by its own loader and
        rebound to the one engine, composed journal replayed
        with tiling, booking coverage and every linkage
        recomputed. Anything a live composed keeper could not
        have produced raises ComposedError."""
        shapes = [{"version", "kind", "insurance", "autoroll",
                   "journal"} | extra
                  for extra in (set(), {"router"},
                                {"forwards"}, {"cap_ladder"},
                                {"router", "forwards"},
                                {"router", "cap_ladder"},
                                {"forwards", "cap_ladder"},
                                {"router", "forwards",
                                 "cap_ladder"})]
        if not isinstance(data, dict) or set(data) not in shapes:
            raise ComposedError(
                "composed state is not the exact writer shape")
        if data["version"] != COMPOSED_VERSION \
                or isinstance(data["version"], bool) \
                or data["kind"] != COMPOSED_KIND:
            raise ComposedError("composed version/kind mismatch")
        if not isinstance(data["journal"], list) \
                or not isinstance(data["insurance"], dict) \
                or not isinstance(data["autoroll"], dict) \
                or ("router" in data
                    and not isinstance(data["router"], dict)) \
                or ("forwards" in data
                    and not isinstance(data["forwards"], dict)) \
                or ("cap_ladder" in data
                    and not isinstance(data["cap_ladder"],
                                       dict)):
            raise ComposedError(
                "composed journal/sub-keeper state is malformed")
        embedded = [data["insurance"].get("engine"),
                    data["autoroll"].get("engine")]
        if "router" in data:
            embedded.append(data["router"].get("engine"))
        try:
            same_engine = len({_canonical(e) for e in embedded}) == 1
        except (TypeError, ValueError):
            same_engine = False
        if not same_engine:
            raise ComposedError(
                "sub-keeper states embed different engines; "
                "composed keepers share one engine")
        try:
            insurance_keeper = insurance.InsuranceKeeper.from_dict(
                copy.deepcopy(data["insurance"]))
        except insurance.InsuranceError as exc:
            raise ComposedError(
                f"insurance state does not load: {exc}") from exc
        keeper = cls.__new__(cls)
        keeper._insurance = insurance_keeper
        keeper._pending_rate_bps = None
        keeper._pending_keeper_id = None
        keeper._pending_hp_id = None
        keeper._pending_cap_facts = None
        keeper._trial_keeper = None
        keeper._unallocated_lp = \
            _UnallocatedLpAttribution()
        keeper._router = None
        keeper._forwards = None
        keeper._cap_ladder = None
        keeper._journal = []
        try:
            autoroll_keeper = autoroll.AutoRollKeeper.from_dict(
                copy.deepcopy(data["autoroll"]),
                roll_fn=keeper._roll_via_insurance)
        except autoroll.AutoRollError as exc:
            raise ComposedError(
                f"auto-roll state does not load: {exc}") from exc
        # One engine object from here on: the sub-keepers
        # loaded their own copies of the identical state.
        autoroll_keeper._engine = insurance_keeper.engine
        keeper._autoroll = autoroll_keeper
        if "router" in data:
            try:
                router_keeper = router.Router.from_dict(
                    copy.deepcopy(data["router"]),
                    stability_payable_fn=
                    keeper._stability_payable,
                    leg_fn=keeper._backstop_leg)
            except router.RouterError as exc:
                raise ComposedError(
                    f"router state does not load: {exc}") from exc
            router_keeper._engine = insurance_keeper.engine
            keeper._router = router_keeper
        if "forwards" in data:
            try:
                keeper._forwards = \
                    forwards.ForwardBook.from_dict(
                        copy.deepcopy(data["forwards"]))
            except forwards.ForwardError as exc:
                raise ComposedError(
                    f"forwards state does not load: {exc}") \
                    from exc
        if "cap_ladder" in data:
            try:
                keeper._cap_ladder = \
                    cap_ladder_module.CapLadder.from_dict(
                        copy.deepcopy(data["cap_ladder"]))
            except cap_ladder_module.CapLadderError as exc:
                raise ComposedError(
                    f"cap ladder state does not load: {exc}") \
                    from exc
        keeper._replay(data["journal"])
        return keeper

    def _replay(self, journal):
        journals = {"insurance": self._insurance.journal,
                    "autoroll": self._autoroll.journal}
        bound_bookings = {}
        if self._router is not None:
            journals["router"] = self._router.journal
            journals["bound"] = \
                self._router.bound_amm.journal
            bound_bookings = {
                e["seq"]: e for e in
                self._router.bound_amm.booking_ledger.entries
                if e["kind"] == "booking"}
        forward_ledger = {}
        if self._forwards is not None:
            journals["forwards"] = self._forwards.journal
            forward_ledger = {
                e["seq"]: e for e in
                self._forwards.booking_ledger.entries}
        if self._cap_ladder is not None:
            journals["cap_ladder"] = self._cap_ladder.journal
        bookings = {e["seq"]: e for e in
                    self.engine.booking_ledger.entries
                    if e["kind"] == "booking"}
        referenced_bookings = []
        referenced_bound = []
        referenced_forwards = []
        # vault_id -> tracked stability state, as replayed
        tracked = {}
        watched = set()
        # Vault currencies from the engine journal (a roll
        # successor inherits its predecessor's), so a mint
        # entry's cap currency binds to the vault it
        # minted even when the booking was refused.
        vault_currencies = {}
        for sub in self.engine.journal:
            if sub["kind"] == "open":
                vault_currencies[sub["vault_id"]] = \
                    sub["currency"]
            elif sub["kind"] == "roll" \
                    and sub["vault_id"] in vault_currencies:
                vault_currencies[sub["successor_vault_id"]] = \
                    vault_currencies[sub["vault_id"]]
        pool = {"opened": False,
                "vault_currencies": vault_currencies,
                "cap_tiers": {
                    currency: 0 for currency in
                    journals["cap_ladder"][0]["currencies"]}
                if self._cap_ladder is not None else {}}
        cursors = {name: 0 for name in journals}
        if self._cap_ladder is not None:
            # The ladder genesis entry is composition
            # start, like an engine vault open: tiling
            # covers every evidence entry after it.
            cursors["cap_ladder"] = 1
        for raw in journal:
            entry = self._load_entry_shape(raw)
            slices = self._tile(entry, journals, cursors)
            self._check_entry(entry, slices, bookings,
                              bound_bookings, forward_ledger,
                              tracked, watched, pool)
            if entry["kind"] in ("pool_open", "pool_recentre"):
                referenced_bound.append(entry["booking_seq"])
            elif entry["kind"] == "swap":
                referenced_bookings += [
                    entry[field] for field in
                    ("booking_seq", "redeem_booking_seq",
                     "mint_booking_seq")
                    if entry[field] is not None]
            elif entry["kind"] == "forward_open":
                referenced_forwards.append(
                    entry["booking_pin_seq"])
            elif entry["kind"] in _FORWARD_KINDS:
                referenced_forwards.append(entry["booking_seq"])
                if entry.get("successor_pin_seq") is not None:
                    referenced_forwards.append(
                        entry["successor_pin_seq"])
            elif entry.get("booking_seq") is not None:
                referenced_bookings.append(entry["booking_seq"])
            self._advance_state(entry, slices, tracked,
                                watched, pool)
            self._journal.append(entry)
        if cursors != {name: len(j)
                       for name, j in journals.items()}:
            raise ComposedError(
                "composed journal does not tile every "
                "sub-journal exactly; a sub-keeper transition "
                "was made by bypassing the composition")
        if sorted(referenced_bookings) != sorted(bookings) \
                or sorted(referenced_bound) \
                != sorted(bound_bookings) \
                or sorted(referenced_forwards) \
                != sorted(forward_ledger):
            raise ComposedError(
                "booking-ledger entries are not referenced "
                "exactly once by the composed journal; a "
                "booking or pin was made by bypassing the "
                "composition")
        check_seqs = {e["engine_journal_seq"]
                      for e in journals["autoroll"]
                      if e["kind"] == "step"
                      and e["action"] in (
                          autoroll.ACTION_CHECKED_NOT_DUE,
                          autoroll.ACTION_DUE_FLAGGED)}
        roll_check_seqs = {e["seq"] for e in self.engine.journal
                           if e["kind"] == "roll_check"}
        if check_seqs != roll_check_seqs:
            raise ComposedError(
                "engine roll_check entries are not consumed "
                "exactly by auto-roll check steps; a check was "
                "made by bypassing the composition")

    def _load_entry_shape(self, raw):
        if not isinstance(raw, dict):
            raise ComposedError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind"))
        if fields is None or set(raw) not in fields \
                or (self._router is None) != (
                    "router_len_before" not in raw) \
                or (self._forwards is None) != (
                    "forwards_len_before" not in raw) \
                or (self._cap_ladder is None) != (
                    "cap_ladder_len_before" not in raw):
            raise ComposedError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise ComposedError(
                f"journal entry does not canonicalize: {exc}") \
                from exc
        if entry["seq"] != len(self._journal) \
                or isinstance(entry["seq"], bool):
            raise ComposedError(
                "journal seq breaks the chain order")
        expected_prev = self._journal[-1]["entry_hash"] \
            if self._journal else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise ComposedError(
                "journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise ComposedError(
                "journal entry_hash does not recompute")
        return entry

    @staticmethod
    def _tile(entry, journals, cursors):
        slices = {}
        for name, journal in journals.items():
            before = entry[f"{name}_len_before"]
            after = entry[f"{name}_len_after"]
            if not _is_int(before) or not _is_int(after) \
                    or before != cursors[name] \
                    or not before <= after <= len(journal):
                raise ComposedError(
                    "journal length ranges do not tile the "
                    "sub-journals in order")
            slices[name] = journal[before:after]
            cursors[name] = after
        return slices

    def _advance_state(self, entry, slices, tracked,
                       watched, pool):
        # Derived unallocated-LP attribution (section 13):
        # the same slice transitions the live path fed,
        # in journal order -- bound genesis/deposit/
        # withdraw, insurance mint_fee/redeem credits,
        # then a claim entry's own holder/collective
        # transition (already validated by its checker
        # against the derived state before this entry).
        # No entry both changes shares and credits
        # mint/redeem flow, so slice order within an
        # entry cannot misattribute.
        self._unallocated_lp.apply_bound_slice(
            slices.get("bound", []))
        self._unallocated_lp.apply_insurance_slice(
            slices["insurance"])
        if entry["kind"] == "claim_unallocated_lp_for":
            self._unallocated_lp.apply_claim_for(
                entry["holder"], entry["currency"],
                entry["amount_sats"])
        elif entry["kind"] == "claim_unallocated_lp":
            self._unallocated_lp.apply_collective(
                entry["currency"], entry["amount_sats"])
        for sub in slices["insurance"]:
            if sub["kind"] == "mint_fee":
                tracked[sub["vault_id"]] = {
                    "status": "open",
                    "collateral_sats_per_side":
                        sub["collateral_sats_per_side"],
                    "checkpoint": sub["created_at"],
                    "payable_sats": 0,
                    "payable_remainder_num": 0}
            elif sub["kind"] == "accrual":
                state = tracked[sub["vault_id"]]
                state["checkpoint"] = sub["checkpoint_after"]
                state["payable_sats"] = \
                    sub["payable_after_sats"]
                state["payable_remainder_num"] = sub.get(
                    "payable_remainder_after_num", 0)
            elif sub["kind"] == "redeem":
                tracked[sub["vault_id"]]["status"] = "settled"
                tracked[sub["vault_id"]]["payable_sats"] = 0
            elif sub["kind"] == "gap_settlement":
                tracked[sub["vault_id"]]["status"] = \
                    "gap_settled"
                tracked[sub["vault_id"]]["payable_sats"] = 0
            elif sub["kind"] == "roll_carry":
                tracked[sub["vault_id"]]["status"] = "rolled"
                tracked[sub["vault_id"]]["payable_sats"] = 0
                tracked[sub["successor_vault_id"]] = {
                    "status": "open",
                    "collateral_sats_per_side":
                        sub["new_collateral_sats_per_side"],
                    "checkpoint": sub["checkpoint_after"],
                    "payable_sats": sub["payable_carried_sats"],
                    "payable_remainder_num": sub.get(
                        "payable_remainder_carried_num", 0)}
        for sub in slices["autoroll"]:
            if sub["kind"] == "watch":
                watched.add(sub["vault_id"])
            elif sub["kind"] == "unwatch":
                watched.discard(sub["vault_id"])
            elif sub["kind"] == "step":
                watched.discard(sub["vault_id"])
                watched.add(sub["watched_vault_id_after"])
        for sub in slices.get("cap_ladder", []):
            # The ladder's own loader recomputed tier_after
            # from its evidence; tiling binds it here, so a
            # later mint's recorded tier must match it.
            pool["cap_tiers"][sub["currency"]] = \
                sub["tier_after"]

    def _check_entry(self, entry, slices, bookings,
                     bound_bookings, forward_ledger, tracked,
                     watched, pool):
        kind = entry["kind"]
        if "now" in entry and entry["now"] is not None and (
                not _is_int(entry["now"]) or entry["now"] < 0):
            raise ComposedError("stored now is not valid")
        if entry.get("now") is None and "now" in entry \
                and kind != "pool_deposit":
            # Only a calm pool_deposit journals now=None
            # (section 10 context); every other transition
            # records the integer it acted at.
            raise ComposedError("stored now is not valid")
        if "rate_bps" in entry:
            self._require_rate(entry["rate_bps"])
        if "keeper_id" in entry:
            self._require_keeper_id(entry["keeper_id"])
        if kind in ("redeem", "swap", "claim_hp_fees") \
                and "hp_id" in entry:
            self._require_hp_id(entry["hp_id"])
        if kind in ("mint", "redeem", "gap_settle", "roll",
                    "step", "accrue",
                    "watch", "unwatch") and not isinstance(
                        entry["vault_id"], str):
            raise ComposedError("stored vault_id is not a string")
        if kind in _CAP_KINDS:
            if any(slices.get(name) for name in (
                    "insurance", "autoroll", "router",
                    "bound", "forwards")):
                raise ComposedError(
                    f"stored {kind} claims sub-journal "
                    "entries a live keeper would not produce")
            self._check_cap_evidence(entry, slices)
            return
        if slices.get("cap_ladder"):
            raise ComposedError(
                f"stored {kind} claims cap-ladder journal "
                "entries a live keeper would not produce")
        if kind == "mint" and self._cap_ladder is not None:
            self._check_cap_facts(
                entry, pool["vault_currencies"].get(
                    entry["vault_id"]), pool)
        if kind == "swap" and self._cap_ladder is not None:
            self._check_cap_facts(
                entry, self._swap_output_currency(
                    entry["direction"]), pool)
        if kind in _ROUTER_KINDS:
            if slices.get("forwards"):
                raise ComposedError(
                    f"stored {kind} claims forwards journal "
                    "entries a live keeper would not produce")
            checker = getattr(self, f"_check_{kind}")
            checker(entry, slices, bookings, bound_bookings,
                    tracked, watched, pool)
            return
        if kind in _FORWARD_KINDS:
            checker = getattr(self, f"_check_{kind}")
            checker(entry, slices, forward_ledger)
            return
        if slices.get("router") or slices.get("bound") \
                or slices.get("forwards"):
            raise ComposedError(
                f"stored {kind} claims router/bound/forwards "
                "journal entries a live keeper would not "
                "produce")
        checker = getattr(self, f"_check_{kind}")
        checker(entry, slices["insurance"],
                slices["autoroll"], bookings, tracked, watched)

    @staticmethod
    def _require_slice_kinds(slice_, kinds, what):
        if [e["kind"] for e in slice_] != kinds:
            raise ComposedError(
                f"stored {what} does not claim the sub-journal "
                f"entries a live keeper would have produced "
                f"({kinds})")

    @staticmethod
    def _check_booking(entry, bookings, purpose, applied):
        seq = entry["booking_seq"]
        booked = bookings.get(seq) if _is_int(seq) else None
        if booked is None \
                or booked["vault_id"] != entry["vault_id"] \
                or booked["purpose"] != purpose \
                or booked["round_hash"] != entry["round_hash"] \
                or booked["booked_at"] != entry["now"] \
                or booked["outcome"] != (
                    "booked" if applied else "rejected") \
                or list(booked["failures"]) != entry["failures"]:
            raise ComposedError(
                "stored entry does not consume the booking it "
                "claims, with matching vault, purpose, round, "
                "time, outcome and failures")
        return booked

    @staticmethod
    def _check_keeper_identity(entry, sub, what):
        # The composed entry and its insurance slice record
        # the same executing-keeper identity, in the same
        # shape: a legacy (pre-attribution) entry claims
        # only a legacy slice, a current entry only a
        # current slice naming the same keeper (None
        # unattributed). Forging either side alone fails.
        if ("keeper_id" in entry) != ("keeper_id" in sub) \
                or entry.get("keeper_id") \
                != sub.get("keeper_id"):
            raise ComposedError(
                f"stored {what} keeper identity does not "
                "match its insurance slice")

    @staticmethod
    def _check_hp_identity(entry, sub, what):
        # The composed entry and its insurance slice record
        # the same hedge-provider identity, in the same
        # shape: a legacy (pre-attribution) entry claims
        # only a legacy slice, a current entry only a
        # current slice naming the same hedge provider
        # (None unattributed). Forging either side alone
        # fails.
        if ("hp_id" in entry) != ("hp_id" in sub) \
                or entry.get("hp_id") != sub.get("hp_id"):
            raise ComposedError(
                f"stored {what} hedge-provider identity does "
                "not match its insurance slice")

    @staticmethod
    def _check_cap_facts(entry, expected_currency, pool):
        # Re-judge a mint/swap entry's recorded cap check
        # (header): the currency must be the one the mint
        # actually issued (or would issue), the tier the
        # ladder journal prefix tiled up to this entry
        # recomputes, the cap that tier's cap, and the
        # recorded figures strict ints inside it. A
        # section 24 entry also carries the derived fund
        # figure: the effective cap must recompute from
        # tier and fund by the ladder's own formula and
        # the figures must fit inside that, not merely the
        # tier. The pre-section-24 shape (no fund facts)
        # loads only before the first fund-carrying cap
        # entry -- after the cutover, stripping the fund
        # facts fails even rechained. Forged
        # tier/cap/currency, or figures forged over the
        # effective cap, fail even rechained; the round
        # itself is not journaled (its hash is), so replay
        # re-judges the recorded derived figures and
        # cannot re-derive them from prices (header).
        tier = pool["cap_tiers"].get(expected_currency) \
            if isinstance(expected_currency, str) else None
        if tier is None \
                or entry.get("cap_currency") \
                != expected_currency \
                or not _is_int(entry.get("cap_tier")) \
                or entry["cap_tier"] != tier \
                or entry.get("cap_usd_cents") \
                != cap_ladder_module.CAP_TIERS_USD_CENTS[tier] \
                or not _is_int(
                    entry.get("cap_supply_usd_cents")) \
                or entry["cap_supply_usd_cents"] < 0 \
                or not _is_int(
                    entry.get("cap_mint_usd_cents")) \
                or entry["cap_mint_usd_cents"] <= 0 \
                or entry["cap_supply_usd_cents"] \
                + entry["cap_mint_usd_cents"] \
                > entry["cap_usd_cents"]:
            raise ComposedError(
                "stored mint/swap cap facts do not "
                "recompute: currency, tier and cap must "
                "match the cap-ladder journal at that point "
                "and the recorded USD-equivalent figures "
                "must fit inside the cap")
        if "cap_fund_usd_cents" not in entry:
            if pool.get("cap_fund_seen"):
                raise ComposedError(
                    "stored mint/swap cap facts carry no "
                    "fund figure after the section 24 "
                    "cutover; the pre-gate shape loads only "
                    "before the first fund-carrying cap "
                    "entry")
            return
        pool["cap_fund_seen"] = True
        fund = entry["cap_fund_usd_cents"]
        tiers = cap_ladder_module.CAP_TIERS_USD_CENTS
        if not _is_int(fund) or fund < 0 \
                or entry.get("cap_effective_usd_cents") \
                != min(tiers[tier],
                       max(tiers[0],
                           fund * 10_000
                           // cap_ladder_module
                           .FUND_GATE_BPS)) \
                or entry["cap_supply_usd_cents"] \
                + entry["cap_mint_usd_cents"] \
                > entry["cap_effective_usd_cents"]:
            raise ComposedError(
                "stored mint/swap fund-gated cap facts do "
                "not recompute: the effective cap must be "
                "min(tier cap, max(tier-0 cap, fund / "
                "2.5%)) and the recorded figures must fit "
                "inside it (DECISIONS.md section 24)")

    def _check_cap_evidence(self, entry, slices):
        sub_kind = _CAP_SUB_KINDS[entry["kind"]]
        self._require_slice_kinds(
            slices.get("cap_ladder", []), [sub_kind],
            entry["kind"])
        sub = slices["cap_ladder"][0]
        if sub["seq"] != entry["cap_ladder_journal_seq"] \
                or any(entry[field] != sub[field]
                       for field in _BASE_FIELDS[entry["kind"]]
                       if field in sub and field not in (
                           "seq", "prev_hash", "kind",
                           "entry_hash")):
            raise ComposedError(
                f"stored {entry['kind']} does not match "
                "its cap-ladder journal entry")

    @staticmethod
    def _check_accrual(entry, accrual):
        if accrual["vault_id"] != entry["vault_id"] \
                or accrual["rate_bps"] != entry["rate_bps"] \
                or accrual["checkpoint_after"] != entry["now"]:
            raise ComposedError(
                "stored accrual does not match the entry's "
                "vault, explicit rate and now")

    @staticmethod
    def _require_tracked_open(entry, tracked, what,
                              vault_id=None):
        state = tracked.get(
            entry["vault_id"] if vault_id is None else vault_id)
        if state is None or state["status"] != "open":
            raise ComposedError(
                f"stored {what} names a vault that was not "
                "tracked open by the insurance keeper at that "
                "point")
        return state

    def _check_mint(self, entry, insurance_slice, autoroll_slice,
                    bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "mint")
        self._require_slice_kinds(
            insurance_slice,
            ["mint_fee"] if entry["applied"] is True else [],
            "mint")
        if not isinstance(entry["applied"], bool):
            raise ComposedError("stored applied is not a boolean")
        self._check_booking(entry, bookings, "mint",
                            entry["applied"])
        if entry["applied"]:
            sub = insurance_slice[0]
            if sub["vault_id"] != entry["vault_id"] \
                    or sub["engine_journal_seq"] \
                    != entry["engine_journal_seq"]:
                raise ComposedError(
                    "stored mint does not match its mint_fee "
                    "routing")
        elif entry["engine_journal_seq"] is not None:
            raise ComposedError(
                "stored refused mint claims an engine entry")

    def _check_watch(self, entry, insurance_slice, autoroll_slice,
                     bookings, tracked, watched):
        self._require_slice_kinds(insurance_slice, [], "watch")
        self._require_slice_kinds(autoroll_slice, ["watch"],
                                  "watch")
        self._require_tracked_open(entry, tracked, "watch")
        if autoroll_slice[0]["vault_id"] != entry["vault_id"]:
            raise ComposedError(
                "stored watch does not match its auto-roll "
                "watch entry")

    def _check_unwatch(self, entry, insurance_slice,
                       autoroll_slice, bookings, tracked,
                       watched):
        self._require_slice_kinds(insurance_slice, [],
                                  "unwatch")
        self._require_slice_kinds(autoroll_slice, ["unwatch"],
                                  "unwatch")
        # No tracked-open requirement: unwatch also cleans
        # up a stranded watch on a settled/rolled vault.
        # The vault must have been watched at this point,
        # and every recorded lineage field must recompute
        # from the auto-roll slice it claims.
        if entry["vault_id"] not in watched:
            raise ComposedError(
                "stored unwatch names a vault that was not "
                "watched at that point")
        sub = autoroll_slice[0]
        for field in ("vault_id", "root_id", "generation",
                      "due_before", "vault_status"):
            if entry[field] != sub[field]:
                raise ComposedError(
                    f"stored unwatch {field} does not match "
                    "its auto-roll unwatch entry")

    def _check_step(self, entry, insurance_slice, autoroll_slice,
                    bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, ["step"], "step")
        self._require_tracked_open(entry, tracked, "step")
        sub = autoroll_slice[0]
        for field in ("vault_id", "successor_vault_id",
                      "watched_vault_id_after",
                      "generation_after", "action", "due_after",
                      "round_hash", "booking_seq",
                      "engine_journal_seq", "failures", "now"):
            if entry[field] != sub[field]:
                raise ComposedError(
                    f"stored step {field} does not match its "
                    "auto-roll step entry")
        action = entry["action"]
        if action == autoroll.ACTION_ROLLED:
            self._require_slice_kinds(
                insurance_slice, ["accrual", "roll_carry"],
                "rolled step")
            self._check_accrual(entry, insurance_slice[0])
            carry = insurance_slice[1]
            if carry["vault_id"] != entry["vault_id"] \
                    or carry["successor_vault_id"] \
                    != entry["successor_vault_id"] \
                    or carry["engine_journal_seq"] \
                    != entry["engine_journal_seq"] \
                    or carry["payable_carried_sats"] \
                    != entry["payable_carried_sats"]:
                raise ComposedError(
                    "stored rolled step does not match its "
                    "payable carry")
            self._check_keeper_identity(entry, carry,
                                        "rolled step")
        elif action == autoroll.ACTION_ROLL_REFUSED \
                and entry["booking_seq"] is not None:
            self._require_slice_kinds(
                insurance_slice, ["accrual"], "refused step")
            self._check_accrual(entry, insurance_slice[0])
            if entry["payable_carried_sats"] is not None:
                raise ComposedError(
                    "stored refused step claims a payable carry")
        elif action in _NO_ACCRUAL_ACTIONS or (
                action == autoroll.ACTION_ROLL_REFUSED
                and entry["booking_seq"] is None):
            self._require_slice_kinds(insurance_slice, [], "step")
            if entry["payable_carried_sats"] is not None:
                raise ComposedError(
                    "stored step claims a payable carry without "
                    "rolling")
        else:
            raise ComposedError(
                f"stored step action {action!r} is not one a "
                "live keeper produces")
        if entry["booking_seq"] is not None:
            purpose = "settlement" if sub["due_before"] \
                else "roll_check"
            applied = action not in (
                autoroll.ACTION_CHECK_REFUSED,
                autoroll.ACTION_ROLL_REFUSED)
            self._check_booking(entry, bookings, purpose, applied)

    def _check_redeem(self, entry, insurance_slice, autoroll_slice,
                      bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "redeem")
        self._require_tracked_open(entry, tracked, "redeem")
        if not isinstance(entry["applied"], bool):
            raise ComposedError("stored applied is not a boolean")
        self._require_slice_kinds(
            insurance_slice,
            ["accrual", "redeem"] if entry["applied"]
            else ["accrual"], "redeem")
        self._check_accrual(entry, insurance_slice[0])
        self._check_booking(entry, bookings, "settlement",
                            entry["applied"])
        if entry["applied"]:
            sub = insurance_slice[1]
            if sub["vault_id"] != entry["vault_id"] \
                    or sub["engine_journal_seq"] \
                    != entry["engine_journal_seq"] \
                    or sub["stability_paid_sats"] \
                    != entry["stability_paid_sats"]:
                raise ComposedError(
                    "stored redeem does not match its stability "
                    "settlement")
            self._check_hp_identity(entry, sub, "redeem")
        elif entry["engine_journal_seq"] is not None \
                or entry["stability_paid_sats"] is not None:
            raise ComposedError(
                "stored refused redeem claims a settlement")

    def _check_roll(self, entry, insurance_slice, autoroll_slice,
                    bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "roll")
        self._require_tracked_open(entry, tracked, "roll")
        if entry["vault_id"] in watched:
            raise ComposedError(
                "stored manual roll names a watched vault; "
                "watched vaults roll through step")
        if not isinstance(entry["applied"], bool):
            raise ComposedError("stored applied is not a boolean")
        self._require_slice_kinds(
            insurance_slice,
            ["accrual", "roll_carry"] if entry["applied"]
            else ["accrual"], "roll")
        self._check_accrual(entry, insurance_slice[0])
        self._check_booking(entry, bookings, "settlement",
                            entry["applied"])
        if entry["applied"]:
            sub = insurance_slice[1]
            if sub["vault_id"] != entry["vault_id"] \
                    or sub["successor_vault_id"] \
                    != entry["successor_vault_id"] \
                    or sub["engine_journal_seq"] \
                    != entry["engine_journal_seq"] \
                    or sub["payable_carried_sats"] \
                    != entry["payable_carried_sats"]:
                raise ComposedError(
                    "stored manual roll does not match its "
                    "payable carry")
            self._check_keeper_identity(entry, sub,
                                        "manual roll")
        elif entry["engine_journal_seq"] is not None \
                or entry["payable_carried_sats"] is not None:
            raise ComposedError(
                "stored refused manual roll claims a carry")

    def _check_accrue(self, entry, insurance_slice, autoroll_slice,
                      bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "accrue")
        self._require_slice_kinds(insurance_slice, ["accrual"],
                                  "accrue")
        self._require_tracked_open(entry, tracked, "accrue")
        self._check_accrual(entry, insurance_slice[0])
        if insurance_slice[0]["amount_sats"] \
                != entry["amount_sats"] \
                or insurance_slice[0]["payable_after_sats"] \
                != entry["payable_after_sats"]:
            raise ComposedError(
                "stored accrual amount does not recompute")

    def _check_gap_settle(self, entry, insurance_slice,
                          autoroll_slice, bookings, tracked,
                          watched):
        self._require_slice_kinds(autoroll_slice, [],
                                  "gap_settle")
        self._require_tracked_open(entry, tracked,
                                   "gap_settle")
        if not isinstance(entry["applied"], bool):
            raise ComposedError("stored applied is not a boolean")
        self._require_slice_kinds(
            insurance_slice,
            ["accrual", "gap_settlement"] if entry["applied"]
            else ["accrual"], "gap_settle")
        self._check_accrual(entry, insurance_slice[0])
        self._check_booking(entry, bookings, "settlement",
                            entry["applied"])
        if entry["applied"]:
            sub = insurance_slice[1]
            if sub["vault_id"] != entry["vault_id"] \
                    or sub["engine_journal_seq"] \
                    != entry["engine_journal_seq"] \
                    or sub["stability_unpaid_sats"] \
                    != entry["stability_unpaid_sats"] \
                    or sub["obligation_ref"] \
                    != entry["obligation_ref"] \
                    or sub["shortfall_sats"] \
                    != entry["shortfall_sats"]:
                raise ComposedError(
                    "stored gap_settle does not match its "
                    "derived obligation")
        elif entry["engine_journal_seq"] is not None \
                or entry["stability_unpaid_sats"] is not None \
                or entry["obligation_ref"] is not None \
                or entry["shortfall_sats"] is not None:
            raise ComposedError(
                "stored refused gap_settle claims an "
                "obligation")

    def _check_draw(self, entry, insurance_slice, autoroll_slice,
                    bookings, tracked, watched):
        self._require_slice_kinds(autoroll_slice, [], "draw")
        self._require_slice_kinds(insurance_slice, ["draw"],
                                  "draw")
        sub = insurance_slice[0]
        # Current and legacy shapes match only their own
        # insurance slice shape; the insurance loader has
        # already recomputed every amount and enforced the
        # section 19 cutover on legacy shapes.
        if ("obligation_ref" in entry) != \
                ("obligation_ref" in sub) \
                or entry.get("obligation_ref") \
                != sub.get("obligation_ref") \
                or entry.get("escrow_balance_after") \
                != sub.get("escrow_balance_after") \
                or sub["currency"] != entry["currency"] \
                or sub["shortfall_sats"] \
                != entry["shortfall_sats"] \
                or sub["covered_sats"] != entry["covered_sats"] \
                or sub["uncovered_sats"] \
                != entry["uncovered_sats"]:
            raise ComposedError(
                "stored draw does not match its fund draw")

    def _check_draw_in_kind(self, entry, insurance_slice,
                            autoroll_slice, bookings, tracked,
                            watched):
        self._require_slice_kinds(autoroll_slice, [],
                                  "draw_in_kind")
        self._require_slice_kinds(insurance_slice,
                                  ["in_kind_draw"],
                                  "draw_in_kind")
        sub = insurance_slice[0]
        if ("obligation_ref" in entry) != \
                ("obligation_ref" in sub) \
                or entry.get("obligation_ref") \
                != sub.get("obligation_ref") \
                or entry.get("obligation_cents") \
                != sub.get("obligation_cents") \
                or entry.get("uncovered_cents") \
                != sub.get("uncovered_cents") \
                or entry.get("escrow_in_kind_balance_after") \
                != sub.get("escrow_in_kind_balance_after") \
                or sub["currency"] != entry["currency"] \
                or sub["amount_cents"] \
                != entry["amount_cents"] \
                or sub["in_kind_balance_after"] \
                != entry["in_kind_balance_after"]:
            raise ComposedError(
                "stored draw_in_kind does not match its "
                "in-kind draw")

    def _check_claim_unallocated_insurance(
            self, entry, insurance_slice, autoroll_slice,
            bookings, tracked, watched):
        self._require_slice_kinds(
            autoroll_slice, [], "claim_unallocated_insurance")
        self._require_slice_kinds(
            insurance_slice, ["unallocated_insurance_claim"],
            "claim_unallocated_insurance")
        sub = insurance_slice[0]
        if sub["currency"] != entry["currency"] \
                or sub["amount_sats"] != entry["amount_sats"] \
                or sub["unallocated_balance_after"] \
                != entry["unallocated_balance_after"] \
                or sub["fund_balance_after"] \
                != entry["fund_balance_after"]:
            raise ComposedError(
                "stored claim_unallocated_insurance does not "
                "match its unallocated insurance claim")

    def _check_claim_unallocated_lp(
            self, entry, insurance_slice, autoroll_slice,
            bookings, tracked, watched):
        self._require_slice_kinds(
            autoroll_slice, [], "claim_unallocated_lp")
        self._require_slice_kinds(
            insurance_slice, ["unallocated_lp_claim"],
            "claim_unallocated_lp")
        sub = insurance_slice[0]
        if sub["currency"] != entry["currency"] \
                or sub["amount_sats"] != entry["amount_sats"] \
                or sub["unallocated_balance_after"] \
                != entry["unallocated_balance_after"] \
                or sub["lp_paid_after"] \
                != entry["lp_paid_after"]:
            raise ComposedError(
                "stored claim_unallocated_lp does not match "
                "its unallocated LP claim")
        # Section 13: the collective claim sweeps only
        # the exact pre-pool/out-of-pair bucket derived
        # at this point -- never a holder's claimable and
        # never the locked-genesis/index-dust residual.
        # A forged amount, and a legacy pool-era sweep of
        # holder-attributed accrual, fail here even
        # rechained; a legacy no-pool claim records the
        # whole outstanding slice, which is the bucket.
        if not _is_int(entry["amount_sats"]) \
                or entry["amount_sats"] != \
                self._unallocated_lp.collective_claimable(
                    entry["currency"]):
            raise ComposedError(
                "stored claim_unallocated_lp amount is not "
                "the exact unattributed bucket derived at "
                "that point; the collective claim sweeps "
                "no holder claimable and no "
                "locked-genesis/index-dust residual")

    def _check_claim_unallocated_lp_for(
            self, entry, insurance_slice, autoroll_slice,
            bookings, tracked, watched):
        self._require_slice_kinds(
            autoroll_slice, [], "claim_unallocated_lp_for")
        self._require_slice_kinds(
            insurance_slice, ["unallocated_lp_claim"],
            "claim_unallocated_lp_for")
        sub = insurance_slice[0]
        if sub["currency"] != entry["currency"] \
                or sub["amount_sats"] != entry["amount_sats"] \
                or sub["unallocated_balance_after"] \
                != entry["unallocated_balance_after"] \
                or sub["lp_paid_after"] \
                != entry["lp_paid_after"]:
            raise ComposedError(
                "stored claim_unallocated_lp_for does not "
                "match its unallocated LP claim")
        # Section 13: the amount must be exactly the
        # holder's derived claimable at this point (an
        # unknown or malformed holder raises in
        # claimable), and holder_paid_after its paid
        # ledger after the claim; a forged holder,
        # amount or paid balance fails even rechained.
        amount = self._unallocated_lp.claimable(
            entry["holder"], entry["currency"])
        if not _is_int(entry["amount_sats"]) \
                or not _is_int(entry["holder_paid_after"]) \
                or amount == 0 \
                or entry["amount_sats"] != amount \
                or entry["holder_paid_after"] != \
                self._unallocated_lp.paid(
                    entry["holder"], entry["currency"]) \
                + amount:
            raise ComposedError(
                "stored claim_unallocated_lp_for amount "
                "or holder_paid_after is not the holder's "
                "derived claimable and paid ledger at "
                "that point")

    def _check_claim_keeper_fees(
            self, entry, insurance_slice, autoroll_slice,
            bookings, tracked, watched):
        self._require_slice_kinds(
            autoroll_slice, [], "claim_keeper_fees")
        self._require_slice_kinds(
            insurance_slice, ["keeper_fee_claim"],
            "claim_keeper_fees")
        sub = insurance_slice[0]
        if sub["currency"] != entry["currency"] \
                or sub["amount_sats"] != entry["amount_sats"] \
                or sub["keeper_claimable_balance_after"] \
                != entry["keeper_claimable_balance_after"] \
                or sub["keeper_paid_after"] \
                != entry["keeper_paid_after"] \
                or sub.get("keeper_paid_for_after") \
                != entry.get("keeper_paid_for_after"):
            raise ComposedError(
                "stored claim_keeper_fees does not match its "
                "keeper fee claim")
        self._check_keeper_identity(entry, sub,
                                    "claim_keeper_fees")

    def _check_claim_hp_fees(
            self, entry, insurance_slice, autoroll_slice,
            bookings, tracked, watched):
        self._require_slice_kinds(
            autoroll_slice, [], "claim_hp_fees")
        self._require_slice_kinds(
            insurance_slice, ["hp_fee_claim"],
            "claim_hp_fees")
        sub = insurance_slice[0]
        if sub["currency"] != entry["currency"] \
                or sub["amount_sats"] != entry["amount_sats"] \
                or sub["hp_claimable_balance_after"] \
                != entry["hp_claimable_balance_after"] \
                or sub["hp_paid_after"] \
                != entry["hp_paid_after"] \
                or sub.get("hp_paid_for_after") \
                != entry.get("hp_paid_for_after"):
            raise ComposedError(
                "stored claim_hp_fees does not match its "
                "HP fee claim")
        self._check_hp_identity(entry, sub, "claim_hp_fees")

    def _check_pool_booking(self, entry, bound_bookings):
        seq = entry["booking_seq"]
        booked = bound_bookings.get(seq) if _is_int(seq) else None
        if booked is None \
                or booked["vault_id"] \
                != self._router.bound_amm.pool_id \
                or booked["purpose"] != "amm_rate" \
                or booked["round_hash"] != entry["round_hash"] \
                or booked["booked_at"] != entry["now"] \
                or booked["stress_fired"] \
                != entry["stress_fired"] \
                or booked["breaker_active"] \
                != entry["breaker_active"] \
                or booked["outcome"] != (
                    "booked" if entry["applied"] else "rejected") \
                or list(booked["failures"]) != entry["failures"]:
            raise ComposedError(
                "stored pool entry does not consume the bound "
                "booking it claims, with matching pool, "
                "purpose, round, time, context, outcome and "
                "failures")

    def _check_pool_common(self, entry, slices, bound_bookings,
                           bound_kind):
        insurance_slice = slices["insurance"]
        autoroll_slice = slices["autoroll"]
        router_slice = slices["router"]
        bound_slice = slices["bound"]
        self._require_slice_kinds(insurance_slice, [],
                                  entry["kind"])
        self._require_slice_kinds(autoroll_slice, [],
                                  entry["kind"])
        self._require_slice_kinds(router_slice, [], entry["kind"])
        if not isinstance(entry["applied"], bool) \
                or not isinstance(entry["stress_fired"], bool) \
                or not isinstance(entry["breaker_active"], bool):
            raise ComposedError(
                "stored pool entry applied/context is not "
                "boolean")
        self._require_slice_kinds(
            bound_slice,
            [bound_kind] if entry["applied"] else [],
            entry["kind"])
        self._check_pool_booking(entry, bound_bookings)
        if entry["applied"]:
            sub = bound_slice[0]
            if sub["seq"] != entry["bound_journal_seq"] \
                    or sub["booking_seq"] \
                    != entry["booking_seq"] \
                    or sub["round_hash"] != entry["round_hash"]:
                raise ComposedError(
                    "stored pool entry does not match its "
                    "bound journal entry")
            return sub
        if entry["bound_journal_seq"] is not None:
            raise ComposedError(
                "stored refused pool entry claims a bound "
                "journal entry")
        return None

    def _check_pool_open(self, entry, slices, bookings,
                         bound_bookings, tracked, watched, pool):
        if pool["opened"]:
            raise ComposedError(
                "stored pool_open after the pool already "
                "opened")
        if entry["genesis_lp_holder"] is not None and (
                not isinstance(entry["genesis_lp_holder"], str)
                or not entry["genesis_lp_holder"]):
            raise ComposedError(
                "stored pool_open genesis_lp_holder is not "
                "null or a non-empty string")
        sub = self._check_pool_common(entry, slices,
                                      bound_bookings, "genesis")
        if sub is not None:
            # Keeper carve terms (section 14) match in
            # the same shape: a legacy entry claims only
            # a legacy genesis (no terms, carve 0
            # forever), a current entry only a genesis
            # journaling the same terms.
            keeper_terms = (
                "recentre_keeper_carve_percent",
                "recentre_keeper_bounty_cap_quote_cents")
            if any(sub[field] != entry[field]
                   for field in _POOL_TERMS) \
                    or sub["genesis_lp_holder"] \
                    != entry["genesis_lp_holder"] \
                    or sub["genesis_shares"] \
                    != entry["genesis_shares"] \
                    or ("recentre_keeper_carve_percent"
                        in entry) != (
                            "recentre_keeper_carve_percent"
                            in sub) \
                    or any(sub.get(field) != entry.get(field)
                           for field in keeper_terms):
                raise ComposedError(
                    "stored pool_open terms or genesis LP "
                    "holder/shares do not match its genesis "
                    "entry")
            pool["opened"] = True
        elif entry["genesis_shares"] is not None:
            raise ComposedError(
                "stored refused pool_open claims genesis "
                "shares")

    def _check_pool_recentre(self, entry, slices, bookings,
                             bound_bookings, tracked, watched,
                             pool):
        if not pool["opened"]:
            raise ComposedError(
                "stored pool_recentre before the pool opened")
        sub = self._check_pool_common(
            entry, slices, bound_bookings, "recentre")
        if sub is not None:
            # Keeper identity (section 14) matches in
            # the same shape: a legacy entry claims only
            # a legacy bound slice (no keeper, no
            # bounty), a current entry only a slice
            # naming the same keeper (None: no bounty).
            # Forging either side alone fails; the bound
            # loader re-judges due eligibility and
            # recomputes the bounty itself.
            if ("keeper_id" in entry) != ("keeper_id" in sub) \
                    or entry.get("keeper_id") \
                    != sub.get("keeper_id"):
                raise ComposedError(
                    "stored pool_recentre keeper identity "
                    "does not match its bound journal slice")

    def _check_pool_lp(self, entry, slices, pool, bound_kind,
                       fields, insurance_kinds=()):
        if not pool["opened"]:
            raise ComposedError(
                f"stored {entry['kind']} before the pool "
                "opened")
        self._require_slice_kinds(
            slices["insurance"], list(insurance_kinds),
            entry["kind"])
        for name in ("autoroll", "router"):
            self._require_slice_kinds(
                slices[name], [], entry["kind"])
        self._require_slice_kinds(
            slices["bound"], [bound_kind], entry["kind"])
        sub = slices["bound"][0]
        if sub["seq"] != entry["bound_journal_seq"] or any(
                sub[field] != entry[field] for field in fields):
            raise ComposedError(
                f"stored {entry['kind']} inputs or amounts "
                "do not recompute from the bound journal "
                "slice it claims (whose loader recomputes "
                "every allocation, mint and payout)")

    def _check_pool_deposit(self, entry, slices, bookings,
                            bound_bookings, tracked, watched,
                            pool):
        fields = ("holder", "base_cents", "quote_cents",
                  "shares_minted", "holder_shares",
                  "total_shares")
        if "breaker_active" in entry:
            # The recorded context must match the bound
            # slice exactly (whose loader re-judges the
            # section 10 gate); a legacy bound slice under a
            # current composed entry is a forgery shape.
            sub = slices["bound"][0] if slices["bound"] else {}
            if not isinstance(entry["breaker_active"], bool) \
                    or sub.get("breaker_active") \
                    != entry["breaker_active"] \
                    or sub.get("now") != entry["now"]:
                raise ComposedError(
                    "stored pool_deposit breaker context does "
                    "not match the bound journal slice it "
                    "claims")
            fields += ("breaker_active", "now")
        self._check_pool_lp(entry, slices, pool, "deposit",
                            fields)

    def _check_pool_withdraw(self, entry, slices, bookings,
                             bound_bookings, tracked, watched,
                             pool):
        self._check_pool_lp(
            entry, slices, pool, "withdraw",
            ("holder", "shares", "base_payout_cents",
             "quote_payout_cents", "holder_shares",
             "total_shares"))

    def _check_pool_claim_lp_fees(self, entry, slices,
                                  bookings, bound_bookings,
                                  tracked, watched, pool):
        self._check_pool_lp(
            entry, slices, pool, "claim_lp_fees",
            ("holder", "base_payout_cents",
             "quote_payout_cents", "holder_shares",
             "total_shares"))

    def _check_pool_claim_insurance_fees(
            self, entry, slices, bookings, bound_bookings,
            tracked, watched, pool):
        if "base_in_kind_credited_cents" not in entry:
            # Legacy pre-crediting shape (_LEGACY_FIELDS):
            # empty insurance slice, loads unchanged.
            self._check_pool_lp(
                entry, slices, pool, "claim_insurance_fees",
                ("base_payout_cents", "quote_payout_cents",
                 "base_insurance_allocation_cents",
                 "quote_insurance_allocation_cents"))
            return
        bound = self._router.bound_amm
        expected = []
        for currency, payout, credited in (
                (bound.base_currency,
                 entry["base_payout_cents"],
                 entry["base_in_kind_credited_cents"]),
                (bound.quote_currency,
                 entry["quote_payout_cents"],
                 entry["quote_in_kind_credited_cents"])):
            if not _is_int(payout) or payout < 0 \
                    or credited != payout:
                raise ComposedError(
                    "stored pool_claim_insurance_fees credited "
                    "amount does not equal its payout per "
                    "currency; in-kind crediting is exact "
                    "conservation, never a conversion")
            if payout > 0:
                expected.append((currency, payout))
        self._check_pool_lp(
            entry, slices, pool, "claim_insurance_fees",
            ("base_payout_cents", "quote_payout_cents",
             "base_insurance_allocation_cents",
             "quote_insurance_allocation_cents"),
            insurance_kinds=["in_kind_credit"] * len(expected))
        claimed = [(sub["currency"], sub["amount_cents"])
                   for sub in slices["insurance"]]
        if claimed != expected:
            raise ComposedError(
                "stored pool_claim_insurance_fees insurance "
                "slice credits do not equal its per-currency "
                "payouts in base/quote order; a forged or "
                "bypass in-kind credit does not load")

    def _check_pool_claim_recentre_keeper_fees(
            self, entry, slices, bookings, bound_bookings,
            tracked, watched, pool):
        self._check_pool_lp(
            entry, slices, pool,
            "claim_recentre_keeper_fees",
            ("keeper_id", "base_payout_cents",
             "quote_payout_cents"))

    def _check_swap(self, entry, slices, bookings,
                    bound_bookings, tracked, watched, pool):
        autoroll_slice = slices["autoroll"]
        self._require_slice_kinds(autoroll_slice, [], "swap")
        if not isinstance(entry["applied"], bool) \
                or not isinstance(entry["stress_fired"], bool) \
                or not isinstance(entry["breaker_active"], bool) \
                or not isinstance(entry["input_vault_id"], str) \
                or not isinstance(entry["output_vault_id"], str):
            raise ComposedError(
                "stored swap applied/context/vault ids are "
                "not valid")
        state = self._require_tracked_open(
            entry, tracked, "swap", entry["input_vault_id"])
        if entry["now"] < state["checkpoint"]:
            raise ComposedError(
                "stored swap now is before the input vault's "
                "accrual checkpoint at that point")
        # The recorded payable must recompute from the
        # tracked stability state at the explicit now/rate,
        # whenever quoting priced it (header). When it is
        # None the backstop refused before fundability,
        # which the re-quote below reproduces.
        payable = state["payable_sats"] + \
            insurance.stability_accrual(
                state["collateral_sats_per_side"],
                entry["rate_bps"],
                entry["now"] - state["checkpoint"],
                state.get("payable_remainder_num", 0))[0]
        if entry["stability_payable_sats"] is not None \
                and entry["stability_payable_sats"] != payable:
            raise ComposedError(
                "stored swap stability payable does not "
                "recompute from the tracked collateral, "
                "checkpoint and payable at its explicit now "
                "and rate")
        self._requote_swap(entry)
        if entry["route"] == router.ROUTE_AMM:
            self._check_swap_amm(entry, slices, pool)
        elif entry["route"] == router.ROUTE_BACKSTOP \
                and entry["applied"]:
            self._check_swap_backstop(entry, slices, bookings)
        elif entry["route"] == router.ROUTE_BACKSTOP:
            self._check_swap_refused(entry, slices, bookings)
        else:
            raise ComposedError(
                f"stored swap route {entry['route']!r} is not "
                "one a live keeper produces")

    def _check_swap_linkage(self, entry, router_entry):
        """Composed swap fields against the router journal
        entry it claims (whose own loader re-quoted both
        routes and recomputed every amount)."""
        try:
            rounds_match = _canonical(
                router_entry["redeem_round"]) \
                == _canonical(entry["redeem_round"]) \
                and _canonical(router_entry["mint_round"]) \
                == _canonical(entry["mint_round"])
        except (TypeError, ValueError):
            rounds_match = False
        if not rounds_match or any(
                router_entry[field] != entry[field] for field in (
                    "direction", "amount_in_cents",
                    "min_amount_out_cents", "input_vault_id",
                    "output_vault_id", "amm_net_out_cents",
                    "amm_refusal", "backstop_net_out_cents",
                    "backstop_refusal", "net_out_cents", "now",
                    "rate_bps", "stability_payable_sats",
                    "stability_paid_sats",
                    "user_net_after_stability_sats")) \
                or router_entry["engine_journal_len"] \
                != entry["engine_journal_len"] \
                or router_entry["bound_journal_len"] \
                != entry["bound_len_before"] \
                or router_entry["seq"] \
                != entry["router_journal_seq"]:
            raise ComposedError(
                "stored swap does not match the router journal "
                "entry it claims, with matching inputs, "
                "quotes, route amounts, stability and linkage")

    def _check_swap_amm(self, entry, slices, pool):
        insurance_slice = slices["insurance"]
        router_slice = slices["router"]
        bound_slice = slices["bound"]
        if not entry["applied"] or entry["failures"] \
                or entry["rejected_leg"] is not None \
                or entry["booking_seq"] is not None \
                or entry["redeem_booking_seq"] is not None \
                or entry["mint_booking_seq"] is not None:
            raise ComposedError(
                "stored AMM swap claims a booking refusal")
        if not pool["opened"]:
            raise ComposedError(
                "stored AMM swap before the pool opened")
        self._require_slice_kinds(insurance_slice, [], "AMM swap")
        self._require_slice_kinds(router_slice, ["amm_swap"],
                                  "AMM swap")
        self._require_slice_kinds(bound_slice, ["swap"],
                                  "AMM swap")
        self._check_swap_linkage(entry, router_slice[0])
        if bound_slice[0]["seq"] != entry["bound_journal_seq"] \
                or router_slice[0]["bound_journal_seq"] \
                != entry["bound_journal_seq"]:
            raise ComposedError(
                "stored AMM swap does not match its bound "
                "journal entry")

    def _check_swap_backstop(self, entry, slices, bookings):
        for leg, seq_field, vault_field, purpose, round_field \
                in (("redeem", "redeem_booking_seq",
                     "input_vault_id", "settlement",
                     "redeem_round"),
                    ("mint", "mint_booking_seq",
                     "output_vault_id", "mint", "mint_round")):
            seq = entry[seq_field]
            booked = bookings.get(seq) if _is_int(seq) else None
            try:
                round_hash = booking.round_hash(
                    entry[round_field])
            except (booking.BookingError, TypeError,
                    ValueError):
                round_hash = None
            if booked is None \
                    or booked["vault_id"] != entry[vault_field] \
                    or booked["purpose"] != purpose \
                    or booked["round_hash"] != round_hash \
                    or booked["booked_at"] != entry["now"] \
                    or booked["stress_fired"] \
                    != entry["stress_fired"] \
                    or booked["breaker_active"] \
                    != entry["breaker_active"] \
                    or booked["outcome"] != "booked" \
                    or booked["failures"]:
                raise ComposedError(
                    f"stored backstop swap {leg} leg does not "
                    "consume the booking it claims, with "
                    "matching vault, purpose, round, time and "
                    "context")
        insurance_slice = slices["insurance"]
        router_slice = slices["router"]
        bound_slice = slices["bound"]
        if entry["failures"] \
                or entry["rejected_leg"] is not None \
                or entry["booking_seq"] is not None \
                or entry["bound_journal_seq"] is not None:
            raise ComposedError(
                "stored applied backstop swap claims a "
                "booking refusal")
        self._require_slice_kinds(
            insurance_slice, ["accrual", "redeem", "mint_fee"],
            "backstop swap")
        self._require_slice_kinds(router_slice, ["backstop_swap"],
                                  "backstop swap")
        self._require_slice_kinds(bound_slice, [],
                                  "backstop swap")
        router_entry = router_slice[0]
        self._check_swap_linkage(entry, router_entry)
        accrual, redeem, mint_fee = insurance_slice
        if accrual["vault_id"] != entry["input_vault_id"] \
                or accrual["rate_bps"] != entry["rate_bps"] \
                or accrual["checkpoint_after"] != entry["now"] \
                or accrual["payable_after_sats"] \
                != entry["stability_payable_sats"] \
                or redeem["vault_id"] != entry["input_vault_id"] \
                or redeem["engine_journal_seq"] \
                != router_entry["redeem_journal_seq"] \
                or redeem["booking_seq"] \
                != entry["redeem_booking_seq"] \
                or router_entry["redeem_booking_seq"] \
                != entry["redeem_booking_seq"] \
                or redeem["stability_paid_sats"] \
                != entry["stability_paid_sats"] \
                or redeem["user_net_after_stability_sats"] \
                != entry["user_net_after_stability_sats"] \
                or mint_fee["vault_id"] \
                != entry["output_vault_id"] \
                or mint_fee["engine_journal_seq"] \
                != router_entry["mint_journal_seq"] \
                or mint_fee["booking_seq"] \
                != entry["mint_booking_seq"] \
                or router_entry["mint_booking_seq"] \
                != entry["mint_booking_seq"] \
                or mint_fee["fee_sats"] \
                != router_entry["mint_fee_sats"] \
                or entry["leftover_sats"] \
                != router_entry["leftover_sats"]:
            raise ComposedError(
                "stored backstop swap does not match its "
                "insurance accrual, stability settlement and "
                "mint-fee routing")
        self._check_hp_identity(entry, redeem,
                                "backstop swap")

    def _check_swap_refused(self, entry, slices, bookings):
        insurance_slice = slices["insurance"]
        router_slice = slices["router"]
        bound_slice = slices["bound"]
        leg = entry["rejected_leg"]
        if leg not in ("redeem", "mint") \
                or not entry["failures"] \
                or entry["router_journal_seq"] is not None \
                or entry["bound_journal_seq"] is not None \
                or entry["redeem_booking_seq"] is not None \
                or entry["mint_booking_seq"] is not None:
            raise ComposedError(
                "stored refused backstop swap does not name "
                "exactly one rejected leg")
        self._require_slice_kinds(router_slice, [],
                                  "refused swap")
        self._require_slice_kinds(bound_slice, [],
                                  "refused swap")
        # The redeem leg's accrual stands; a refused mint leg
        # accrues and routes nothing (header).
        self._require_slice_kinds(
            insurance_slice,
            ["accrual"] if leg == "redeem" else [],
            "refused swap")
        if leg == "redeem":
            accrual = insurance_slice[0]
            if accrual["vault_id"] != entry["input_vault_id"] \
                    or accrual["rate_bps"] != entry["rate_bps"] \
                    or accrual["checkpoint_after"] \
                    != entry["now"] \
                    or accrual["payable_after_sats"] \
                    != entry["stability_payable_sats"]:
                raise ComposedError(
                    "stored refused redeem leg does not match "
                    "its standing accrual")
        seq = entry["booking_seq"]
        booked = bookings.get(seq) if _is_int(seq) else None
        try:
            round_hash = booking.round_hash(entry[
                "redeem_round" if leg == "redeem"
                else "mint_round"])
        except (booking.BookingError, TypeError, ValueError):
            round_hash = None
        if booked is None \
                or booked["vault_id"] != entry[
                    "input_vault_id" if leg == "redeem"
                    else "output_vault_id"] \
                or booked["purpose"] != (
                    "settlement" if leg == "redeem" else "mint") \
                or booked["round_hash"] != round_hash \
                or booked["booked_at"] != entry["now"] \
                or booked["stress_fired"] \
                != entry["stress_fired"] \
                or booked["breaker_active"] \
                != entry["breaker_active"] \
                or booked["outcome"] != "rejected" \
                or list(booked["failures"]) != entry["failures"]:
            raise ComposedError(
                "stored refused swap does not consume the "
                "rejected booking it claims")
        self._retrial_refused_swap(entry)

    def _swap_prefixes(self, entry):
        router_state = self._router.to_dict()
        try:
            return (router.Router._bound_prefix(
                        router_state["bound_amm"],
                        entry["bound_len_before"]),
                    router.Router._engine_prefix(
                        router_state["engine"],
                        entry["engine_journal_len"]))
        except router.RouterError as exc:
            raise ComposedError(
                f"stored swap subsystem prefix at quote time "
                f"does not load: {exc}") from exc

    def _requote_swap(self, entry):
        """Re-quote a stored swap from the subsystem state at
        quote time and the recorded rounds, with the
        recorded stability payable (already recomputed from
        the tracked state by the caller): route choice, both
        quotes or refusals, stability amounts and leftover
        must all match the entry."""
        bound_prefix, engine_prefix = self._swap_prefixes(entry)
        probe = router.Router.__new__(router.Router)
        probe._bound = bound_prefix
        probe._engine = engine_prefix
        probe._stability_payable_fn = None
        probe._leg_fn = None
        probe._journal = []
        # Quote version from the linked router entry (router.py
        # header): a pre-v2 entry re-quotes under version 1, so
        # its out-of-band backstop refusal still recomputes. A
        # refused backstop has no router entry and its backstop
        # QUOTED, which version 1 only did in band -- identical
        # under version 2 -- so the current version is exact
        # there too, and a new tail-302 refusal re-quotes.
        seq = entry["router_journal_seq"]
        journal = self._router.journal
        quote_version = router.QUOTE_VERSION
        if _is_int(seq) and 0 <= seq < len(journal):
            quote_version = journal[seq].get(
                "quote_version", router.QUOTE_VERSION_LEGACY)
        try:
            quoted = probe._quote(
                entry["direction"], entry["amount_in_cents"],
                input_vault_id=entry["input_vault_id"],
                output_vault_id=entry["output_vault_id"],
                redeem_round=entry["redeem_round"],
                mint_round=entry["mint_round"],
                min_amount_out_cents=
                entry["min_amount_out_cents"],
                now=entry["now"], rate_bps=entry["rate_bps"],
                breaker_active=entry["breaker_active"],
                quote_version=quote_version,
                stability_payable_override=
                entry["stability_payable_sats"])
        except router.RouterError as exc:
            raise ComposedError(
                f"stored swap does not re-quote: {exc}") from exc
        stability = quoted.backstop_stability
        if quoted.chosen_route != entry["route"] \
                or entry["amm_net_out_cents"] != (
                    quoted.amm.net_out_cents
                    if quoted.amm else None) \
                or entry["amm_refusal"] != quoted.amm_refusal \
                or entry["backstop_net_out_cents"] != (
                    quoted.backstop.net_out_cents
                    if quoted.backstop else None) \
                or entry["backstop_refusal"] \
                != quoted.backstop_refusal \
                or entry["net_out_cents"] != quoted.net_out_cents \
                or entry["stability_paid_sats"] != (
                    stability.paid_sats if stability else None) \
                or entry["user_net_after_stability_sats"] != (
                    stability.user_net_after_stability_sats
                    if stability else None) \
                or entry["leftover_sats"] != (
                    quoted.backstop.leftover_sats
                    if quoted.backstop else None):
            raise ComposedError(
                "stored swap quotes, route, stability amounts "
                "or leftover do not recompute from the "
                "subsystem state at quote time and the "
                "recorded rounds")

    def _retrial_refused_swap(self, entry):
        """Re-trial a refused backstop's legs in order on the
        engine state at quote time: the recorded leg must be
        the first leg the booking rule refuses, with the
        recorded failures (a refused mint leg means the
        redeem leg booked on trial)."""
        _, prefix = self._swap_prefixes(entry)
        try:
            trial_redeem = prefix.redeem(
                entry["input_vault_id"], entry["redeem_round"],
                stress_fired=entry["stress_fired"],
                breaker_active=entry["breaker_active"],
                now=entry["now"])
            trial_mint = prefix.mint(
                entry["output_vault_id"], entry["mint_round"],
                stress_fired=entry["stress_fired"],
                breaker_active=entry["breaker_active"],
                now=entry["now"]) \
                if trial_redeem.applied else None
        except engine.EngineError as exc:
            raise ComposedError(
                f"stored refused swap legs do not re-trial: "
                f"{exc}") from exc
        if entry["rejected_leg"] == "redeem":
            refused = trial_redeem
        else:
            if not trial_redeem.applied:
                raise ComposedError(
                    "stored refused mint leg's redeem leg "
                    "refuses on re-trial; the mint leg was "
                    "never the first refusal")
            refused = trial_mint
        if refused.applied \
                or list(refused.failures) != entry["failures"]:
            raise ComposedError(
                "stored refused swap leg does not refuse on "
                "re-trial with the recorded failures")

    # -- forwards replay checks ---------------------------------------

    def _check_forward_common(self, entry, slices, sub_kind):
        for name in ("insurance", "autoroll", "router",
                     "bound"):
            if slices.get(name):
                raise ComposedError(
                    f"stored {entry['kind']} claims {name} "
                    "journal entries a live keeper would not "
                    "produce")
        self._require_slice_kinds(
            slices["forwards"], [sub_kind], entry["kind"])
        sub = slices["forwards"][0]
        if not isinstance(entry["forward_id"], str) \
                or sub["forward_id"] != entry["forward_id"] \
                or sub["seq"] != entry["forwards_journal_seq"]:
            raise ComposedError(
                f"stored {entry['kind']} does not match its "
                "forwards journal entry")
        return sub

    @staticmethod
    def _check_forward_pin(entry, forward_ledger, seq,
                           forward_id, oracle_set_id=None,
                           tier_pubkeys=None):
        pin = forward_ledger.get(seq) if _is_int(seq) else None
        if pin is None or pin["kind"] != "pin" \
                or pin["vault_id"] != forward_id \
                or pin["currency"] != forwards.PAIR_LABEL \
                or (oracle_set_id is not None
                    and pin["oracle_set_id"] != oracle_set_id) \
                or (tier_pubkeys is not None
                    and pin["tier_pubkeys"] != tier_pubkeys):
            raise ComposedError(
                "stored forward entry does not consume the "
                "forwards booking-ledger pin it claims")
        return pin

    def _check_forward_booking(self, entry, forward_ledger,
                               purpose):
        seq = entry["booking_seq"]
        booked = forward_ledger.get(seq) \
            if _is_int(seq) else None
        if booked is None or booked["kind"] != "booking" \
                or booked["vault_id"] != entry["forward_id"] \
                or booked["purpose"] != purpose \
                or booked["round_hash"] != entry["round_hash"] \
                or booked["booked_at"] != entry["now"] \
                or booked["stress_fired"] \
                != entry["stress_fired"] \
                or booked["breaker_active"] \
                != entry["breaker_active"] \
                or booked["outcome"] != (
                    "booked" if entry["applied"]
                    else "rejected") \
                or list(booked["failures"]) != entry["failures"]:
            raise ComposedError(
                "stored forward entry does not consume the "
                "forwards booking it claims, with matching "
                "forward, purpose, round, time, context, "
                "outcome and failures")
        return booked

    def _check_forward_attempt(self, entry, slices,
                               forward_ledger, sub_kind,
                               purpose, fields):
        if not isinstance(entry["applied"], bool) \
                or not isinstance(entry["stress_fired"], bool) \
                or not isinstance(
                    entry["breaker_active"], bool):
            raise ComposedError(
                "stored forward entry applied/context is not "
                "boolean")
        sub = self._check_forward_common(entry, slices,
                                         sub_kind)
        if any(sub[field] != entry[field] for field in fields) \
                or sub["booking_seq"] != entry["booking_seq"] \
                or sub["round_hash"] != entry["round_hash"] \
                or sub["stress_fired"] \
                != entry["stress_fired"] \
                or sub["breaker_active"] \
                != entry["breaker_active"] \
                or sub["now"] != entry["now"] \
                or list(sub["failures"]) != entry["failures"] \
                or (sub["outcome"] == "booked") \
                != entry["applied"]:
            raise ComposedError(
                f"stored {entry['kind']} inputs, outcome, "
                "amounts or flags do not recompute from the "
                "forwards journal slice it claims")
        self._check_forward_booking(entry, forward_ledger,
                                    purpose)
        return sub

    def _check_forward_open(self, entry, slices,
                            forward_ledger):
        sub = self._check_forward_common(entry, slices, "open")
        fields = ("hedger_id", "hp_id", "eur_notional_cents",
                  "strike_micro", "inception_btc_usd_cents",
                  "premium_sats", "tenor_days", "inception_at",
                  "maturity", "hedger_required_sats",
                  "hp_required_sats", "hedger_collateral_sats",
                  "hp_collateral_sats", "oracle_set_id",
                  "tier_pubkeys", "booking_pin_seq")
        if any(sub[field] != entry[field] for field in fields):
            raise ComposedError(
                "stored forward_open terms, collateral or "
                "pin linkage do not recompute from the "
                "forwards journal slice it claims")
        self._check_forward_pin(
            entry, forward_ledger, entry["booking_pin_seq"],
            entry["forward_id"], entry["oracle_set_id"],
            entry["tier_pubkeys"])

    def _check_forward_check(self, entry, slices,
                             forward_ledger):
        self._check_forward_attempt(
            entry, slices, forward_ledger, "check",
            "roll_check", ("action", "due_after", "due_reason"))

    def _check_forward_settle(self, entry, slices,
                              forward_ledger):
        self._check_forward_attempt(
            entry, slices, forward_ledger, "settle",
            "settlement",
            ("action", "pnl_sats", "hedger_payout_sats",
             "hp_payout_sats", "premium_sats", "spot_capped",
             "btc_capped"))

    def _check_forward_roll(self, entry, slices,
                            forward_ledger):
        sub = self._check_forward_attempt(
            entry, slices, forward_ledger, "roll",
            "settlement",
            ("action", "successor_forward_id", "pnl_sats",
             "hedger_payout_sats", "hp_payout_sats",
             "successor_strike_micro",
             "successor_hedger_required_sats",
             "successor_hp_required_sats",
             "hedger_top_up_sats", "hedger_excess_sats",
             "hp_top_up_sats", "hp_excess_sats",
             "successor_pin_seq"))
        if sub["successor_premium_sats"] \
                != entry["premium_sats"]:
            raise ComposedError(
                "stored forward_roll successor premium does "
                "not recompute from the forwards journal "
                "slice it claims")
        if entry["applied"]:
            self._check_forward_pin(
                entry, forward_ledger,
                entry["successor_pin_seq"],
                entry["successor_forward_id"])
        elif entry["successor_pin_seq"] is not None:
            raise ComposedError(
                "stored refused forward_roll claims a "
                "successor pin")

