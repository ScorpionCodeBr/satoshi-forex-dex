# SFD Phase 2 emulated insurance fund + stability fee
# (whitepaper sections 7/8).
#
# Why this module exists. engine.Engine charges the 0.10%
# mint/redeem fees into one recorded fee balance with no
# recipient split, and nothing collected the stability fee
# or held the per-currency insurance fund section 7 defines.
# This keeper is that wiring, emulated in one process under
# the only-us-and-code rule: it owns one Engine handed in
# already set up, exactly as router.Router and
# autoroll.AutoRollKeeper own theirs. Open vaults through
# keeper.engine, then mint, redeem and roll through here so
# every fee is routed as it is charged. The keeper opens
# nothing itself.
#
# Decided parameters only (sections 7/8); nothing else is
# invented:
# - The insurance fund is PER CURRENCY, never pooled or
#   socialized across currencies: each currency's fund
#   targets 5% of that currency's supply and is funded by
#   50% of that currency's mint/redeem fees plus 20% of its
#   stability fee. If a currency's fund is exhausted, the
#   shortfall is a pro-rata haircut for that currency's
#   holders only (draw() below).
# - Two accrual quantities, never one (reconciled 2026-12-17;
#   DECISIONS.md 21-22/34). FUNDING is the capped kinked curve
#   in funding_curve.py (300 bp to 80% bonded-HP utilisation,
#   1,200 bp hard cap at 100%, mint pausing past it), accrued
#   in this journal's funding_accrual shape by
#   economics_wiring.py on registry utilisation; the old 1-8%
#   stability band is superseded as a fee, and there is no 1%
#   floor under the curve. The GOVERNANCE rate below is the
#   legacy path this keeper was built with: rate_bps is an
#   explicit caller/governance input validated to [100, 800]
#   with default 300 and recorded per accrual, and 800 is a
#   replay forgery bound deliberately never widened to 1,200.
#   In the wired motor the legacy accrual after a funding
#   accrual is zero-elapsed and charges nothing; the standalone
#   composed keeper, which has no bonded registry, still
#   charges the explicit governance rate, which is not
#   utilisation funding and must not be quoted as it. Of the
#   fee actually paid at redeem, floor 20% goes to that
#   currency's fund and the remainder accrues per currency
#   as hp_claimable_sats, attributed to the hedge provider
#   when redeem() is given an hp_id (below), and claimable
#   out of accrual by claim_hp_fees below.
# - The other 50% of mint/redeem fees is allocated by the
#   council decision of 2026-12-16, revised the same day
#   (DECISIONS.md section 8), on the same split as the AMM
#   swap fee: 80% LP / 20% insurance fund / 0% protocol,
#   until the fund reaches its 5% target, when the split
#   is reopened. The
#   journal keeps recording that half as the unallocated
#   balance (the evidence format does not change);
#   unallocated_split_sats allocates the outstanding
#   balance, exact sum, via amm.split_fee_amount on the
#   cumulative credited half. The insurance slice (20%
#   plus rounding remainder) is claimable into the fund
#   itself by claim_unallocated_insurance below -- sats
#   on both sides and the fund is the recipient, so no
#   price, policy or caller authorization is invented
#   (the caller receives nothing, like the pool's
#   claim_insurance_fees). The LP slice (80%) is likewise
#   claimable out of accrual by claim_unallocated_lp
#   below, into the collective cumulative
#   unallocated_lp_paid_sats ledger -- and it is on fees
#   from flow that never used the pool, recorded as
#   decided, with the adversarial objection in section 7.
#   Individual attribution is decided (DECISIONS.md
#   section 13) and lives in composed.py, which knows the
#   pool shares this keeper deliberately does not: a
#   fee-per-share accumulator in sats credits each holder
#   at the mint/redeem event, and a holder claim (or the
#   collective claim, restricted there to the exact
#   pre-pool/out-of-pair bucket) moves exactly that
#   holder's or bucket's amount out of accrual through
#   the internal partial claim below. This keeper stays
#   pooled per currency: no individual LP is credited or
#   paid here, and its standalone claim_unallocated_lp
#   still moves the whole outstanding slice (the legacy
#   collective behaviour, valid where no composed
#   attribution restricts it).
#   AMM swap fees are NOT routed to the fund here; the pool
#   allocates its own insurance claim in amm.py and pays
#   it out in kind on claim_insurance_fees; that payout is
#   credited here in kind (credit_in_kind below, wired
#   atomically by composed.py claim_pool_insurance_fees),
#   in a per-currency cents ledger kept strictly separate
#   from this fund's sats balances. By the council
#   decision of 2026-12-16 (DECISIONS.md section 12) it
#   counts ZERO toward coverage and the 5% target and is
#   never converted into sats: it is the insured
#   currency's own token (wrong-way risk -- it loses
#   value exactly when the fund is needed), and every
#   conversion path either credits sats nobody paid in,
#   extracts them from vault collateral at a caller or
#   oracle price during a depeg, or burns supply no
#   vault owns. It is spent only in kind, in the same
#   currency (draw_in_kind below).
# - Protocol roll fee (DECISIONS.md section 5, decided
#   2026-12-15): 1 bp of the successor collateral per side,
#   paid by the user side, split floor-50% to that
#   currency's insurance fund and the remainder to the
#   keeper that executed the roll (keeper_claimable).
#   Charged at most once per 7 days per vault lineage and
#   at most 52 times in any rolling 365-day window
#   (now-365d, now] (2026-12-17 audit P4: the 7-day rule
#   alone allowed 53 charges in the first 365 days), so
#   early rolls inside the interval are free and the
#   annualised ceiling is a literal 52 bps of notional;
#   the floor is
#   0 sats (floor rounding, dust vaults pay nothing, no
#   minimum). It is NOT the would-be redeem+mint legs the
#   engine records (10+10 bps per roll would cost the
#   holder ~10.43%/yr at 52 rolls/yr), and it is not the
#   L1 roll transaction fee, which stays a separate
#   on-chain cost. Collection is from the user side's
#   roll excess first, then as an added user top-up; the
#   HP leg and the successor collateral are untouched.
#   The keeper remainder accrues per currency as
#   keeper_claimable_sats, attributed to the executing
#   keeper when roll() is given a keeper_id (below), and
#   is claimable out of accrual by claim_keeper_fees.
#
# Mechanics:
# - mint delegates to engine.mint; iff it applies, the
#   recorded mint_fee_sats is routed floor 50% to that
#   currency's fund and the remainder to unallocated, exact
#   conservation. A rejected booking routes nothing.
# - accrue(vault_id, now, rate_bps=300) charges stability
#   on an open vault for the elapsed seconds since its last
#   accrual checkpoint (initially the vault's created_at).
#   The exact fee collateral * rate_bps * elapsed /
#   (10000 * 365 * 86400) is accumulated per vault as an
#   exact rational: whole sats move to the payable and the
#   sub-satoshi remainder (numerator over
#   STABILITY_REMAINDER_DENOMINATOR, journaled on every
#   accrual and carried across rolls) stays for the next
#   accrual, so accrual cadence cannot change the fee and
#   splitting into dust vaults cannot floor it away
#   (2026-12-17 audit P2/G2; pre-fix hourly accrual floored
#   to 0 forever below ~292,000 sats at 3% APY). Only the
#   final sub-satoshi remainder at redeem/gap settlement
#   (< 1 sat once per vault lifetime) is uncollectible in
#   whole sats. The fee is on the user-side collateral
#   value at P0, matching the section 7 example (EUR 10,000
#   over 30 days at 3% is EUR 24.66). Accrual only increases
#   the vault's stability payable: the fund and the HP are
#   NOT credited until stability is actually paid, so the
#   fund is never credited uncollected stability.
# - redeem accrues to now first, then delegates to
#   engine.redeem; iff it applies, the redeem fee is routed
#   50/50 as at mint and the vault's payable is settled
#   from the redeem entry's user_net_sats: paid =
#   min(payable, user_net), split floor 20% to the fund and
#   the remainder HP-claimable (credited to hp_id's bucket
#   when redeem() is given one, below); unpaid = payable -
#   paid is
#   recorded as stability_unpaid -- never itself a
#   drawable obligation (DECISIONS.md section 19: it is
#   circular, 20% of it is due to the fund itself),
#   and user_net_after_stability = user_net - paid is
#   reported in the journal entry.
# - roll accrues the old vault to now, then delegates to
#   engine.roll; iff it applies, the payable carries to the
#   successor vault (continuation, the same choice the
#   engine makes for supply: no burn/reissue, and here no
#   stability settlement from the roll excess) and the
#   protocol roll fee above is charged and routed. The
#   successor accrues on its new collateral from its
#   created_at and inherits the lineage's last-charged
#   timestamp for the once-per-7-days ceiling.
# - gap_settle accrues to now first, then delegates to
#   engine.gap_settle (attested price strictly below the
#   class CET floor); iff it applies, the whole
#   collateral is already credited to the user side by
#   the engine (HP 0, supply burned, no redeem fee), the
#   stability payable is recorded unpaid whole (never
#   collected from the gap proceeds, which would deepen
#   the holder shortfall past the derived formula), and
#   the derived peg obligation is journaled:
#   owed = ceil(burned * 10^8 / p1), deductible =
#   floor(50 bps of owed) holder first loss, shortfall =
#   max(0, owed - total collateral - deductible). A
#   positive shortfall is a single-use obligation
#   referenced by the gap_settlement journal seq; a zero
#   shortfall creates none. This journaled event -- and
#   nothing else -- authorizes a draw (section 19).
# - credit_in_kind(currency, amount_cents) credits an
#   in-kind insurance payout (cents of that currency, e.g.
#   the pool's claim_insurance_fees payout) to that
#   currency's in-kind ledger: in_kind_cents (balance) and
#   in_kind_credited_cents (cumulative credited) rise by
#   exactly amount_cents, and no sats balance moves --
#   there is no conversion and no price is invented, so
#   the in-kind balance never counts toward fund_sats,
#   coverage_bps, the 5% target or any transition, and
#   draw() cannot spend it (draw_in_kind below spends it
#   only in the same currency; no conversion exists
#   (section 12), so credited == balance + drawn, by
#   construction). Only the hypothetical reporting-only
#   accessors in_kind_coverage_bps and
#   coverage_bps_including_in_kind show its face size
#   against supply; they gate nothing. The official
#   decided figures are decided_coverage_bps (sats
#   only, section 12), coverage_target_met and
#   coverage_shortfall_bps against the 500 bps target,
#   and in_kind_counted_cents, which is always 0.
#   Zero, negative, non-integer (bool included) amounts
#   and unknown currencies refuse whole, mutating and
#   journaling nothing. It records the act and invents
#   no source proof: a standalone credit is the caller's
#   assertion, while the
#   composed path ties every credit to the pool payout it
#   came from in the same journal slice (composed.py), so
#   a credit that does not equal its payout fails composed
#   replay even with every hash recomputed.
# - draw(obligation_ref) pays covered = min(that
#   currency's fund balance, the obligation's derived
#   shortfall) from that currency's fund only, into that
#   currency's holder-settlement escrow -- never to the
#   caller, a hedge provider or a keeper (section 19:
#   the event authorizes, not a person; the trigger is
#   permissionless and unpaid, and the caller supplies
#   ONLY the reference -- currency, amount and
#   destination are derived from the journal, never
#   asserted). Uncovered is recorded (the pro-rata
#   haircut amount, allocated reporting-only per
#   section 18) and is final: single-use, no second draw
#   when the fund recomposes. The per-currency draw count
#   is recorded and exposed, because Phase 4 pauses
#   scaling for a currency after any draw. A malformed
#   (bool included), unknown, future or reused reference
#   refuses whole, mutating and journaling nothing. The
#   old caller-asserted draw(currency, amount) API is
#   gone; its journal shape loads only as exact legacy
#   history before the monotone cutover (first gap
#   settlement or current-shape draw).
# - draw_in_kind(obligation_ref) pays in kind only after
#   the same obligation's sats draw, only on its
#   uncovered residual translated to cents at the
#   obligation's attested p1 (floor(uncovered * p1 /
#   10^8)): partial payment min(in-kind balance,
#   obligation cents) into the currency's
#   holder-settlement in-kind escrow, uncovered cents
#   recorded, single-shot (section 19). No sat is
#   credited and nothing converts, so section 12 stands;
#   no sats balance, coverage or the 5% target moves.
#   in_kind_drawn_cents rises by exactly the amount paid,
#   so credited == balance + drawn per currency. Before
#   the sats draw, on reuse, or on a malformed/unknown/
#   future reference it refuses whole. Legacy shape and
#   cutover as draw() above.
# - claim_unallocated_insurance(currency) moves exactly
#   the outstanding insurance slice of the unallocated
#   half into that currency's fund: claimable =
#   split(cumulative unallocated ever credited) insurance
#   minus cumulative already claimed, so a claim after
#   more mint/redeem fees pays only the increment and
#   the rounding remainder accrues to the fund exactly
#   as amm.split_fee_amount allocates it. unallocated
#   falls and fund_sats rises by the same sats (exact
#   conservation); the caller receives nothing. An
#   unknown currency or a zero claimable (no fees yet, or
#   a second claim with no new fees) refuses whole,
#   mutating and journaling nothing. The claim does not
#   check the 5% target: it only moves a slice already
#   allocated by the decided split, and reopening that
#   split at the target (section 8) is governance, not
#   something a claim decides (honest limits).
# - claim_unallocated_lp(currency) moves exactly the
#   outstanding LP slice of the unallocated half out of
#   accrual: claimable = split(cumulative unallocated
#   ever credited) lp minus cumulative already paid, so
#   a claim after more mint/redeem fees pays only the
#   increment. unallocated falls and
#   unallocated_lp_paid_sats (cumulative claimed) rises
#   by the same sats, exact conservation, and the
#   outstanding split keeps summing exactly to the
#   unallocated balance whichever of this claim and
#   claim_unallocated_insurance runs first. The caller
#   receives nothing and no amount argument exists, so
#   no partial claim exists (trigger, payee proof and
#   advisory cadence are section 17, gating nothing):
#   like claim_keeper_fees, the claim only moves sats
#   already allocated by the decided split (DECISIONS.md
#   section 8). An unknown currency or a zero claimable
#   (no fees yet -- including a dust half whose whole
#   split is the insurance remainder -- or a second
#   claim with no new fees) refuses whole, mutating and
#   journaling nothing. The accrual is pooled per
#   currency here and no individual LP is recorded
#   against mint/redeem flow in this keeper, so its paid
#   ledger is collective; the individual attribution of
#   DECISIONS.md section 13 is composed.py state, which
#   claims a holder's exact amount (or the restricted
#   collective bucket) through the internal partial
#   claim _claim_unallocated_lp_amount below: it
#   validates a strict-int amount with 0 < amount <=
#   claimable and journals the same
#   unallocated_lp_claim shape, so a legacy full-slice
#   claim (amount == claimable) and a partial holder
#   claim are the same entry kind, recomputed the same
#   way on replay. Who may trigger a claim, what proves
#   the payee and on what cadence are decided in
#   DECISIONS.md section 17 (permissionless, unpaid;
#   authentication binds identity to payout destination
#   on the rollup; advisory cadence judged in
#   composed.py, gating nothing; honest limits).
# - roll(..., keeper_id=None) optionally records the
#   executing keeper's identity in the roll_carry entry:
#   None (the default, and every pre-attribution journal
#   entry) is the unattributed bucket, a non-empty string
#   names that keeper, and anything else (bool, non-string,
#   empty or whitespace-only) refuses whole before any
#   accrual, booking or journaling; the string is recorded
#   exactly as given, never stripped or normalized. The
#   remainder is then credited to that (currency,
#   keeper_id) bucket as well as to the collective
#   keeper_claimable_sats, and replay derives both, so
#   the buckets plus unattributed sum exactly to the
#   collective credited/claimable/paid at all times. The
#   identity is a recorded caller assertion, not an
#   authenticated one (honest limits).
# - claim_keeper_fees(currency, keeper_id=None) moves
#   exactly one bucket's whole accrued roll-fee remainder
#   for that currency out of accrual: that bucket's
#   claimable falls to zero and its paid ledger (and the
#   collective keeper_paid_sats) rises by the same sats,
#   so credited == claimable + paid per bucket and per
#   currency, exact conservation. keeper_id=None claims
#   only the unattributed bucket -- the pre-attribution
#   behaviour, since legacy accrual is all unattributed
#   -- and there is deliberately no collective sweep: a
#   claim naming no keeper must not move an attributed
#   keeper's accrual into the collective paid ledger.
#   The caller receives nothing and no amount argument
#   exists, so no partial claim exists (trigger, payee
#   proof and advisory cadence are section 17, gating
#   nothing): like claim_unallocated_insurance, the
#   claim only moves sats already allocated by the
#   decided split (DECISIONS.md section 5). An unknown
#   currency, a malformed keeper_id or a zero bucket
#   claimable (no charged roll yet for that bucket, or a
#   second claim with no new roll fee) refuses whole,
#   mutating and journaling nothing. Who may trigger a
#   keeper's claim, what proves the keeper's identity
#   and on what cadence are decided in DECISIONS.md
#   section 17 (permissionless, unpaid; rollup
#   destination binding; advisory cadence judged in
#   composed.py, gating nothing; honest limits).
# - redeem(..., hp_id=None) optionally records the hedge
#   provider's identity in the redeem entry: None (the
#   default, and every pre-attribution journal entry) is
#   the unattributed bucket, a non-empty string names that
#   hedge provider, and anything else (bool, non-string,
#   empty or whitespace-only) refuses whole before any
#   accrual, booking or journaling; the string is recorded
#   exactly as given, never stripped or normalized. The
#   remainder is then credited to that (currency, hp_id)
#   bucket as well as to the collective
#   hp_claimable_sats, and replay derives both, so the
#   buckets plus unattributed sum exactly to the
#   collective credited/claimable/paid at all times. The
#   identity is a recorded caller assertion, not an
#   authenticated one (honest limits).
# - claim_hp_fees(currency, hp_id=None) moves exactly one
#   bucket's whole accrued hedge-provider remainder of
#   the paid stability fee for that currency out of
#   accrual: that bucket's claimable falls to zero and
#   its paid ledger (and the collective hp_paid_sats)
#   rises by the same sats, so credited == claimable +
#   paid per bucket and per currency, exact conservation.
#   hp_id=None claims only the unattributed bucket -- the
#   pre-attribution behaviour, since legacy accrual is
#   all unattributed -- and there is deliberately no
#   collective sweep: a claim naming no hedge provider
#   must not move an attributed hedge provider's accrual
#   into the collective paid ledger. The caller receives
#   nothing and no amount argument exists, so no partial
#   claim exists (section 17, gating nothing): like
#   claim_keeper_fees, the claim only moves sats already
#   allocated by the decided split (floor 20% fund /
#   remainder hedge provider, above). An unknown
#   currency, a malformed hp_id or a zero bucket
#   claimable (no stability settlement yet for that
#   bucket, or a second claim with no new settlement)
#   refuses whole, mutating and journaling nothing. Who
#   may trigger a hedge provider's claim, what proves
#   the hedge provider's identity and on what cadence
#   are decided in DECISIONS.md section 17
#   (permissionless, unpaid; rollup destination binding;
#   advisory cadence judged in composed.py, gating
#   nothing; honest limits).
# - Reporting is per currency: fund, in-kind balance,
#   cumulative in-kind credited and drawn (cents,
#   separate above),
#   unallocated (with its cumulative credited half, its
#   outstanding decided-split allocation, claimable and
#   cumulative claimed insurance slice, and claimable
#   and cumulative paid LP slice),
#   HP-claimable, cumulative HP-credited and cumulative
#   HP-paid sats,
#   keeper-claimable, cumulative keeper-credited and
#   cumulative keeper-paid sats,
#   draw count, cumulative drawn (covered) and
#   uncovered (recorded haircut) sats, cumulative
#   stability unpaid at redeem settlements,
#   target_cents (floor 5%
#   of engine supply) and coverage_bps (fund value as bps
#   of supply value; the 5% target is 500 bps).
#   coverage_bps takes price_cents as an explicit
#   reporting-only input: it never moves funds, and no
#   caller price exists in any transition -- transitions
#   are priced by booked rounds and recorded amounts only.
#   in_kind_coverage_bps (in-kind cents as bps of the
#   same currency's supply, cents against cents, so no
#   price) and coverage_bps_including_in_kind (the
#   hypothetical sum if in-kind counted at face) are
#   likewise reporting only and never used by any
#   transition, claim, draw or target gate: section 12
#   decided in-kind counts zero, so the official
#   decided_coverage_bps equals coverage_bps (sats
#   only), coverage_target_met / coverage_shortfall_bps
#   judge the 500 bps target on that figure alone, and
#   in_kind_counted_cents is always 0 however large the
#   segregated balance grows.
#   The cumulative credited accessors
#   (unallocated_credited_sats,
#   unallocated_insurance_claimed_sats, hp_credited_sats,
#   keeper_credited_sats) are likewise reporting only:
#   they expose the replay-derived totals so conservation
#   (credited == claimable + paid, and for the
#   unallocated half credited == balance + insurance
#   claimed + LP paid) is externally auditable without
#   reading the raw balances dict; no transition, claim,
#   draw or gate uses them. The shortfall-history
#   The per-keeper accessors (keeper_credited_sats_for,
#   keeper_claimable_sats_for, keeper_paid_sats_for, with
#   keeper_id=None reading the unattributed bucket, and
#   keeper_ids listing the attributed keepers a currency
#   knows) are likewise reporting only: they expose the
#   replay-derived buckets so the identity (buckets plus
#   unattributed == collective credited/claimable/paid)
#   is externally auditable; an attributed keeper the
#   currency has never credited raises, like
#   payable_sats on an untracked vault, rather than
#   reading a typo as zero. The per-hedge-provider
#   accessors (hp_credited_sats_for,
#   hp_claimable_sats_for, hp_paid_sats_for, with
#   hp_id=None reading the unattributed bucket, and
#   hp_ids listing the attributed hedge providers a
#   currency knows) are likewise reporting only, with
#   the same bucket identity and
#   unknown-hedge-provider rule. The shortfall-history
#   accessors (drawn_sats, uncovered_sats,
#   stability_unpaid_sats) are likewise reporting only:
#   they expose the cumulative covered and uncovered
#   parts of draw() shortfalls (drawn + uncovered == the
#   sum of all draw() shortfalls) and the cumulative
#   stability unpaid at redeem/gap settlements (never a
#   drawable obligation, section 19), so the fund's
#   shortfall history is externally auditable the same
#   way; no transition, claim, draw or gate uses them.
#   The holder-settlement escrow accessors and
#   obligation(s) likewise expose the section 19 derived
#   state reporting-only. The per-holder pro-rata allocation of
#   one draw's uncovered amount is decided (DECISIONS.md
#   section 18) and computed reporting-only by
#   haircut_allocation_sats / allocate_haircut_sats
#   below: largest-remainder exact-sum over the
#   event-time holder snapshot, ties by larger balance
#   then a draw_seq-seeded hash, mutating and journaling
#   nothing and debiting nobody.
#
# Pre-checks run BEFORE accruing or booking, mirroring
# engine.py/autoroll.py, so a caller error leaves keeper
# state unchanged: unknown or non-open tracked vault, rate
# outside [100, 800], now before the accrual checkpoint,
# non-boolean stress/breaker readings, a malformed
# keeper_id on roll/claim, a malformed hp_id on
# redeem/claim, a round that is not
# strict JSON, a settlement price outside the class
# CET grid of P0 on redeem/roll (at or above the
# floor on gap_settle), and for roll a successor id that is
# not fresh, a stray successor pin, a roll that is not due
# or a reopening collateral of zero all raise (InsuranceError
# here, EngineError propagated from the engine) with nothing
# accrued, booked or journaled. What the booking rule itself
# judges -- tier, breaker, pause, replay, single-use -- is
# left to the booking: a booking rejection on
# redeem/roll/gap_settle leaves the accrual checkpoint
# standing (time did pass and the payable did grow) but
# routes, settles, carries and obligates nothing; a
# rejected mint routes nothing.
#
# The journal is self-contained evidence like the engine's:
# every fee routing, accrual, settlement, carry, draw,
# unallocated-insurance claim, unallocated-LP claim,
# keeper-fee claim and HP-fee claim is
# hash-chained with its amounts, balances after, and the
# engine journal seq it consumed. from_dict loads the engine
# strictly (its loader re-judges every booking and
# recomputes every amount), replays this journal recomputing
# every split, accrual, settlement, carry, draw and claims
# from the consumed engine entries and the keeper state at that
# point, and requires every applied engine mint, redeem and
# roll entry to be consumed exactly once, in engine order --
# a mint/redeem/roll made by bypassing the keeper, a forged
# amount, rate or balance fails to load even with both hash
# chains recomputed.
#
# Honest limits. Emulation in one process: the fund is
# ledger numbers, not the separate DLC vault section 7
# describes -- that custody is Phase 2 deployment, and
# booking remains keeper policy, not an L1 lock. Stability
# payable settles only at redeem, carries at roll and is
# recorded unpaid whole at gap settlement; there is no
# periodic collection, and an unpaid shortfall is
# recorded, not collected from anyone. The stability-rate
# algorithm is unspecified (rate is a recorded governance
# input; HP liquidity is not modelled). Draw
# authorization is decided (section 19: the journaled
# gap event authorizes, permissionless unpaid trigger,
# reference only, escrow destination), with honest
# limits: a false oracle print below the floor fabricates
# an obligation (residual threshold-oracle risk), the
# escrow is a ledger, not per-holder payment (section 18
# allocation stays reporting-only over an unverifiable
# snapshot), BTC correlation makes simultaneous
# obligations across currencies likely exactly when the
# fund is needed, and obligations outside the gap
# shortfall enum have no draw path by design. Holder
# balances are not modelled
# here, so the per-holder pro-rata haircut allocation
# (section 18) is computed reporting-only from a
# caller-supplied event-time snapshot the prototype cannot
# verify or hash-commit -- a forged snapshot would
# redistribute the whole haircut, so the figure is never
# debited on; only the uncovered total is recorded. The
# in-kind ledger can be
#   credited and drawn in the same currency only: by
#   section 12 there is no conversion to sats and it
#   counts zero toward coverage/target, so in-kind cents
#   sit segregated per currency until spent in kind --
#   they may sit idle or evaporate in a depeg, accepted
#   because they were never counted as coverage; the
#   hypothetical reporting accessors above only show
#   their face size. Reopening needs sats actually
#   received (a real sale settled before any credit) or
#   a proved pro-rata vault-debt extinction on burn,
#   neither of which exists here. Of the unallocated 50% of
# mint/redeem fees, allocated 80/20/0 by DECISIONS.md
# section 8, the insurance slice is paid out into the
# fund itself (above) and the LP slice is claimable out
# of accrual (claim_unallocated_lp above) into the
# collective unallocated_lp_paid_sats ledger; the
# accrual is pooled per currency in this keeper, which
# records no individual LP against mint/redeem flow --
# individual attribution is composed.py state
# (DECISIONS.md section 13: fee-per-share in sats at
# the mint/redeem event, holder claims through the
# internal partial claim below, the collective claim
# restricted there to the exact pre-pool/out-of-pair
# bucket), and paying a holder still only moves
# claimable to that holder's paid ledger there: the
# caller receives no sats, the holder identity is a
# caller assertion here, and real sats transfer awaits
# the rollup destination binding of section 17, which
# decides these claims' trigger, payee proof and
# cadence: permissionless and unpaid, authentication
# binding identity to payout destination on the rollup
# (an unbound or unattributed bucket has no payee and
# is never the triggerer's), due advisedly at 100,000
# sats claimable or a 365-day-old holder accrual (the
# unallocated-insurance slice piggybacking unpaid on
# the re-centring keeper at the 30-day rule, its sats
# counting toward coverage once claimed), judged in
# composed.py and gating nothing -- this prototype
# cannot enforce the binding, so the claims are ledger
# moves, not payment. The protocol slice is 0% decided
# with no mechanism. The claims do not gate on the 5%
# target: the split reopens at the target per section
# 8, and that reopening is governance; the claims only
# move slices already allocated. The
# keeper roll-fee remainder is claimable out of accrual
# (claim_keeper_fees above) into the collective
# keeper_paid_sats ledger and, when roll() records a
# keeper_id, into that keeper's own paid bucket, but the
# identity is an unauthenticated caller assertion here
# -- nothing here proves the named keeper executed the
# roll, rolls recorded without an identity stay in the
# unattributed bucket claimable only as such, and
# section 17 decides the trigger (permissionless,
# unpaid), the rollup destination binding that proves
# the payee, and the advisory cadence (100,000 sats or
# 30 days, judged in composed.py, gating nothing); the
# caller receives nothing. The
# hedge-provider stability-fee remainder is likewise
# claimable out of accrual (claim_hp_fees above) into
# the collective hp_paid_sats ledger and, when redeem()
# records an hp_id, into that hedge provider's own paid
# bucket, but the identity is an unauthenticated caller
# assertion here -- nothing here proves the named hedge
# provider hedged the vault, settlements recorded
# without an identity stay in the unattributed bucket
# claimable only as such, and section 17 decides the
# trigger, payee proof and cadence on the same terms as
# the keeper claim above; the caller receives nothing.
# The unallocated-LP attribution
# above stays pooled in this keeper; the individual
# accumulator is composed.py state (section 13).
# In-kind conversion/counting is
# decided (section 12: zero counted, no conversion);
# draw_in_kind authorization is section 19 (residual
# after the sats draw, at the obligation's attested p1,
# partial into escrow, single-shot).
# Composition with the auto-roll keeper and the swap router
# exists only through composed.py, which shares one engine
# between them, routes every auto-roll through this keeper's
# roll() so the payable accrues and carries instead of
# stranding, and routes every router backstop leg through
# this keeper's redeem()/mint() so both fees route, the
# payable settles from the redeem proceeds (the backstop
# quote is fundable only net of that settlement) and the
# output vault is tracked open; the AMM swap fee stays in
# the pool, never routed here. There is no unwatch-style
# removal. Minting/redeeming/rolling a tracked vault by
# bypassing the keeper strands its payable (the next keeper
# call raises, and the state no longer loads). Signet/test
# design only: no mainnet, no token, no real funds.

import copy
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "oracle"))

import amm  # noqa: E402
import engine  # noqa: E402
import funding_curve  # noqa: E402
import lifecycle  # noqa: E402
import mining_fee_pass_through  # noqa: E402

INSURANCE_VERSION = 2
INSURANCE_KIND = "sfd_insurance"
GENESIS_PREV_HASH = "0" * 64
_ENTRY_DOMAIN = b"sfd-insurance-v1\n"

# Whitepaper sections 7/8 parameters.
FUND_TARGET_BPS = 500            # 5% of that currency's supply
# DECISIONS.md section 12: in-kind cents (the insured
# currency's own token) count zero toward coverage and
# the target, and no in-kind-to-sats conversion exists.
IN_KIND_COUNTED_PERCENT = 0
FEE_FUND_PERCENT = 50            # 50% of mint/redeem fees
STABILITY_FUND_PERCENT = 20      # 20% of the stability fee
# The legacy GOVERNANCE accrual bound (header), not the funding
# curve in funding_curve.py; names kept for journal compatibility.
STABILITY_MIN_BPS = 100          # governance floor, 1% APY
STABILITY_MAX_BPS = 800          # governance forgery bound, 8% APY
STABILITY_DEFAULT_BPS = 300      # governance default, 3% APY
# DECISIONS.md section 5 (protocol roll fee).
ROLL_FEE_BPS = 1                 # 0.01% of successor collateral
ROLL_FEE_FUND_PERCENT = 50       # remainder: executing keeper
ROLL_FEE_MIN_INTERVAL_SECONDS = 604_800  # at most 1 charge / 7d
ROLL_FEE_MAX_CHARGES_PER_YEAR = 52  # rolling 365d window cap
SECONDS_PER_YEAR = 365 * 86_400
# Exact sub-satoshi stability remainder denominator: the
# remainder numerator is kept in [0, denominator), so the
# carried fraction is remainder_num / denominator sats.
STABILITY_REMAINDER_DENOMINATOR = 10_000 * SECONDS_PER_YEAR
# DECISIONS.md section 19: holder first-loss deductible on
# a gap-settlement peg shortfall, 50 bps of the sats owed
# at the attested settlement price (floor-rounded).
GAP_DEDUCTIBLE_BPS = 50

_MINT_FEE_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                    "currency", "engine_journal_seq",
                    "booking_seq", "fee_sats", "fund_sats",
                    "unallocated_sats", "fund_balance_after",
                    "unallocated_balance_after",
                    "collateral_sats_per_side", "created_at",
                    "entry_hash"}
_ACCRUAL_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                   "currency", "rate_bps", "checkpoint_before",
                   "checkpoint_after", "elapsed_seconds",
                   "collateral_sats_per_side", "amount_sats",
                   "payable_after_sats",
                   "payable_remainder_before_num",
                   "payable_remainder_after_num", "entry_hash"}
# Pre-accumulator accrual entries carry no remainder and
# floored each interval independently; only that exact
# legacy shape loads without it (remainder restarts at 0).
_LEGACY_ACCRUAL_FIELDS = _ACCRUAL_FIELDS - {
    "payable_remainder_before_num",
    "payable_remainder_after_num"}
_REDEEM_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                  "currency", "engine_journal_seq",
                  "booking_seq", "fee_sats",
                  "fund_from_fee_sats", "unallocated_sats",
                  "user_net_sats", "payable_before_sats",
                  "stability_paid_sats",
                  "fund_from_stability_sats",
                  "hp_claimable_sats", "stability_unpaid_sats",
                  "user_net_after_stability_sats",
                  "fund_balance_after",
                  "unallocated_balance_after",
                  "hp_claimable_balance_after", "hp_id",
                  "hp_claimable_for_balance_after",
                  "entry_hash"}
_ROLL_CARRY_FIELDS = {"seq", "prev_hash", "kind", "vault_id",
                      "successor_vault_id", "currency",
                      "engine_journal_seq", "booking_seq",
                      "payable_carried_sats",
                      "new_collateral_sats_per_side",
                      "roll_fee_bps", "roll_fee_sats",
                      "roll_fee_fund_sats",
                      "roll_fee_keeper_sats",
                      "user_excess_after_roll_fee_sats",
                      "user_top_up_after_roll_fee_sats",
                      "fund_balance_after",
                      "keeper_claimable_balance_after",
                      "keeper_id",
                      "keeper_claimable_for_balance_after",
                      "payable_remainder_carried_num",
                      "roll_fee_charge_times_after",
                      "checkpoint_after", "entry_hash"}
# Section 19 draw shapes. The current shape names only the
# obligation reference (the gap_settlement journal seq);
# currency, shortfall, covered and uncovered are derived
# from the journal, and covered sats land in the currency's
# holder-settlement escrow, never with the caller. The
# legacy shape (caller-asserted shortfall, no reference)
# loads only as exact pre-section-19 history, and only
# before the monotone cutover (first gap settlement or
# current-shape draw); the live asserted-amount API is gone.
_DRAW_FIELDS = {"seq", "prev_hash", "kind", "currency",
                "obligation_ref", "shortfall_sats",
                "covered_sats", "uncovered_sats",
                "fund_balance_after",
                "escrow_balance_after", "draws_after",
                "entry_hash"}
_LEGACY_DRAW_FIELDS = {"seq", "prev_hash", "kind", "currency",
                       "shortfall_sats", "covered_sats",
                       "uncovered_sats",
                       "fund_balance_after", "draws_after",
                       "entry_hash"}
_GAP_SETTLEMENT_FIELDS = {
    "seq", "prev_hash", "kind", "vault_id", "currency",
    "engine_journal_seq", "booking_seq", "p0_cents",
    "p1_cents", "burned_cents", "total_collateral_sats",
    "user_sats", "hp_sats", "payable_before_sats",
    "stability_unpaid_sats", "owed_sats",
    "deductible_sats", "shortfall_sats", "obligation_ref",
    "entry_hash"}
_IN_KIND_CREDIT_FIELDS = {"seq", "prev_hash", "kind",
                          "currency", "amount_cents",
                          "in_kind_balance_after",
                          "in_kind_credited_after",
                          "entry_hash"}
# Section 19 in-kind draw: only after the same obligation's
# sats draw, only on its uncovered residual translated to
# cents at the obligation's attested p1, partial payment
# min(balance, obligation), single-shot, into the currency's
# holder-settlement in-kind escrow. Legacy shape as _DRAW.
_IN_KIND_DRAW_FIELDS = {"seq", "prev_hash", "kind",
                        "currency", "obligation_ref",
                        "obligation_cents", "amount_cents",
                        "uncovered_cents",
                        "in_kind_balance_after",
                        "in_kind_drawn_after",
                        "escrow_in_kind_balance_after",
                        "entry_hash"}
_LEGACY_IN_KIND_DRAW_FIELDS = {"seq", "prev_hash", "kind",
                               "currency", "amount_cents",
                               "in_kind_balance_after",
                               "in_kind_drawn_after",
                               "entry_hash"}
_UNALLOCATED_INSURANCE_CLAIM_FIELDS = {
    "seq", "prev_hash", "kind", "currency", "amount_sats",
    "insurance_allocation_sats", "unallocated_balance_after",
    "fund_balance_after", "entry_hash"}
_UNALLOCATED_LP_CLAIM_FIELDS = {
    "seq", "prev_hash", "kind", "currency", "amount_sats",
    "lp_allocation_sats", "unallocated_balance_after",
    "lp_paid_after", "entry_hash"}
_KEEPER_FEE_CLAIM_FIELDS = {
    "seq", "prev_hash", "kind", "currency", "amount_sats",
    "keeper_claimable_balance_after", "keeper_paid_after",
    "keeper_id", "keeper_paid_for_after", "entry_hash"}
# Pre-attribution roll_carry / keeper_fee_claim entries
# carry no keeper identity (their remainder is the
# unattributed bucket); only that exact legacy shape
# loads without it, unchanged.
_KEEPER_IDENTITY_FIELDS = {
    "roll_carry": {"keeper_id",
                   "keeper_claimable_for_balance_after"},
    "keeper_fee_claim": {"keeper_id",
                         "keeper_paid_for_after"}}
_HP_FEE_CLAIM_FIELDS = {
    "seq", "prev_hash", "kind", "currency", "amount_sats",
    "hp_claimable_balance_after", "hp_paid_after",
    "hp_id", "hp_paid_for_after", "entry_hash"}
# Pre-attribution redeem / hp_fee_claim entries carry no
# hedge-provider identity (their remainder is the
# unattributed bucket); only that exact legacy shape
# loads without it, unchanged.
_HP_IDENTITY_FIELDS = {
    "redeem": {"hp_id", "hp_claimable_for_balance_after"},
    "hp_fee_claim": {"hp_id", "hp_paid_for_after"}}

# B10 wired economics (DECISIONS.md 21/22/25/32). Funding has its
# OWN accrual shape: replay recomputes utilisation from the
# journaled reserved/capacity cents and the rate from the decided
# capped kink, so the governance 800 bp forgery bound above is
# never widened. Whether reserved/capacity were the bonded
# registry's real state is cross-checked by economics_wiring.py
# replay, which owns the registry; this journal alone authenticates
# arithmetic, not capacity, and says so.
# Classes (section 21): settlement/gap pre-checks read the
# engine state's pinned class, a funding accrual in the other
# class refuses, and every charge base is C, the user side /
# notional (funding, stability, roll fee, M8 mint base; M8
# redeem is burned face at TWAP, the mining surcharge is a
# transaction shape) -- nothing assumes equal sides. The gap
# obligation already reads the engine entry's total_sats, so a
# 1.5x vault's 3C is what the holder is credited against.
_FUNDING_ACCRUAL_FIELDS = _ACCRUAL_FIELDS | {
    "leverage_class", "reserved_cents", "capacity_cents",
    "utilisation_bps"}
_FUNDING_SETTLEMENT_FIELDS = {
    "seq", "prev_hash", "kind", "vault_id", "currency",
    "holder_pays_sats", "fund_sats", "hp_claimable_sats", "hp_id",
    "fund_balance_after", "hp_claimable_balance_after",
    "hp_claimable_for_balance_after", "payable_after_sats",
    "entry_hash"}
_DIVERGENCE_FEE_FIELDS = {
    "seq", "prev_hash", "kind", "vault_id", "currency",
    "engine_journal_seq", "booking_seq", "transition",
    "twap_cents", "spot_cents", "divergence_bps", "fee_bps",
    "base_sats", "holder_pays_sats", "fund_balance_after",
    "entry_hash"}
_MINING_SURCHARGE_FIELDS = {
    "seq", "prev_hash", "kind", "vault_id", "currency",
    "engine_journal_seq", "booking_seq", "shape", "vsize_vb",
    "actual_fee_rate_sat_vb", "cap_fee_rate_sat_vb",
    "miner_fee_sats", "holder_reimburses_hp_sats",
    "hp_bears_above_cap_sats", "hp_id",
    "hp_claimable_balance_after", "hp_claimable_for_balance_after",
    "entry_hash"}
_FIELD_SETS = {"mint_fee": _MINT_FEE_FIELDS,
               "accrual": _ACCRUAL_FIELDS,
               "redeem": _REDEEM_FIELDS,
               "roll_carry": _ROLL_CARRY_FIELDS,
               "draw": _DRAW_FIELDS,
               "in_kind_credit": _IN_KIND_CREDIT_FIELDS,
               "in_kind_draw": _IN_KIND_DRAW_FIELDS,
               "unallocated_insurance_claim":
                   _UNALLOCATED_INSURANCE_CLAIM_FIELDS,
               "unallocated_lp_claim":
                   _UNALLOCATED_LP_CLAIM_FIELDS,
               "keeper_fee_claim": _KEEPER_FEE_CLAIM_FIELDS,
               "hp_fee_claim": _HP_FEE_CLAIM_FIELDS,
               "gap_settlement": _GAP_SETTLEMENT_FIELDS,
               "funding_accrual": _FUNDING_ACCRUAL_FIELDS,
               "funding_settlement": _FUNDING_SETTLEMENT_FIELDS,
               "divergence_fee": _DIVERGENCE_FEE_FIELDS,
               "mining_surcharge": _MINING_SURCHARGE_FIELDS}
_IDENTITY_FIELDS = {**_KEEPER_IDENTITY_FIELDS,
                    **_HP_IDENTITY_FIELDS}
_FIELDS = {kind: (fields, fields - _IDENTITY_FIELDS[kind])
           if kind in _IDENTITY_FIELDS else (fields,)
           for kind, fields in _FIELD_SETS.items()}
_FIELDS["accrual"] = (_ACCRUAL_FIELDS, _LEGACY_ACCRUAL_FIELDS)
# roll_carry: current shape, pre-accumulator shape (keeper
# identity but no remainder/history), and the original
# pre-attribution shape.
_FIELDS["roll_carry"] = (
    _ROLL_CARRY_FIELDS,
    _ROLL_CARRY_FIELDS - {"payable_remainder_carried_num",
                          "roll_fee_charge_times_after"},
    _ROLL_CARRY_FIELDS - {"payable_remainder_carried_num",
                          "roll_fee_charge_times_after",
                          "keeper_id",
                          "keeper_claimable_for_balance_after"})
_FIELDS["draw"] = (_DRAW_FIELDS, _LEGACY_DRAW_FIELDS)
_FIELDS["in_kind_draw"] = (_IN_KIND_DRAW_FIELDS,
                           _LEGACY_IN_KIND_DRAW_FIELDS)
# Keeper kind -> engine journal kind it must consume.
_CONSUMES = {"mint_fee": "mint", "redeem": "redeem",
             "gap_settlement": "gap_settlement",
             "roll_carry": "roll"}


class InsuranceError(Exception):
    """Caller error or unloadable keeper state (never a
    booking verdict: a well-formed attempt the booking rule
    refuses is returned as a rejected InsuranceResult, and
    engine caller errors propagate as engine.EngineError)."""


@dataclass(frozen=True)
class InsuranceResult:
    """Outcome of one attempted mint/redeem/roll."""

    applied: bool
    failures: tuple
    booking_seq: int
    engine_journal_seq: int | None  # None when not applied
    journal_seq: int | None         # keeper seq, None if rejected
    entry: dict | None              # keeper entry when applied
    engine_entry: dict | None       # engine entry when applied


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


def _entry_hash(entry):
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return hashlib.sha256(_ENTRY_DOMAIN + _canonical(body)).hexdigest()


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def roll_fee_sats(new_collateral_sats_per_side,
                  last_charged_at, now, charge_history=()):
    """Protocol roll fee for one roll (DECISIONS.md sec. 5).

    1 bp of the successor collateral, floor-rounded (floor
    0 sats), 0 when this lineage was already charged
    inside the last 7 days, and 0 when it already has 52
    charges in the rolling window (now-365d, now] -- the
    literal 52 bps/year ceiling (audit P4: weekly charges
    at t=0..364d would otherwise be 53 in the first year;
    the charge at t=365d is allowed again as t=0 leaves
    the window). charge_history is the lineage's recorded
    charge timestamps. Pure function of recorded inputs so
    journal replay recomputes it exactly."""
    if last_charged_at is not None \
            and now - last_charged_at \
            < ROLL_FEE_MIN_INTERVAL_SECONDS:
        return 0
    in_window = sum(1 for t in charge_history
                    if now - SECONDS_PER_YEAR < t <= now)
    if in_window >= ROLL_FEE_MAX_CHARGES_PER_YEAR:
        return 0
    return (new_collateral_sats_per_side * ROLL_FEE_BPS
            // 10_000)


def stability_accrual(collateral_sats_per_side, rate_bps,
                      elapsed_seconds, remainder_num=0):
    """(whole_sats, remainder_num_after) for one accrual
    interval with the exact sub-satoshi accumulator
    (header): the exact fee plus the carried remainder,
    floored to whole sats, the new remainder kept exact.
    Splitting an interval at any cadence therefore sums
    to the single-interval result exactly."""
    total = (collateral_sats_per_side * rate_bps
             * elapsed_seconds + remainder_num)
    return (total // STABILITY_REMAINDER_DENOMINATOR,
            total % STABILITY_REMAINDER_DENOMINATOR)


def stability_fee_sats(collateral_sats_per_side, rate_bps,
                       elapsed_seconds):
    """Whole sats of one interval from a zero remainder;
    the keeper itself accrues through stability_accrual
    so no sub-satoshi fraction is ever floored away."""
    return stability_accrual(
        collateral_sats_per_side, rate_bps, elapsed_seconds)[0]


def gap_obligation_sats(burned_cents, p1_cents,
                        total_collateral_sats):
    """Derived peg-shortfall obligation of one journaled gap
    settlement (DECISIONS.md section 19). Pure function of
    journaled inputs so replay recomputes it exactly:

    owed_sats = ceil(burned_cents * 10^8 / p1_cents) -- the
    sats the burned face is worth at the attested p1,
    ceiling so the holder is never short a fraction;
    deductible_sats = floor(GAP_DEDUCTIBLE_BPS * owed_sats
    / 10_000) -- the 50 bps holder first loss, floor so it
    never exceeds 50 bps of what is owed;
    shortfall_sats = max(0, owed - total_collateral -
    deductible) -- what the whole collateral credited to
    the user side still leaves unpaid after first loss.

    Returns (owed_sats, deductible_sats, shortfall_sats).
    Malformed inputs (non-strict-int, bool included,
    non-positive burned/p1, negative collateral) raise
    InsuranceError."""
    if not _is_int(burned_cents) or burned_cents <= 0 \
            or not _is_int(p1_cents) or p1_cents <= 0 \
            or not _is_int(total_collateral_sats) \
            or total_collateral_sats < 0:
        raise InsuranceError(
            "gap obligation inputs are not a positive burned "
            "face, a positive attested price and a "
            "non-negative collateral total")
    owed = -(-burned_cents * lifecycle.SATS_PER_BTC
             // p1_cents)
    deductible = owed * GAP_DEDUCTIBLE_BPS // 10_000
    shortfall = max(0, owed - total_collateral_sats
                    - deductible)
    return owed, deductible, shortfall


def allocate_haircut_sats(uncovered_sats, holder_balances_cents,
                          supply_at_draw_cents, draw_seq):
    """Per-holder pro-rata allocation of one draw's uncovered
    (haircut) sats (DECISIONS.md section 18). Reporting only:
    no balance moves, nothing is journaled, nobody is debited
    -- holders hold cents, not sats, so any future enforcement
    would be redemption scaling, never a debit on this figure
    (and never double-counted with it).

    Largest-remainder exact-sum allocation: each holder's
    floor is uncovered * balance // supply, and the residual
    (0 <= residual < holder count) goes one sat each to the
    largest exact remainders (uncovered * balance mod supply,
    common denominator), so the allocations sum to exactly
    uncovered_sats and every holder is within < 1 sat of the
    exact pro-rata share. Floor alone would leave the residual
    unallocated (500 sats over 100,000 holders floors to 0
    allocated, and splitting escapes it); ceiling would
    over-allocate by up to holder_count - 1 (200x on that
    example), regressive on dust. No minimum and no exemption
    for tiny holders (a cliff would invite splitting).

    Ties break by larger snapshot balance, then by ascending
    SHA256 hex of f"{draw_seq}\\0{holder_id}" -- deterministic
    and insertion-order independent, so no holder class is
    systematically favored across draws.

    holder_balances_cents is the snapshot of balances at the
    shortfall/draw event (event time, not computation time:
    a later snapshot would trade the loss to uninformed buyers
    and reward exiting first), and supply_at_draw_cents is the
    supply as at that draw, caller-supplied because supply may
    have moved since; the snapshot must sum to it exactly and
    is never rescaled. Production must hash-commit the
    snapshot at the draw; this prototype cannot enforce that,
    and a forged snapshot redistributes the whole haircut --
    which is exactly why this figure must never be debited on.
    uncovered_sats is this one draw's uncovered amount, never
    the cumulative total (allocating cumulative against one
    snapshot would retro-assign past haircuts to today's
    holders); the keeper method enforces that bound.

    Malformed input refuses whole, mutating nothing: amounts
    and draw_seq strict ints (bool refused), uncovered >= 0,
    supply >= 0, draw_seq >= 0; the snapshot a dict whose keys
    are non-empty, non-whitespace strings recorded exactly as
    given (None refused) and whose values are strict ints
    > 0 (zero refused -- a zero-balance holder is not in the
    snapshot); an empty snapshot refused when uncovered > 0.
    Uncovered 0 with a valid snapshot returns all zeros;
    uncovered 0, empty snapshot and supply 0 returns {}.
    Returns a fresh dict sorted by holder id; the caller's
    snapshot is never mutated."""
    if not _is_int(uncovered_sats) or uncovered_sats < 0:
        raise InsuranceError(
            "uncovered_sats is not a non-negative integer; "
            "refusing the haircut allocation whole")
    if not _is_int(supply_at_draw_cents) \
            or supply_at_draw_cents < 0:
        raise InsuranceError(
            "supply_at_draw_cents is not a non-negative "
            "integer; refusing the haircut allocation whole")
    if not _is_int(draw_seq) or draw_seq < 0:
        raise InsuranceError(
            "draw_seq is not a non-negative integer; "
            "refusing the haircut allocation whole")
    if not isinstance(holder_balances_cents, dict):
        raise InsuranceError(
            "holder_balances_cents is not a dict snapshot; "
            "refusing the haircut allocation whole")
    for holder_id, balance in holder_balances_cents.items():
        if not isinstance(holder_id, str) \
                or not holder_id.strip():
            raise InsuranceError(
                f"holder id {holder_id!r} is not a non-empty, "
                "non-whitespace string; refusing the haircut "
                "allocation whole")
        if not _is_int(balance) or balance <= 0:
            raise InsuranceError(
                f"snapshot balance for {holder_id!r} is not "
                "a positive integer; refusing the haircut "
                "allocation whole")
    if not holder_balances_cents and uncovered_sats > 0:
        raise InsuranceError(
            "empty holder snapshot with uncovered sats > 0; "
            "refusing the haircut allocation whole")
    if sum(holder_balances_cents.values()) \
            != supply_at_draw_cents:
        raise InsuranceError(
            "holder snapshot does not sum to "
            "supply_at_draw_cents exactly; refusing the "
            "haircut allocation whole, never rescaling")
    if uncovered_sats == 0:
        return {holder_id: 0 for holder_id
                in sorted(holder_balances_cents)}
    supply = supply_at_draw_cents
    allocation = {}
    remainders = {}
    for holder_id, balance in holder_balances_cents.items():
        exact_numerator = uncovered_sats * balance
        allocation[holder_id] = exact_numerator // supply
        remainders[holder_id] = exact_numerator % supply
    residual = uncovered_sats - sum(allocation.values())
    ranked = sorted(
        holder_balances_cents,
        key=lambda holder_id: (
            -remainders[holder_id],
            -holder_balances_cents[holder_id],
            hashlib.sha256(
                f"{draw_seq}\0{holder_id}".encode()
            ).hexdigest()))
    for holder_id in ranked[:residual]:
        allocation[holder_id] += 1
    return {holder_id: allocation[holder_id]
            for holder_id in sorted(allocation)}


class InsuranceKeeper:
    """Per-currency insurance fund + stability fee over one
    engine (see header). Takes ownership of the engine: open
    vaults through keeper.engine, then mint/redeem/roll
    through here so every fee is routed as it is charged."""

    def __init__(self, eng):
        if not isinstance(eng, engine.Engine):
            raise InsuranceError("eng is not an Engine")
        self._engine = eng
        self._journal = []
        # vault_id -> tracked state (currency, collateral,
        # checkpoint, payable, status). A vault enters the
        # table when its mint is routed here, and its roll
        # successor when the carry is recorded.
        self._vaults = {}
        # currency -> balances. Both currencies exist from
        # the start so reporting never invents a fund lazily.
        self._balances = {
            currency: {"fund_sats": 0, "unallocated_sats": 0,
                       "hp_claimable_sats": 0,
                       "hp_credited_sats": 0,
                       "hp_paid_sats": 0,
                       "keeper_claimable_sats": 0,
                       "keeper_credited_sats": 0,
                       "keeper_paid_sats": 0, "draws": 0,
                       "drawn_sats": 0, "uncovered_sats": 0,
                       "stability_unpaid_sats": 0,
                       "in_kind_cents": 0,
                       "in_kind_credited_cents": 0,
                       "in_kind_drawn_cents": 0,
                       "unallocated_credited_sats": 0,
                       "unallocated_insurance_claimed_sats": 0,
                       "unallocated_lp_paid_sats": 0,
                       "holder_settlement_escrow_sats": 0,
                       "holder_settlement_escrow_cents": 0}
            for currency in lifecycle.CURRENCIES}
        # currency -> keeper_id (None = unattributed) ->
        # {credited, claimable, paid} roll-fee remainder
        # buckets, derived by the same replay as the
        # collective keeper_* balances above: the buckets
        # plus unattributed sum exactly to those collective
        # totals (header). The unattributed bucket exists
        # from the start, like the balances.
        self._keeper_ledgers = {
            currency: {None: {"credited_sats": 0,
                              "claimable_sats": 0,
                              "paid_sats": 0}}
            for currency in lifecycle.CURRENCIES}
        # currency -> hp_id (None = unattributed) ->
        # {credited, claimable, paid} stability-fee
        # remainder buckets, derived by the same replay as
        # the collective hp_* balances above: the buckets
        # plus unattributed sum exactly to those collective
        # totals (header). The unattributed bucket exists
        # from the start, like the balances.
        self._hp_ledgers = {
            currency: {None: {"credited_sats": 0,
                              "claimable_sats": 0,
                              "paid_sats": 0}}
            for currency in lifecycle.CURRENCIES}
        # Section 19 obligations, derived by replay from
        # journaled gap settlements: obligation_ref (the
        # gap_settlement journal seq) -> derived terms and
        # single-use draw / in-kind draw state. Never
        # serialized; the journal is the evidence.
        self._obligations = {}
        # Monotone legacy cutover (section 19): once a gap
        # settlement or a current-shape draw is journaled,
        # a legacy caller-asserted draw/in_kind_draw entry
        # no longer loads, even rechained.
        self._draw_cutover = False

    @property
    def engine(self):
        return self._engine

    @property
    def journal(self):
        return copy.deepcopy(self._journal)

    # -- reporting -----------------------------------------------------

    def _require_currency(self, currency):
        if not isinstance(currency, str) \
                or currency not in lifecycle.CURRENCIES:
            raise InsuranceError(
                f"currency {currency!r} is not one of "
                f"{sorted(lifecycle.CURRENCIES)}")
        return self._balances[currency]

    def balances(self, currency):
        """Copy of one currency's fund balances (sats + draws)."""
        return dict(self._require_currency(currency))

    def fund_sats(self, currency):
        return self._require_currency(currency)["fund_sats"]

    def in_kind_cents(self, currency):
        """In-kind insurance balance (cents of the currency),
        segregated from the sats fund: never converted, never
        counted toward coverage_bps/target/transitions (only
        the hypothetical reporting accessors show its size);
        draw() cannot spend it, draw_in_kind spends it in
        kind only (header)."""
        return self._require_currency(currency)["in_kind_cents"]

    def in_kind_credited_cents(self, currency):
        """Cumulative in-kind cents ever credited to the
        currency; credited == in_kind_cents +
        in_kind_drawn_cents, by construction (header)."""
        return self._require_currency(
            currency)["in_kind_credited_cents"]

    def in_kind_drawn_cents(self, currency):
        """Cumulative in-kind cents ever drawn from the
        currency by draw_in_kind (header)."""
        return self._require_currency(
            currency)["in_kind_drawn_cents"]

    def unallocated_sats(self, currency):
        return self._require_currency(currency)["unallocated_sats"]

    def unallocated_credited_sats(self, currency):
        """Cumulative unallocated half of mint/redeem fees
        ever credited to the currency. Reporting only:
        credited == unallocated_sats +
        unallocated_insurance_claimed_sats +
        unallocated_lp_paid_sats per currency, and the
        decided split of this total is the cumulative
        LP/insurance allocation (header). No transition,
        claim, draw or gate uses this accessor."""
        return self._require_currency(
            currency)["unallocated_credited_sats"]

    def unallocated_insurance_claimable_sats(self, currency):
        """Insurance slice of the unallocated half not yet
        claimed into the fund (header): the decided split
        (DECISIONS.md section 8; amm.split_fee_amount) of
        the cumulative unallocated half ever credited,
        minus the cumulative already claimed."""
        balances = self._require_currency(currency)
        allocation = amm.split_fee_amount(
            balances["unallocated_credited_sats"])
        return (allocation["insurance"]
                - balances["unallocated_insurance_claimed_sats"])

    def unallocated_insurance_claimed_sats(self, currency):
        """Cumulative insurance slice of the unallocated
        half claimed into the fund by
        claim_unallocated_insurance; the cumulative
        insurance allocation == claimable + claimed per
        currency (header). Reporting only."""
        return self._require_currency(
            currency)["unallocated_insurance_claimed_sats"]

    def unallocated_lp_claimable_sats(self, currency):
        """LP slice of the unallocated half not yet claimed
        out of accrual (header): the decided split
        (DECISIONS.md section 8; amm.split_fee_amount) of
        the cumulative unallocated half ever credited,
        minus the cumulative already paid. Collective
        slice: individual LP attribution is composed.py
        state (DECISIONS.md section 13), not modelled
        here."""
        balances = self._require_currency(currency)
        allocation = amm.split_fee_amount(
            balances["unallocated_credited_sats"])
        return (allocation["lp"]
                - balances["unallocated_lp_paid_sats"])

    def unallocated_lp_paid_sats(self, currency):
        """Cumulative LP slice of the unallocated half
        claimed out of accrual by claim_unallocated_lp;
        the cumulative LP allocation == claimable + paid
        per currency (header). Collective ledger:
        individual LP attribution is composed.py state
        (DECISIONS.md section 13), not modelled here."""
        return self._require_currency(
            currency)["unallocated_lp_paid_sats"]

    def unallocated_split_sats(self, currency):
        """{lp, insurance, protocol} OUTSTANDING allocation
        of the unallocated half of mint/redeem fees on the
        decided split (DECISIONS.md section 8;
        amm.split_fee_amount on the cumulative credited
        half): lp and insurance are their still-claimable
        slices (already-claimed sats have left the
        unallocated balance, for the fund and for the
        collective LP-paid ledger respectively), protocol
        is its cumulative split amount (0% decided), and
        the three sum exactly to the current
        unallocated_sats balance, whichever claim ran
        first. Identical to splitting the balance while
        nothing is claimed."""
        balances = self._require_currency(currency)
        allocation = amm.split_fee_amount(
            balances["unallocated_credited_sats"])
        return {"lp": self.unallocated_lp_claimable_sats(
                    currency),
                "insurance":
                    self.unallocated_insurance_claimable_sats(
                        currency),
                "protocol": allocation["protocol"]}

    def hp_claimable_sats(self, currency):
        """Hedge-provider stability-fee remainder owed,
        still in accrual (header)."""
        return self._require_currency(
            currency)["hp_claimable_sats"]

    def hp_credited_sats(self, currency):
        """Cumulative hedge-provider stability-fee
        remainder ever credited to the currency.
        Reporting only: credited == hp_claimable_sats +
        hp_paid_sats per currency (header). Collective
        total over every hedge-provider bucket plus
        unattributed; no transition, claim, draw or gate
        uses this accessor."""
        return self._require_currency(
            currency)["hp_credited_sats"]

    def hp_paid_sats(self, currency):
        """Cumulative hedge-provider stability-fee
        remainder claimed out of accrual by
        claim_hp_fees; credited == hp_claimable_sats +
        hp_paid_sats per currency (header). Collective
        ledger over every hedge-provider bucket plus
        unattributed."""
        return self._require_currency(
            currency)["hp_paid_sats"]

    def _hp_bucket(self, currency, hp_id):
        self._require_currency(currency)
        self._require_hp_id(hp_id)
        bucket = self._hp_ledgers[currency].get(hp_id)
        if bucket is None:
            raise InsuranceError(
                f"hedge provider {hp_id!r} has never been "
                f"credited a stability-fee remainder in "
                f"{currency}; refusing to read an unknown "
                "hedge provider as zero")
        return bucket

    def hp_ids(self, currency):
        """Sorted attributed hedge-provider ids this
        currency has credited a stability-fee remainder
        to (a redeem settlement recorded under that
        identity), for auditing the bucket identity in
        the header. Reporting only."""
        self._require_currency(currency)
        return tuple(sorted(
            hp_id for hp_id in self._hp_ledgers[currency]
            if hp_id is not None))

    def hp_credited_sats_for(self, currency, hp_id=None):
        """Cumulative stability-fee remainder ever
        credited to one hedge-provider bucket of the
        currency; hp_id=None is the unattributed bucket
        (settlements recorded with no identity, every
        pre-attribution journal entry included).
        Reporting only: credited == claimable + paid per
        bucket, and the buckets plus unattributed sum to
        hp_credited_sats (header). An attributed hedge
        provider this currency has never credited raises,
        like payable_sats on an untracked vault."""
        return self._hp_bucket(
            currency, hp_id)["credited_sats"]

    def hp_claimable_sats_for(self, currency, hp_id=None):
        """Stability-fee remainder owed to one
        hedge-provider bucket of the currency, still in
        accrual; hp_id=None is the unattributed bucket.
        Reporting only, identity and
        unknown-hedge-provider rule as
        hp_credited_sats_for (header)."""
        return self._hp_bucket(
            currency, hp_id)["claimable_sats"]

    def hp_paid_sats_for(self, currency, hp_id=None):
        """Cumulative stability-fee remainder claimed out
        of accrual from one hedge-provider bucket of the
        currency by claim_hp_fees; hp_id=None is the
        unattributed bucket. Reporting only, identity and
        unknown-hedge-provider rule as
        hp_credited_sats_for (header)."""
        return self._hp_bucket(
            currency, hp_id)["paid_sats"]

    def keeper_claimable_sats(self, currency):
        """Roll-fee remainder owed to executing keepers,
        still in accrual (header)."""
        return self._require_currency(
            currency)["keeper_claimable_sats"]

    def keeper_credited_sats(self, currency):
        """Cumulative roll-fee remainder ever credited to
        the currency. Reporting only: credited ==
        keeper_claimable_sats + keeper_paid_sats per
        currency (header). Collective total over every
        keeper bucket plus unattributed; no transition,
        claim, draw or gate uses this accessor."""
        return self._require_currency(
            currency)["keeper_credited_sats"]

    def keeper_paid_sats(self, currency):
        """Cumulative roll-fee remainder claimed out of
        accrual by claim_keeper_fees; credited ==
        keeper_claimable_sats + keeper_paid_sats per
        currency (header). Collective ledger over every
        keeper bucket plus unattributed."""
        return self._require_currency(
            currency)["keeper_paid_sats"]

    def _keeper_bucket(self, currency, keeper_id):
        self._require_currency(currency)
        self._require_keeper_id(keeper_id)
        bucket = self._keeper_ledgers[currency].get(keeper_id)
        if bucket is None:
            raise InsuranceError(
                f"keeper {keeper_id!r} has never been "
                f"credited a roll-fee remainder in "
                f"{currency}; refusing to read an unknown "
                "keeper as zero")
        return bucket

    def keeper_ids(self, currency):
        """Sorted attributed keeper ids this currency has
        credited a roll-fee remainder to (a charged or
        free roll recorded under that identity), for
        auditing the bucket identity in the header.
        Reporting only."""
        self._require_currency(currency)
        return tuple(sorted(
            keeper_id for keeper_id
            in self._keeper_ledgers[currency]
            if keeper_id is not None))

    def keeper_credited_sats_for(self, currency,
                                 keeper_id=None):
        """Cumulative roll-fee remainder ever credited to
        one keeper bucket of the currency; keeper_id=None
        is the unattributed bucket (rolls recorded with
        no identity, every pre-attribution journal entry
        included). Reporting only: credited == claimable
        + paid per bucket, and the buckets plus
        unattributed sum to keeper_credited_sats
        (header). An attributed keeper this currency has
        never credited raises, like payable_sats on an
        untracked vault."""
        return self._keeper_bucket(
            currency, keeper_id)["credited_sats"]

    def keeper_claimable_sats_for(self, currency,
                                  keeper_id=None):
        """Roll-fee remainder owed to one keeper bucket of
        the currency, still in accrual; keeper_id=None is
        the unattributed bucket. Reporting only, identity
        and unknown-keeper rule as
        keeper_credited_sats_for (header)."""
        return self._keeper_bucket(
            currency, keeper_id)["claimable_sats"]

    def keeper_paid_sats_for(self, currency, keeper_id=None):
        """Cumulative roll-fee remainder claimed out of
        accrual from one keeper bucket of the currency by
        claim_keeper_fees; keeper_id=None is the
        unattributed bucket. Reporting only, identity and
        unknown-keeper rule as keeper_credited_sats_for
        (header)."""
        return self._keeper_bucket(
            currency, keeper_id)["paid_sats"]

    def draw_count(self, currency):
        """Draws against this currency's fund (Phase 4 pauses
        scaling for a currency after any draw)."""
        return self._require_currency(currency)["draws"]

    def drawn_sats(self, currency):
        """Cumulative covered part of draw() shortfalls for
        the currency: the sum over every draw() of
        min(fund balance at that draw, shortfall), i.e.
        the sats this currency's fund has actually paid
        out against shortfalls. Reporting only:
        drawn_sats + uncovered_sats == the sum of all
        draw() shortfalls for the currency (header). No
        transition, claim, draw or gate uses this
        accessor."""
        return self._require_currency(currency)["drawn_sats"]

    def uncovered_sats(self, currency):
        """Cumulative uncovered part of draw() shortfalls
        for the currency: the sum over every draw() of
        shortfall minus the covered part, i.e. the
        recorded pro-rata haircut amount for that
        currency's holders. Reporting only: drawn_sats +
        uncovered_sats == the sum of all draw()
        shortfalls for the currency (header); only the
        total is recorded here -- the per-holder pro-rata
        allocation of one draw's uncovered amount is
        haircut_allocation_sats below (section 18),
        reporting only. No transition, claim, draw or
        gate uses this accessor, and no authorization,
        cadence or policy is invented or implied."""
        return self._require_currency(currency)["uncovered_sats"]

    def holder_settlement_escrow_sats(self, currency):
        """Covered sats draw() has paid into this currency's
        holder-settlement escrow (DECISIONS.md section 19):
        the destination is the escrow ledger, never the
        caller, a hedge provider or a keeper. Reporting
        only; per-holder allocation of a draw's uncovered
        amount stays section 18 reporting."""
        return self._require_currency(
            currency)["holder_settlement_escrow_sats"]

    def holder_settlement_escrow_cents(self, currency):
        """In-kind cents draw_in_kind has paid into this
        currency's holder-settlement escrow (section 19),
        segregated from the sats escrow: no conversion
        exists (section 12). Reporting only."""
        return self._require_currency(
            currency)["holder_settlement_escrow_cents"]

    def obligation(self, obligation_ref):
        """Copy of one derived section 19 obligation (its
        journaled terms and single-use draw state), or
        None when no gap settlement journaled that
        reference. A malformed reference (bool included)
        raises, like draw(). Reporting only."""
        if not _is_int(obligation_ref) or obligation_ref < 0:
            raise InsuranceError(
                f"obligation_ref {obligation_ref!r} is not a "
                "non-negative integer journal reference")
        state = self._obligations.get(obligation_ref)
        return copy.deepcopy(state) \
            if state is not None else None

    def obligations(self, currency=None):
        """Copies of every derived section 19 obligation,
        keyed by obligation_ref, optionally only one
        currency's. Reporting only."""
        if currency is not None:
            self._require_currency(currency)
        return {ref: copy.deepcopy(state)
                for ref, state in sorted(
                    self._obligations.items())
                if currency is None
                or state["currency"] == currency}

    def haircut_allocation_sats(self, currency, uncovered_sats,
                                holder_balances_cents,
                                supply_at_draw_cents, draw_seq):
        """Per-holder pro-rata allocation of one draw's
        uncovered sats for the currency (DECISIONS.md
        section 18; allocate_haircut_sats above for the
        rule, snapshot and validation). Reporting only:
        mutates and journals nothing, debits nobody.
        uncovered_sats is that one draw's explicit amount
        and must not exceed this currency's cumulative
        uncovered total -- allocating the cumulative
        figure against one snapshot would retro-assign
        past haircuts to the snapshot's holders. An
        unknown currency, a malformed or over-cumulative
        amount, or a malformed snapshot refuses whole."""
        balances = self._require_currency(currency)
        if not _is_int(uncovered_sats) or uncovered_sats < 0:
            raise InsuranceError(
                "uncovered_sats is not a non-negative "
                "integer; refusing the haircut allocation "
                "whole")
        if uncovered_sats > balances["uncovered_sats"]:
            raise InsuranceError(
                f"uncovered_sats {uncovered_sats} exceeds "
                f"the {currency} cumulative uncovered total "
                f"{balances['uncovered_sats']}; refusing the "
                "haircut allocation whole")
        return allocate_haircut_sats(
            uncovered_sats, holder_balances_cents,
            supply_at_draw_cents, draw_seq)

    def stability_unpaid_sats(self, currency):
        """Cumulative stability unpaid at redeem
        settlements for the currency: the sum over every
        redeem settlement of payable minus paid, where
        paid = min(payable, user_net). Reporting only:
        the recorded shortfall candidate -- recording it
        triggers no draw, and no draw is made from it
        automatically (header). No transition, claim,
        draw or gate uses this accessor, and no
        authorization, cadence or policy is invented or
        implied."""
        return self._require_currency(
            currency)["stability_unpaid_sats"]

    def target_cents(self, currency):
        """Insurance target: floor 5% of the currency's supply."""
        self._require_currency(currency)
        return (self._engine.supply_cents(currency)
                * FUND_TARGET_BPS // 10_000)

    def coverage_bps(self, currency, price_cents):
        """Fund value as bps of supply value at price_cents
        (BTC price in that currency's cents). Reporting only:
        the price moves no funds and no transition takes a
        caller price; the in-kind cents ledger is excluded
        (no conversion price is invented). None when supply
        is zero (undefined);
        the section 7 target is FUND_TARGET_BPS (500)."""
        balances = self._require_currency(currency)
        if not _is_int(price_cents) or price_cents <= 0:
            raise InsuranceError(
                "price_cents is not a positive integer")
        supply = self._engine.supply_cents(currency)
        if supply == 0:
            return None
        fund_cents = (balances["fund_sats"] * price_cents
                      // lifecycle.SATS_PER_BTC)
        return fund_cents * 10_000 // supply

    def in_kind_coverage_bps(self, currency):
        """In-kind balance as bps of that same currency's
        supply: floor(in_kind_cents * 10000 / supply_cents).
        Cents against cents of the same currency, so no
        price is needed and none is invented. Reporting
        only, hypothetical in the same sense as
        coverage_bps_including_in_kind below: section 12
        decided in-kind counts zero toward coverage and
        the 5% target, so this accessor only shows the
        face size of the segregated balance -- it is
        never used by any transition, claim, draw or
        target gate, and decided_coverage_bps excludes
        in-kind entirely. None when supply is zero
        (undefined)."""
        balances = self._require_currency(currency)
        supply = self._engine.supply_cents(currency)
        if supply == 0:
            return None
        return balances["in_kind_cents"] * 10_000 // supply

    def coverage_bps_including_in_kind(self, currency,
                                       price_cents):
        """Hypothetical coverage if the in-kind balance
        counted: floor((fund_cents_at_price +
        in_kind_cents) * 10000 / supply), where
        fund_cents_at_price is coverage_bps' existing
        floor conversion of fund_sats at price_cents
        (validated exactly as coverage_bps: a positive
        integer, bool rejected). Reporting only, never
        used by any transition, claim, draw or target
        gate: section 12 decided this face sum is NOT
        coverage -- decided_coverage_bps excludes
        in-kind entirely, and no conversion of in-kind
        cents into sats exists. None when supply is zero
        (undefined)."""
        balances = self._require_currency(currency)
        if not _is_int(price_cents) or price_cents <= 0:
            raise InsuranceError(
                "price_cents is not a positive integer")
        supply = self._engine.supply_cents(currency)
        if supply == 0:
            return None
        fund_cents = (balances["fund_sats"] * price_cents
                      // lifecycle.SATS_PER_BTC)
        return ((fund_cents + balances["in_kind_cents"])
                * 10_000 // supply)

    def in_kind_counted_cents(self, currency):
        """In-kind cents counted toward coverage and the
        5% target: always 0 (DECISIONS.md section 12),
        however large the segregated in-kind balance is.
        The balance is the insured currency's own token,
        so counting it at face -- or at any haircut --
        would declare coverage that falls exactly when
        the fund is needed and could stop sats
        accumulation years early. Reporting only; the
        currency is validated like every accessor."""
        balances = self._require_currency(currency)
        return (balances["in_kind_cents"]
                * IN_KIND_COUNTED_PERCENT // 100)

    def decided_coverage_bps(self, currency, price_cents):
        """The official coverage figure section 12
        decided: sats fund only, in-kind counted at
        zero -- exactly coverage_bps, named so no caller
        has to guess which of the reporting figures
        judges the 500 bps target. Reporting only: the
        price moves no funds. None when supply is zero
        (undefined); malformed currency/price raise
        exactly as coverage_bps."""
        return self.coverage_bps(currency, price_cents)

    def coverage_target_met(self, currency, price_cents):
        """Whether decided coverage (sats only, in-kind
        zero, section 12) reaches the 500 bps target at
        price_cents. A segregated in-kind balance large
        enough to push the hypothetical face sum past
        500 bps does not meet the target. Reporting
        only: meeting it reopens the fee split by
        governance (section 8), nothing here acts on
        it. None when supply is zero (undefined)."""
        decided = self.decided_coverage_bps(
            currency, price_cents)
        if decided is None:
            return None
        return decided >= FUND_TARGET_BPS

    def coverage_shortfall_bps(self, currency, price_cents):
        """Bps of decided coverage still missing to the
        500 bps target at price_cents: max(0, 500 -
        decided_coverage_bps), sats only -- in-kind
        closes none of it (section 12). Reporting only.
        None when supply is zero (undefined)."""
        decided = self.decided_coverage_bps(
            currency, price_cents)
        if decided is None:
            return None
        return max(0, FUND_TARGET_BPS - decided)

    def stability(self, vault_id):
        """Copy of a tracked vault's stability state, or None."""
        state = self._vaults.get(vault_id) \
            if isinstance(vault_id, str) else None
        return copy.deepcopy(state) if state is not None else None

    def payable_sats(self, vault_id):
        state = self._vaults.get(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None:
            raise InsuranceError(
                f"vault {vault_id!r} is not tracked by this "
                "keeper; mint it through here first")
        return state["payable_sats"]

    # -- transitions ---------------------------------------------------

    def mint(self, vault_id, rnd, *, stress_fired, breaker_active,
             now):
        """Delegate to engine.mint; route the mint fee iff it
        applies (header). A rejected booking routes nothing."""
        self._precheck_context(rnd, stress_fired, breaker_active,
                               now)
        result = self._engine.mint(
            vault_id, rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)
        if not result.applied:
            return InsuranceResult(False, result.failures,
                                   result.booking_seq, None, None,
                                   None, None)
        state = self._engine.vault(vault_id)
        entry = self._apply_mint_fee(result.entry,
                                     state["currency"])
        return InsuranceResult(True, (), result.booking_seq,
                               result.journal_seq, entry["seq"],
                               copy.deepcopy(entry),
                               copy.deepcopy(result.entry))

    def accrue(self, vault_id, now,
               rate_bps=STABILITY_DEFAULT_BPS):
        """Accrue stability on an open tracked vault to now;
        returns the journal entry. Credits nobody (header)."""
        self._require_tracked_open(vault_id, "accrue")
        self._require_rate(rate_bps)
        self._require_now(now)
        entry = self._apply_accrual(vault_id, now, rate_bps)
        return copy.deepcopy(entry)

    def redeem(self, vault_id, rnd, *, stress_fired,
               breaker_active, now,
               rate_bps=STABILITY_DEFAULT_BPS, hp_id=None):
        """Accrue to now, delegate to engine.redeem, and iff it
        applies route the redeem fee and settle the payable
        from user_net, crediting the stability-fee
        remainder to hp_id's bucket (None: unattributed;
        header). Pre-checks -- a malformed hp_id included
        -- raise before accruing; a booking rejection
        leaves the accrual standing and settles and
        credits nothing."""
        self._require_hp_id(hp_id)
        state = self._precheck_settlement(
            vault_id, rnd, stress_fired, breaker_active, now,
            rate_bps, "redeem")
        self._apply_accrual(vault_id, now, rate_bps)
        result = self._engine.redeem(
            vault_id, rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)
        if not result.applied:
            return InsuranceResult(False, result.failures,
                                   result.booking_seq, None, None,
                                   None, None)
        entry = self._apply_redeem(result.entry,
                                   state["currency"], hp_id)
        return InsuranceResult(True, (), result.booking_seq,
                               result.journal_seq, entry["seq"],
                               copy.deepcopy(entry),
                               copy.deepcopy(result.entry))

    def gap_settle(self, vault_id, rnd, *, stress_fired,
                   breaker_active, now,
                   rate_bps=STABILITY_DEFAULT_BPS):
        """Accrue to now, delegate to engine.gap_settle, and
        iff it applies journal the derived section 19
        obligation: the whole collateral is credited to the
        user side by the engine (HP 0, no redeem fee), the
        stability payable is recorded unpaid whole (never
        collected from the gap proceeds, which would deepen
        the holder shortfall past the derived formula, and
        stability_unpaid is never itself a drawable
        obligation -- section 19), and a positive shortfall
        becomes a single-use obligation referenced by this
        entry's journal seq. Pre-checks raise before
        accruing; a booking rejection leaves the accrual
        standing and creates no obligation."""
        state = self._precheck_gap_settlement(
            vault_id, rnd, stress_fired, breaker_active, now,
            rate_bps)
        self._apply_accrual(vault_id, now, rate_bps)
        result = self._engine.gap_settle(
            vault_id, rnd, stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)
        if not result.applied:
            return InsuranceResult(False, result.failures,
                                   result.booking_seq, None, None,
                                   None, None)
        entry = self._apply_gap_settlement(result.entry,
                                           state["currency"])
        return InsuranceResult(True, (), result.booking_seq,
                               result.journal_seq, entry["seq"],
                               copy.deepcopy(entry),
                               copy.deepcopy(result.entry))

    def roll(self, vault_id, successor_vault_id, rnd, *,
             stress_fired, breaker_active, now,
             rate_bps=STABILITY_DEFAULT_BPS, keeper_id=None):
        """Accrue the old vault to now, delegate to engine.roll,
        and iff it applies carry the payable to the successor
        and credit the roll-fee remainder to keeper_id's
        bucket (None: unattributed; header). Pre-checks --
        a malformed keeper_id included -- raise before
        accruing; a booking rejection leaves the accrual
        standing and carries and credits nothing."""
        self._require_keeper_id(keeper_id)
        state = self._precheck_settlement(
            vault_id, rnd, stress_fired, breaker_active, now,
            rate_bps, "roll")
        self._precheck_roll(state, vault_id, successor_vault_id,
                            rnd)
        self._apply_accrual(vault_id, now, rate_bps)
        result = self._engine.roll(
            vault_id, successor_vault_id, rnd,
            stress_fired=stress_fired,
            breaker_active=breaker_active, now=now)
        if not result.applied:
            return InsuranceResult(False, result.failures,
                                   result.booking_seq, None, None,
                                   None, None)
        entry = self._apply_roll_carry(result.entry,
                                       state["currency"],
                                       keeper_id)
        return InsuranceResult(True, (), result.booking_seq,
                               result.journal_seq, entry["seq"],
                               copy.deepcopy(entry),
                               copy.deepcopy(result.entry))

    def credit_in_kind(self, currency, amount_cents):
        """Credit an in-kind insurance payout in cents of
        currency to that currency's in-kind ledger (header):
        exact conservation, no sats balance moves, no price
        or conversion invented. Zero/negative/malformed
        amounts and unknown currencies raise InsuranceError
        mutating and journaling nothing. Returns the journal
        entry."""
        self._require_currency(currency)
        if not _is_int(amount_cents) or amount_cents <= 0:
            raise InsuranceError(
                "amount_cents is not a positive integer; "
                "refusing the in-kind credit whole")
        entry = self._apply_in_kind_credit(currency, amount_cents)
        return copy.deepcopy(entry)

    def draw(self, obligation_ref):
        """Pay one derived obligation's shortfall from its
        currency's fund only (DECISIONS.md section 19):
        permissionless and unpaid -- the caller supplies
        ONLY the obligation reference (the gap_settlement
        journal seq); currency, shortfall and destination
        are derived from the journal, never asserted, and
        covered sats land in that currency's
        holder-settlement escrow, never with the caller.
        Single-use: a second draw on the same obligation
        refuses whole, and the uncovered remainder is final
        (no second draw when the fund recomposes). A
        malformed (bool included), unknown or future
        reference refuses whole, mutating and journaling
        nothing. Returns the journal entry."""
        entry = self._apply_draw(obligation_ref)
        return copy.deepcopy(entry)

    def draw_in_kind(self, obligation_ref):
        """Pay in kind on one obligation's uncovered
        residual (DECISIONS.md section 19): only after the
        same obligation's sats draw, only on the uncovered
        sats translated to cents at the obligation's
        attested p1 (floor), partial payment
        min(in-kind balance, obligation cents) into the
        currency's holder-settlement in-kind escrow,
        uncovered cents recorded, single-shot. The caller
        supplies only the reference; no sat is credited and
        nothing converts (section 12). Before the sats
        draw, on reuse, or on a malformed/unknown/future
        reference it refuses whole, mutating and journaling
        nothing. Returns the journal entry."""
        entry = self._apply_in_kind_draw(obligation_ref)
        return copy.deepcopy(entry)

    def claim_unallocated_insurance(self, currency):
        """Move the outstanding insurance slice of the
        unallocated half of mint/redeem fees into this
        currency's fund (header): exactly
        unallocated_insurance_claimable_sats, sats on both
        sides, the caller receives nothing. Section 17
        decides the trigger (permissionless, unpaid,
        piggybacking on the re-centring keeper process)
        and the advisory cadence judged in composed.py,
        gating nothing. An
        unknown currency or a zero claimable (no fees yet,
        or a second claim with no new fees) raises
        InsuranceError mutating and journaling nothing.
        Returns the journal entry."""
        self._require_currency(currency)
        if self.unallocated_insurance_claimable_sats(
                currency) == 0:
            raise InsuranceError(
                f"no unallocated insurance slice is claimable "
                f"for {currency}; refusing the claim whole")
        entry = self._apply_unallocated_insurance_claim(
            currency)
        return copy.deepcopy(entry)

    def claim_unallocated_lp(self, currency):
        """Move the outstanding LP slice of the
        unallocated half of mint/redeem fees out of
        accrual (header): exactly
        unallocated_lp_claimable_sats into the cumulative
        unallocated_lp_paid_sats ledger, sats on both
        sides, the caller receives nothing and no amount
        argument exists. Section 17 decides the trigger
        (permissionless, unpaid; the unattributed bucket
        has no payee) and the advisory cadence judged in
        composed.py, gating nothing. This standalone
        claim moves the whole outstanding slice (the
        legacy collective behaviour); composed.py, which
        owns the individual attribution of DECISIONS.md
        section 13, restricts its collective claim to the
        exact pre-pool/out-of-pair bucket and claims a
        holder's exact amount through the internal
        partial claim below instead. An unknown currency
        or a zero claimable (no fees yet, or a second
        claim with no new fees) raises InsuranceError
        mutating and journaling nothing. Returns the
        journal entry."""
        self._require_currency(currency)
        if self.unallocated_lp_claimable_sats(currency) == 0:
            raise InsuranceError(
                f"no unallocated LP slice is claimable "
                f"for {currency}; refusing the claim whole")
        entry = self._apply_unallocated_lp_claim(currency)
        return copy.deepcopy(entry)

    def _claim_unallocated_lp_amount(self, currency,
                                     amount_sats):
        """Internal partial claim of the LP slice of the
        unallocated half, for composed.py's individual
        attribution (DECISIONS.md section 13; header):
        move exactly amount_sats out of accrual into the
        collective unallocated_lp_paid_sats ledger. The
        amount is composed.py's derived holder claimable
        (or its exact collective bucket); this keeper
        knows no holder and validates only that it is a
        strict int with 0 < amount_sats <= claimable, so
        a partial claim can never move more than the
        outstanding slice. The journal entry is the same
        unallocated_lp_claim shape as the full claim
        (amount == claimable is the legacy case), and
        replay recomputes it from the recorded amount.
        The caller receives nothing. An unknown currency
        or a malformed/out-of-range amount raises
        InsuranceError mutating and journaling nothing.
        Returns the journal entry."""
        self._require_currency(currency)
        if not _is_int(amount_sats):
            # None is the full-claim sentinel of the
            # internal apply below, never a partial amount.
            raise InsuranceError(
                f"unallocated LP claim amount "
                f"{amount_sats!r} is not a positive integer")
        entry = self._apply_unallocated_lp_claim(
            currency, amount_sats)
        return copy.deepcopy(entry)

    def claim_keeper_fees(self, currency, keeper_id=None):
        """Move one keeper bucket's whole accrued roll-fee
        remainder for this currency out of accrual
        (header): exactly that bucket's claimable into its
        paid ledger and the collective keeper_paid_sats,
        sats on both sides, the caller receives nothing
        and no amount argument exists, so no partial claim
        exists. Section 17 decides the trigger
        (permissionless, unpaid; authentication binds
        identity to payout destination on the rollup) and
        the advisory cadence judged in composed.py,
        gating nothing. keeper_id=None claims only the
        unattributed bucket (the pre-attribution
        behaviour); there is no collective sweep of
        attributed accrual. An unknown currency, a
        malformed keeper_id or a zero bucket claimable
        (no charged roll yet for that bucket, or a second
        claim with no new roll fee) raises InsuranceError
        mutating and journaling nothing. Returns the
        journal entry."""
        self._require_currency(currency)
        self._require_keeper_id(keeper_id)
        bucket = self._keeper_ledgers[currency].get(keeper_id)
        if bucket is None or bucket["claimable_sats"] == 0:
            raise InsuranceError(
                f"no keeper roll-fee remainder is claimable "
                f"for {currency} keeper {keeper_id!r}; "
                "refusing the claim whole")
        entry = self._apply_keeper_fee_claim(currency,
                                             keeper_id)
        return copy.deepcopy(entry)

    def claim_hp_fees(self, currency, hp_id=None):
        """Move one hedge-provider bucket's whole accrued
        stability-fee remainder for this currency out of
        accrual (header): exactly that bucket's claimable
        into its paid ledger and the collective
        hp_paid_sats, sats on both sides, the caller
        receives nothing and no amount argument exists, so
        no partial claim exists. Section 17 decides the
        trigger (permissionless, unpaid; authentication
        binds identity to payout destination on the
        rollup) and the advisory cadence judged in
        composed.py, gating nothing. hp_id=None claims
        only
        the unattributed bucket (the pre-attribution
        behaviour); there is no collective sweep of
        attributed accrual. An unknown currency, a
        malformed hp_id or a zero bucket claimable (no
        stability settlement yet for that bucket, or a
        second claim with no new settlement) raises
        InsuranceError mutating and journaling nothing.
        Returns the journal entry."""
        self._require_currency(currency)
        self._require_hp_id(hp_id)
        bucket = self._hp_ledgers[currency].get(hp_id)
        if bucket is None or bucket["claimable_sats"] == 0:
            raise InsuranceError(
                f"no hedge-provider stability-fee remainder "
                f"is claimable for {currency} hedge provider "
                f"{hp_id!r}; refusing the claim whole")
        entry = self._apply_hp_fee_claim(currency, hp_id)
        return copy.deepcopy(entry)

    # -- application (shared by live path and replay) ----------------


    # -- B10 wired economics -------------------------------------
    # Public entry points are for economics_wiring.py, which
    # derives capacity from the bonded registry and the surcharge
    # cap from the signed commitment. Direct callers get correct
    # arithmetic, not authenticated inputs.

    def accrue_funding(self, vault_id, now, *, leverage_class,
                       reserved_cents, capacity_cents):
        self._require_tracked_open(vault_id, "accrue funding")
        return copy.deepcopy(self._apply_funding_accrual(
            vault_id, now, leverage_class, reserved_cents,
            capacity_cents))

    def settle_funding(self, vault_id, *, hp_id=None):
        """Holder pays the whole payable now (weekly, at a roll):
        floor-20% fund, remainder HP claimable. Zero payable
        journals nothing and returns None."""
        self._require_hp_id(hp_id)
        state = self._require_tracked_open(vault_id, "settle funding")
        if state["payable_sats"] == 0:
            return None
        return copy.deepcopy(self._apply_funding_settlement(
            vault_id, hp_id))

    def charge_divergence_fee(self, engine_entry):
        """M8 on an applied mint/redeem, spot read from the booked
        signed round itself. Returns None inside the 100 bp band."""
        entry = self._apply_divergence_fee(engine_entry)
        return copy.deepcopy(entry) if entry is not None else None

    def charge_mining_surcharge(self, engine_entry, *, shape,
                                actual_fee_rate_sat_vb,
                                cap_fee_rate_sat_vb, hp_id=None):
        self._require_hp_id(hp_id)
        return copy.deepcopy(self._apply_mining_surcharge(
            engine_entry, shape, actual_fee_rate_sat_vb,
            cap_fee_rate_sat_vb, hp_id))

    def _credit_hp(self, currency, hp_id, amount):
        balances = self._balances[currency]
        balances["hp_claimable_sats"] += amount
        balances["hp_credited_sats"] += amount
        bucket = self._hp_ledgers[currency].setdefault(
            hp_id, {"credited_sats": 0, "claimable_sats": 0,
                    "paid_sats": 0})
        bucket["credited_sats"] += amount
        bucket["claimable_sats"] += amount
        return balances, bucket

    def _apply_funding_accrual(self, vault_id, now, leverage_class,
                               reserved_cents, capacity_cents):
        state = self._vaults.get(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None or state["status"] != "open":
            raise InsuranceError("funding accrual on a non-open vault")
        if leverage_class not in ("2x", "1.5x") \
                or not _is_int(reserved_cents) or reserved_cents <= 0 \
                or not _is_int(capacity_cents) or capacity_cents <= 0:
            raise InsuranceError(
                "funding accrual needs a class and positive "
                "reserved/capacity cents; no capacity is a paused "
                "mint, never a 0% rate")
        engine_state = self._engine.vault(vault_id)
        if engine_state is None or engine_state.get(
                "leverage_class", "2x") != leverage_class:
            raise InsuranceError(
                f"funding class {leverage_class!r} is not the "
                "vault's pinned engine class; utilisation is per "
                "currency and class (DECISIONS.md 21), so the "
                "other class's capacity prices nothing here")
        self._require_now(now)
        if now < state["checkpoint"]:
            raise InsuranceError("funding accrual does not run backwards")
        utilisation = reserved_cents * 10_000 // capacity_cents
        rate = funding_curve.kinked_funding_rate_bps(utilisation)
        assert 300 <= rate <= 1_200
        elapsed = now - state["checkpoint"]
        remainder_before = state.get("payable_remainder_num", 0)
        amount, remainder_after = stability_accrual(
            state["collateral_sats_per_side"], rate, elapsed,
            remainder_before)
        entry = self._append({
            "kind": "funding_accrual", "vault_id": vault_id,
            "currency": state["currency"], "rate_bps": rate,
            "checkpoint_before": state["checkpoint"],
            "checkpoint_after": now, "elapsed_seconds": elapsed,
            "collateral_sats_per_side":
                state["collateral_sats_per_side"],
            "amount_sats": amount,
            "payable_after_sats": state["payable_sats"] + amount,
            "payable_remainder_before_num": remainder_before,
            "payable_remainder_after_num": remainder_after,
            "leverage_class": leverage_class,
            "reserved_cents": reserved_cents,
            "capacity_cents": capacity_cents,
            "utilisation_bps": utilisation})
        state["checkpoint"] = now
        state["payable_sats"] += amount
        state["payable_remainder_num"] = remainder_after
        return entry

    def _apply_funding_settlement(self, vault_id, hp_id):
        self._require_hp_id(hp_id)
        state = self._vaults.get(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None or state["status"] != "open" \
                or state["payable_sats"] <= 0:
            raise InsuranceError(
                "funding settlement needs an open vault with a "
                "positive payable")
        paid = state["payable_sats"]
        fund = paid * STABILITY_FUND_PERCENT // 100
        balances, bucket = self._credit_hp(
            state["currency"], hp_id, paid - fund)
        balances["fund_sats"] += fund
        assert fund + (paid - fund) == paid
        state["payable_sats"] = 0
        return self._append({
            "kind": "funding_settlement", "vault_id": vault_id,
            "currency": state["currency"], "holder_pays_sats": paid,
            "fund_sats": fund, "hp_claimable_sats": paid - fund,
            "hp_id": hp_id,
            "fund_balance_after": balances["fund_sats"],
            "hp_claimable_balance_after":
                balances["hp_claimable_sats"],
            "hp_claimable_for_balance_after": bucket["claimable_sats"],
            "payable_after_sats": 0})

    def _booked_round(self, engine_entry):
        for entry in self._engine.booking_ledger.entries:
            if entry.get("seq") == engine_entry.get("booking_seq") \
                    and entry.get("kind") == "booking":
                return entry["round"]
        raise InsuranceError("engine entry consumes no booked round")

    def _apply_divergence_fee(self, engine_entry, *, replay=False):
        kind = engine_entry.get("kind")
        vault_id = engine_entry.get("vault_id")
        state = self._vaults.get(vault_id)
        if kind not in ("mint", "redeem") or state is None:
            raise InsuranceError("M8 needs an applied mint/redeem")
        currency = state["currency"]
        field = {"USD": "btc_usd_spot_cents",
                 "EUR": "btc_eur_spot_cents"}.get(currency)
        if field is None:
            raise InsuranceError(
                "M8 is not wired for BRL: mint/redeem already "
                "execute at the live leg, so a TWAP divergence fee "
                "would price the wrong gap")
        rnd = self._booked_round(engine_entry)
        spot = rnd.get(field)
        if not _is_int(spot) or spot <= 0:
            raise InsuranceError(
                "booked round carries no signed spot; M8 refuses "
                "a caller-asserted divergence (DECISIONS.md 21/25)")
        twap = engine_entry["p0_cents" if kind == "mint"
                            else "p1_cents"]
        divergence = funding_curve.signed_divergence_bps(twap, spot)
        fee_bps = funding_curve.dynamic_divergence_fee_bps(divergence)
        if fee_bps == 0 and not replay:
            return None
        if fee_bps == 0:
            raise InsuranceError("stored M8 fee inside the free band")
        base = engine_entry["collateral_sats_per_side"] \
            if kind == "mint" else \
            engine_entry["burned_cents"] * 100_000_000 // twap
        amount = base * fee_bps // 10_000
        balances = self._balances[currency]
        balances["fund_sats"] += amount
        return self._append({
            "kind": "divergence_fee", "vault_id": vault_id,
            "currency": currency,
            "engine_journal_seq": engine_entry["seq"],
            "booking_seq": engine_entry["booking_seq"],
            "transition": kind, "twap_cents": twap,
            "spot_cents": spot, "divergence_bps": divergence,
            "fee_bps": fee_bps, "base_sats": base,
            "holder_pays_sats": amount,
            "fund_balance_after": balances["fund_sats"]})

    def _apply_mining_surcharge(self, engine_entry, shape, actual,
                                cap, hp_id):
        self._require_hp_id(hp_id)
        vault_id = engine_entry.get("vault_id")
        state = self._vaults.get(vault_id)
        if state is None or engine_entry.get("kind") not in (
                "roll", "redeem", "gap_settlement"):
            raise InsuranceError(
                "mining surcharge needs an applied roll/settlement")
        try:
            ledger = mining_fee_pass_through.mining_surcharge(
                shape, actual, cap)
        except mining_fee_pass_through.PassThroughError as exc:
            raise InsuranceError(str(exc)) from exc
        balances, bucket = self._credit_hp(
            state["currency"], hp_id,
            ledger["holder_reimburses_hp_sats"])
        assert ledger["holder_reimburses_hp_sats"] \
            + ledger["hp_bears_above_cap_sats"] \
            == ledger["miner_fee_sats"]
        return self._append({
            "kind": "mining_surcharge", "vault_id": vault_id,
            "currency": state["currency"],
            "engine_journal_seq": engine_entry["seq"],
            "booking_seq": engine_entry["booking_seq"], **ledger,
            "hp_id": hp_id,
            "hp_claimable_balance_after":
                balances["hp_claimable_sats"],
            "hp_claimable_for_balance_after": bucket["claimable_sats"]})

    def _apply_mint_fee(self, engine_entry, currency):
        vault_id = engine_entry["vault_id"]
        if vault_id in self._vaults:
            raise InsuranceError(
                f"vault {vault_id!r} is already tracked; its "
                "mint fee was already routed")
        fee = engine_entry["mint_fee_sats"]
        fund = fee * FEE_FUND_PERCENT // 100
        balances = self._balances[currency]
        balances["fund_sats"] += fund
        balances["unallocated_sats"] += fee - fund
        balances["unallocated_credited_sats"] += fee - fund
        entry = self._append({
            "kind": "mint_fee", "vault_id": vault_id,
            "currency": currency,
            "engine_journal_seq": engine_entry["seq"],
            "booking_seq": engine_entry["booking_seq"],
            "fee_sats": fee, "fund_sats": fund,
            "unallocated_sats": fee - fund,
            "fund_balance_after": balances["fund_sats"],
            "unallocated_balance_after":
                balances["unallocated_sats"],
            "collateral_sats_per_side":
                engine_entry["collateral_sats_per_side"],
            "created_at": engine_entry["created_at"]})
        self._vaults[vault_id] = {
            "currency": currency,
            "collateral_sats_per_side":
                engine_entry["collateral_sats_per_side"],
            "checkpoint": engine_entry["created_at"],
            "payable_sats": 0, "payable_remainder_num": 0,
            "status": "open", "last_roll_fee_at": None,
            "roll_fee_charge_times": []}
        return entry

    def _apply_accrual(self, vault_id, now, rate_bps, *,
                       legacy=False):
        state = self._vaults.get(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None or state["status"] != "open":
            raise InsuranceError(
                f"vault {vault_id!r} is not an open tracked "
                "vault; nothing accrues on it")
        self._require_rate(rate_bps)
        self._require_now(now)
        if now < state["checkpoint"]:
            raise InsuranceError(
                f"now {now} is before the accrual checkpoint "
                f"{state['checkpoint']} for vault {vault_id!r}; "
                "accrual does not run backwards")
        elapsed = now - state["checkpoint"]
        remainder_before = state.get("payable_remainder_num", 0)
        if legacy:
            # Pre-accumulator shape: each interval floored
            # independently and the fraction was lost; the
            # remainder restarts at 0 from here.
            amount = stability_fee_sats(
                state["collateral_sats_per_side"], rate_bps,
                elapsed)
            remainder_after = 0
        else:
            amount, remainder_after = stability_accrual(
                state["collateral_sats_per_side"], rate_bps,
                elapsed, remainder_before)
        body = {
            "kind": "accrual", "vault_id": vault_id,
            "currency": state["currency"], "rate_bps": rate_bps,
            "checkpoint_before": state["checkpoint"],
            "checkpoint_after": now, "elapsed_seconds": elapsed,
            "collateral_sats_per_side":
                state["collateral_sats_per_side"],
            "amount_sats": amount,
            "payable_after_sats": state["payable_sats"] + amount}
        if not legacy:
            body["payable_remainder_before_num"] = \
                remainder_before
            body["payable_remainder_after_num"] = remainder_after
        entry = self._append(body)
        state["checkpoint"] = now
        state["payable_sats"] += amount
        state["payable_remainder_num"] = remainder_after
        return entry

    def _apply_redeem(self, engine_entry, currency,
                      hp_id=None, *, record_hp_id=True):
        self._require_hp_id(hp_id)
        vault_id = engine_entry["vault_id"]
        state = self._vaults.get(vault_id)
        if state is None or state["status"] != "open" \
                or state["currency"] != currency:
            raise InsuranceError(
                f"vault {vault_id!r} is not an open tracked "
                f"{currency} vault; its redeem cannot settle here")
        fee = engine_entry["redeem_fee_sats"]
        fund_from_fee = fee * FEE_FUND_PERCENT // 100
        user_net = engine_entry["user_net_sats"]
        payable = state["payable_sats"]
        paid = min(payable, user_net)
        fund_from_stability = paid * STABILITY_FUND_PERCENT // 100
        hp_claimable = paid - fund_from_stability
        balances = self._balances[currency]
        balances["fund_sats"] += fund_from_fee + fund_from_stability
        balances["unallocated_sats"] += fee - fund_from_fee
        balances["unallocated_credited_sats"] += \
            fee - fund_from_fee
        balances["hp_claimable_sats"] += hp_claimable
        balances["hp_credited_sats"] += hp_claimable
        # Attribution (header): the same remainder credits
        # the hedge provider's bucket (None unattributed,
        # every legacy entry included), so the buckets plus
        # unattributed always sum to the collective totals.
        # record_hp_id=False is replay of a legacy entry
        # only: it rebuilds the exact pre-attribution shape
        # so the journal loads unchanged.
        bucket = self._hp_ledgers[currency].setdefault(
            hp_id, {"credited_sats": 0,
                    "claimable_sats": 0, "paid_sats": 0})
        bucket["credited_sats"] += hp_claimable
        bucket["claimable_sats"] += hp_claimable
        balances["stability_unpaid_sats"] += payable - paid
        body = {
            "kind": "redeem", "vault_id": vault_id,
            "currency": currency,
            "engine_journal_seq": engine_entry["seq"],
            "booking_seq": engine_entry["booking_seq"],
            "fee_sats": fee, "fund_from_fee_sats": fund_from_fee,
            "unallocated_sats": fee - fund_from_fee,
            "user_net_sats": user_net,
            "payable_before_sats": payable,
            "stability_paid_sats": paid,
            "fund_from_stability_sats": fund_from_stability,
            "hp_claimable_sats": hp_claimable,
            "stability_unpaid_sats": payable - paid,
            "user_net_after_stability_sats": user_net - paid,
            "fund_balance_after": balances["fund_sats"],
            "unallocated_balance_after":
                balances["unallocated_sats"],
            "hp_claimable_balance_after":
                balances["hp_claimable_sats"]}
        if record_hp_id:
            body["hp_id"] = hp_id
            body["hp_claimable_for_balance_after"] = \
                bucket["claimable_sats"]
        entry = self._append(body)
        state["status"] = "settled"
        state["payable_sats"] = 0
        state["payable_remainder_num"] = 0
        return entry

    def _apply_gap_settlement(self, engine_entry, currency):
        vault_id = engine_entry["vault_id"]
        state = self._vaults.get(vault_id)
        if state is None or state["status"] != "open" \
                or state["currency"] != currency:
            raise InsuranceError(
                f"vault {vault_id!r} is not an open tracked "
                f"{currency} vault; its gap settlement cannot "
                "journal here")
        owed, deductible, shortfall = gap_obligation_sats(
            engine_entry["burned_cents"],
            engine_entry["p1_cents"],
            engine_entry["total_sats"])
        payable = state["payable_sats"]
        balances = self._balances[currency]
        balances["stability_unpaid_sats"] += payable
        # The obligation reference is this entry's own
        # journal seq, known before appending; a zero
        # shortfall creates no obligation (nothing is owed
        # past collateral + deductible) and journals None.
        ref = len(self._journal) if shortfall > 0 else None
        entry = self._append({
            "kind": "gap_settlement", "vault_id": vault_id,
            "currency": currency,
            "engine_journal_seq": engine_entry["seq"],
            "booking_seq": engine_entry["booking_seq"],
            "p0_cents": engine_entry["p0_cents"],
            "p1_cents": engine_entry["p1_cents"],
            "burned_cents": engine_entry["burned_cents"],
            "total_collateral_sats":
                engine_entry["total_sats"],
            "user_sats": engine_entry["user_sats"],
            "hp_sats": engine_entry["hp_sats"],
            "payable_before_sats": payable,
            "stability_unpaid_sats": payable,
            "owed_sats": owed,
            "deductible_sats": deductible,
            "shortfall_sats": shortfall,
            "obligation_ref": ref})
        if ref is not None:
            self._obligations[ref] = {
                "obligation_ref": ref, "currency": currency,
                "vault_id": vault_id,
                "engine_journal_seq": engine_entry["seq"],
                "p0_cents": engine_entry["p0_cents"],
                "p1_cents": engine_entry["p1_cents"],
                "burned_cents": engine_entry["burned_cents"],
                "total_collateral_sats":
                    engine_entry["total_sats"],
                "owed_sats": owed,
                "deductible_sats": deductible,
                "shortfall_sats": shortfall,
                "drawn": False, "covered_sats": None,
                "uncovered_sats": None,
                "in_kind_drawn": False,
                "in_kind_obligation_cents": None,
                "in_kind_paid_cents": None,
                "in_kind_uncovered_cents": None}
        # Any gap settlement is the new regime: legacy
        # caller-asserted draws stop loading from here.
        self._draw_cutover = True
        state["status"] = "gap_settled"
        state["payable_sats"] = 0
        state["payable_remainder_num"] = 0
        return entry

    def _apply_roll_carry(self, engine_entry, currency,
                          keeper_id=None, *,
                          record_keeper_id=True,
                          legacy=False):
        self._require_keeper_id(keeper_id)
        vault_id = engine_entry["vault_id"]
        successor = engine_entry["successor_vault_id"]
        state = self._vaults.get(vault_id)
        if state is None or state["status"] != "open" \
                or state["currency"] != currency:
            raise InsuranceError(
                f"vault {vault_id!r} is not an open tracked "
                f"{currency} vault; its roll cannot carry here")
        if successor in self._vaults:
            raise InsuranceError(
                f"successor vault {successor!r} is already "
                "tracked; its payable was already carried")
        carried = state["payable_sats"]
        carried_remainder = state.get(
            "payable_remainder_num", 0)
        charge_history = list(
            state.get("roll_fee_charge_times", []))
        # Protocol roll fee (DECISIONS.md section 5): user
        # side pays, from its roll excess first, then as an
        # added top-up; split fund / executing keeper.
        fee = roll_fee_sats(
            engine_entry["new_collateral_sats_per_side"],
            state.get("last_roll_fee_at"),
            engine_entry["created_at"],
            charge_history=() if legacy else charge_history)
        fund = fee * ROLL_FEE_FUND_PERCENT // 100
        keeper_share = fee - fund
        balances = self._balances[currency]
        balances["fund_sats"] += fund
        balances["keeper_claimable_sats"] += keeper_share
        balances["keeper_credited_sats"] += keeper_share
        # Attribution (header): the same remainder credits
        # the executing keeper's bucket (None unattributed,
        # every legacy entry included), so the buckets plus
        # unattributed always sum to the collective totals.
        # record_keeper_id=False is replay of a legacy
        # entry only: it rebuilds the exact pre-attribution
        # shape so the journal loads unchanged.
        bucket = self._keeper_ledgers[currency].setdefault(
            keeper_id, {"credited_sats": 0,
                        "claimable_sats": 0, "paid_sats": 0})
        bucket["credited_sats"] += keeper_share
        bucket["claimable_sats"] += keeper_share
        excess = engine_entry["user_excess_sats"]
        body = {
            "kind": "roll_carry", "vault_id": vault_id,
            "successor_vault_id": successor, "currency": currency,
            "engine_journal_seq": engine_entry["seq"],
            "booking_seq": engine_entry["booking_seq"],
            "payable_carried_sats": carried,
            "new_collateral_sats_per_side":
                engine_entry["new_collateral_sats_per_side"],
            "roll_fee_bps": ROLL_FEE_BPS if fee else 0,
            "roll_fee_sats": fee,
            "roll_fee_fund_sats": fund,
            "roll_fee_keeper_sats": keeper_share,
            "user_excess_after_roll_fee_sats":
                max(0, excess - fee),
            "user_top_up_after_roll_fee_sats":
                engine_entry["user_top_up_sats"]
                + max(0, fee - excess),
            "fund_balance_after": balances["fund_sats"],
            "keeper_claimable_balance_after":
                balances["keeper_claimable_sats"],
            "checkpoint_after": engine_entry["created_at"]}
        if record_keeper_id:
            body["keeper_id"] = keeper_id
            body["keeper_claimable_for_balance_after"] = \
                bucket["claimable_sats"]
        charge_times_after = charge_history + (
            [engine_entry["created_at"]] if fee else [])
        if not legacy:
            body["payable_remainder_carried_num"] = \
                carried_remainder
            body["roll_fee_charge_times_after"] = \
                charge_times_after
        entry = self._append(body)
        last_charged = engine_entry["created_at"] if fee \
            else state.get("last_roll_fee_at")
        state["status"] = "rolled"
        state["payable_sats"] = 0
        state["payable_remainder_num"] = 0
        self._vaults[successor] = {
            "currency": currency,
            "collateral_sats_per_side":
                engine_entry["new_collateral_sats_per_side"],
            "checkpoint": engine_entry["created_at"],
            "payable_sats": carried,
            "payable_remainder_num": carried_remainder,
            "status": "open",
            "last_roll_fee_at": last_charged,
            "roll_fee_charge_times": charge_times_after}
        return entry

    def _apply_in_kind_credit(self, currency, amount_cents):
        balances = self._balances[currency]
        balances["in_kind_cents"] += amount_cents
        balances["in_kind_credited_cents"] += amount_cents
        return self._append({
            "kind": "in_kind_credit", "currency": currency,
            "amount_cents": amount_cents,
            "in_kind_balance_after": balances["in_kind_cents"],
            "in_kind_credited_after":
                balances["in_kind_credited_cents"]})

    def _require_obligation(self, obligation_ref):
        # Strict reference validation shared by live path
        # and replay: bool is not an int, and an unknown,
        # negative or future reference (no gap settlement
        # journaled it -- a future seq cannot name an
        # obligation yet) refuses whole.
        if not _is_int(obligation_ref) or obligation_ref < 0:
            raise InsuranceError(
                f"obligation_ref {obligation_ref!r} is not a "
                "non-negative integer journal reference; "
                "refusing the draw whole")
        obligation = self._obligations.get(obligation_ref)
        if obligation is None:
            raise InsuranceError(
                f"no journaled gap-settlement obligation "
                f"carries reference {obligation_ref}; "
                "refusing the draw whole -- the event "
                "authorizes, never the caller (section 19)")
        return obligation

    def _apply_draw(self, obligation_ref):
        obligation = self._require_obligation(obligation_ref)
        if obligation["drawn"]:
            raise InsuranceError(
                f"obligation {obligation_ref} was already "
                "drawn; a draw is single-use and its "
                "uncovered remainder is final (section 19)")
        currency = obligation["currency"]
        shortfall = obligation["shortfall_sats"]
        balances = self._balances[currency]
        covered = min(balances["fund_sats"], shortfall)
        uncovered = shortfall - covered
        balances["fund_sats"] -= covered
        balances["holder_settlement_escrow_sats"] += covered
        balances["draws"] += 1
        balances["drawn_sats"] += covered
        balances["uncovered_sats"] += uncovered
        obligation["drawn"] = True
        obligation["covered_sats"] = covered
        obligation["uncovered_sats"] = uncovered
        self._draw_cutover = True
        return self._append({
            "kind": "draw", "currency": currency,
            "obligation_ref": obligation_ref,
            "shortfall_sats": shortfall,
            "covered_sats": covered,
            "uncovered_sats": uncovered,
            "fund_balance_after": balances["fund_sats"],
            "escrow_balance_after":
                balances["holder_settlement_escrow_sats"],
            "draws_after": balances["draws"]})

    def _apply_legacy_draw(self, currency, shortfall_sats):
        # Replay of exact pre-section-19 history only; the
        # live asserted-amount API no longer exists, and
        # after the cutover this shape fails even rechained.
        if self._draw_cutover:
            raise InsuranceError(
                "legacy caller-asserted draw after the "
                "section 19 cutover; refusing to load")
        balances = self._balances[currency]
        covered = min(balances["fund_sats"], shortfall_sats)
        uncovered = shortfall_sats - covered
        balances["fund_sats"] -= covered
        balances["draws"] += 1
        balances["drawn_sats"] += covered
        balances["uncovered_sats"] += uncovered
        return self._append({
            "kind": "draw", "currency": currency,
            "shortfall_sats": shortfall_sats,
            "covered_sats": covered,
            "uncovered_sats": uncovered,
            "fund_balance_after": balances["fund_sats"],
            "draws_after": balances["draws"]})

    def _apply_in_kind_draw(self, obligation_ref):
        obligation = self._require_obligation(obligation_ref)
        if not obligation["drawn"]:
            raise InsuranceError(
                f"obligation {obligation_ref} has not had "
                "its sats draw yet; draw_in_kind pays only "
                "the uncovered residual after it "
                "(section 19)")
        if obligation["in_kind_drawn"]:
            raise InsuranceError(
                f"obligation {obligation_ref} already had "
                "its in-kind draw; it is single-shot and "
                "its uncovered cents are final (section 19)")
        currency = obligation["currency"]
        # Residual translation at the obligation's own
        # attested p1, floor: no caller/oracle price now,
        # no sat credited, nothing converts (section 12).
        obligation_cents = (obligation["uncovered_sats"]
                            * obligation["p1_cents"]
                            // lifecycle.SATS_PER_BTC)
        balances = self._balances[currency]
        amount = min(balances["in_kind_cents"],
                     obligation_cents)
        uncovered_cents = obligation_cents - amount
        balances["in_kind_cents"] -= amount
        balances["in_kind_drawn_cents"] += amount
        balances["holder_settlement_escrow_cents"] += amount
        obligation["in_kind_drawn"] = True
        obligation["in_kind_obligation_cents"] = \
            obligation_cents
        obligation["in_kind_paid_cents"] = amount
        obligation["in_kind_uncovered_cents"] = \
            uncovered_cents
        self._draw_cutover = True
        return self._append({
            "kind": "in_kind_draw", "currency": currency,
            "obligation_ref": obligation_ref,
            "obligation_cents": obligation_cents,
            "amount_cents": amount,
            "uncovered_cents": uncovered_cents,
            "in_kind_balance_after":
                balances["in_kind_cents"],
            "in_kind_drawn_after":
                balances["in_kind_drawn_cents"],
            "escrow_in_kind_balance_after":
                balances["holder_settlement_escrow_cents"]})

    def _apply_legacy_in_kind_draw(self, currency,
                                   amount_cents):
        # Replay of exact pre-section-19 history only, as
        # _apply_legacy_draw.
        if self._draw_cutover:
            raise InsuranceError(
                "legacy caller-asserted in-kind draw after "
                "the section 19 cutover; refusing to load")
        balances = self._balances[currency]
        if amount_cents > balances["in_kind_cents"]:
            raise InsuranceError(
                f"in-kind draw of {amount_cents} exceeds the "
                f"{currency} in-kind balance "
                f"{balances['in_kind_cents']}")
        balances["in_kind_cents"] -= amount_cents
        balances["in_kind_drawn_cents"] += amount_cents
        return self._append({
            "kind": "in_kind_draw", "currency": currency,
            "amount_cents": amount_cents,
            "in_kind_balance_after":
                balances["in_kind_cents"],
            "in_kind_drawn_after":
                balances["in_kind_drawn_cents"]})

    def _apply_unallocated_insurance_claim(self, currency):
        balances = self._balances[currency]
        allocation = amm.split_fee_amount(
            balances["unallocated_credited_sats"])["insurance"]
        amount = (allocation
                  - balances[
                      "unallocated_insurance_claimed_sats"])
        if amount == 0:
            # Shared by live path and replay: a stored claim
            # when nothing is claimable is one no live
            # keeper produced, even rechained.
            raise InsuranceError(
                f"no unallocated insurance slice is claimable "
                f"for {currency}")
        balances["unallocated_sats"] -= amount
        balances["fund_sats"] += amount
        balances["unallocated_insurance_claimed_sats"] += amount
        return self._append({
            "kind": "unallocated_insurance_claim",
            "currency": currency, "amount_sats": amount,
            "insurance_allocation_sats": allocation,
            "unallocated_balance_after":
                balances["unallocated_sats"],
            "fund_balance_after": balances["fund_sats"]})

    def _apply_unallocated_lp_claim(self, currency,
                                    amount_sats=None):
        balances = self._balances[currency]
        allocation = amm.split_fee_amount(
            balances["unallocated_credited_sats"])["lp"]
        claimable = (allocation
                     - balances["unallocated_lp_paid_sats"])
        if amount_sats is None:
            # The standalone full claim (legacy collective
            # behaviour): the whole outstanding slice.
            amount = claimable
        else:
            # Internal partial claim (composed.py holder /
            # exact-bucket claim, section 13), and replay
            # of any recorded claim: the recorded amount
            # must be a strict int inside the outstanding
            # slice at that point, so a forged amount above
            # claimable fails even rechained. Whether a
            # partial amount equals a holder's derived
            # claimable is composed.py's replay check; this
            # keeper knows no holder.
            if not _is_int(amount_sats) \
                    or not 0 < amount_sats <= claimable:
                raise InsuranceError(
                    f"unallocated LP claim amount "
                    f"{amount_sats!r} is not a positive "
                    f"integer inside the {claimable} sats "
                    f"claimable for {currency}")
            amount = amount_sats
        if amount == 0:
            # Shared by live path and replay: a stored claim
            # when nothing is claimable is one no live
            # keeper produced, even rechained.
            raise InsuranceError(
                f"no unallocated LP slice is claimable "
                f"for {currency}")
        balances["unallocated_sats"] -= amount
        balances["unallocated_lp_paid_sats"] += amount
        return self._append({
            "kind": "unallocated_lp_claim",
            "currency": currency, "amount_sats": amount,
            "lp_allocation_sats": allocation,
            "unallocated_balance_after":
                balances["unallocated_sats"],
            "lp_paid_after":
                balances["unallocated_lp_paid_sats"]})

    def _apply_keeper_fee_claim(self, currency,
                                keeper_id=None, *,
                                record_keeper_id=True):
        self._require_keeper_id(keeper_id)
        balances = self._balances[currency]
        bucket = self._keeper_ledgers[currency].get(keeper_id)
        amount = bucket["claimable_sats"] if bucket else 0
        if amount == 0:
            # Shared by live path and replay: a stored claim
            # when nothing is claimable for that bucket is
            # one no live keeper produced, even rechained.
            raise InsuranceError(
                f"no keeper roll-fee remainder is claimable "
                f"for {currency} keeper {keeper_id!r}")
        bucket["claimable_sats"] = 0
        bucket["paid_sats"] += amount
        balances["keeper_claimable_sats"] -= amount
        balances["keeper_paid_sats"] += amount
        body = {
            "kind": "keeper_fee_claim", "currency": currency,
            "amount_sats": amount,
            "keeper_claimable_balance_after":
                balances["keeper_claimable_sats"],
            "keeper_paid_after": balances["keeper_paid_sats"]}
        if record_keeper_id:
            # record_keeper_id=False is replay of a legacy
            # entry only (the unattributed bucket, exact
            # pre-attribution shape; header).
            body["keeper_id"] = keeper_id
            body["keeper_paid_for_after"] = bucket["paid_sats"]
        return self._append(body)

    def _apply_hp_fee_claim(self, currency, hp_id=None, *,
                            record_hp_id=True):
        self._require_hp_id(hp_id)
        balances = self._balances[currency]
        bucket = self._hp_ledgers[currency].get(hp_id)
        amount = bucket["claimable_sats"] if bucket else 0
        if amount == 0:
            # Shared by live path and replay: a stored claim
            # when nothing is claimable for that bucket is
            # one no live keeper produced, even rechained.
            raise InsuranceError(
                f"no hedge-provider stability-fee remainder "
                f"is claimable for {currency} hedge provider "
                f"{hp_id!r}")
        bucket["claimable_sats"] = 0
        bucket["paid_sats"] += amount
        balances["hp_claimable_sats"] -= amount
        balances["hp_paid_sats"] += amount
        body = {
            "kind": "hp_fee_claim", "currency": currency,
            "amount_sats": amount,
            "hp_claimable_balance_after":
                balances["hp_claimable_sats"],
            "hp_paid_after": balances["hp_paid_sats"]}
        if record_hp_id:
            # record_hp_id=False is replay of a legacy entry
            # only (the unattributed bucket, exact
            # pre-attribution shape; header).
            body["hp_id"] = hp_id
            body["hp_paid_for_after"] = bucket["paid_sats"]
        return self._append(body)

    # -- guards --------------------------------------------------------

    @staticmethod
    def _require_rate(rate_bps):
        if not _is_int(rate_bps) \
                or not STABILITY_MIN_BPS <= rate_bps \
                <= STABILITY_MAX_BPS:
            raise InsuranceError(
                f"rate_bps {rate_bps!r} is outside the section "
                f"7/8 range [{STABILITY_MIN_BPS}, "
                f"{STABILITY_MAX_BPS}] (the legacy governance "
                f"accrual bound, default "
                f"{STABILITY_DEFAULT_BPS}; not the funding "
                "curve, whose 1,200 bp cap lives in "
                "funding_curve.py and never widens this bound)")

    @staticmethod
    def _require_keeper_id(keeper_id):
        if keeper_id is not None and (
                not isinstance(keeper_id, str)
                or not keeper_id.strip()):
            raise InsuranceError(
                f"keeper_id {keeper_id!r} is not None "
                "(unattributed) or a non-empty string; "
                "refusing whole before accruing, booking "
                "or journaling anything")

    @staticmethod
    def _require_hp_id(hp_id):
        if hp_id is not None and (
                not isinstance(hp_id, str)
                or not hp_id.strip()):
            raise InsuranceError(
                f"hp_id {hp_id!r} is not None "
                "(unattributed) or a non-empty string; "
                "refusing whole before accruing, booking "
                "or journaling anything")

    @staticmethod
    def _require_now(now):
        if not _is_int(now) or now < 0:
            raise InsuranceError(
                "now is not a non-negative integer")

    def _require_tracked_open(self, vault_id, action):
        state = self._vaults.get(vault_id) \
            if isinstance(vault_id, str) else None
        if state is None:
            raise InsuranceError(
                f"vault {vault_id!r} is not tracked by this "
                f"keeper; mint it through here before {action}")
        if state["status"] != "open":
            raise InsuranceError(
                f"vault {vault_id!r} is {state['status']}, not "
                f"open; refusing to {action}")
        engine_state = self._engine.vault(vault_id)
        if engine_state is None or engine_state["status"] != "open":
            status = engine_state["status"] if engine_state \
                else "missing"
            raise InsuranceError(
                f"tracked vault {vault_id!r} is {status} in the "
                "engine, not open; it was settled or rolled by "
                "bypassing the keeper, which strands its payable "
                "-- accruing and booking nothing")
        return state

    @staticmethod
    def _precheck_context(rnd, stress_fired, breaker_active, now):
        # Caller-context errors the booking layer would raise
        # on, checked before any accrual so they leave keeper
        # state unchanged (header).
        if not isinstance(stress_fired, bool) \
                or not isinstance(breaker_active, bool):
            raise InsuranceError(
                "stress_fired/breaker_active must be booleans")
        InsuranceKeeper._require_now(now)
        if not isinstance(rnd, dict):
            raise InsuranceError(
                f"round is not an object ({type(rnd).__name__})")
        try:
            _canonical(rnd)
        except (TypeError, ValueError) as exc:
            raise InsuranceError(
                f"round does not canonicalize as strict JSON: "
                f"{exc}") from exc

    def _precheck_settlement(self, vault_id, rnd, stress_fired,
                             breaker_active, now, rate_bps, action):
        """Every check that must pass before the accrual is
        journaled (header): tracked-open vault, rate, context,
        checkpoint order, CET range on a readable price."""
        state = self._require_tracked_open(vault_id, action)
        self._require_rate(rate_bps)
        self._precheck_context(rnd, stress_fired, breaker_active,
                               now)
        if now < state["checkpoint"]:
            raise InsuranceError(
                f"now {now} is before the accrual checkpoint "
                f"{state['checkpoint']} for vault {vault_id!r}; "
                f"refusing to {action} before accruing, so "
                "keeper state is unchanged")
        engine_state = self._engine.vault(vault_id)
        cls = engine_state.get("leverage_class", "2x")
        price = self._readable_price(state["currency"], rnd)
        if price is not None and lifecycle.cet_for_price(
                engine_state["p0_cents"],
                engine_state["mint_cents"],
                engine_state["total_sats"], price, cls,
                engine_state.get("grid_version", 1)) is None \
                and not (action == "redeem" and price >
                         lifecycle.cet_cap_price_cents(
                             engine_state["p0_cents"], cls)):
            # Redeem above the cap passes: tail 302 pays exactly
            # the cap split in the engine, fee and stability
            # settlement as usual. Below the floor gap_settle is
            # the exit; a roll from either tail has no real
            # reopening price and stays refused.
            raise InsuranceError(
                f"attested price {price} cents is outside the "
                f"CET grid {lifecycle.cet_range_label(cls)} of P0 "
                f"{engine_state['p0_cents']}; refusing to "
                f"{action} before accruing or booking, so "
                "keeper state is unchanged and the round is "
                "not burned")
        return state

    def _precheck_gap_settlement(self, vault_id, rnd,
                                 stress_fired,
                                 breaker_active, now,
                                 rate_bps):
        """_precheck_settlement's mirror for gap_settle:
        tracked-open vault, rate, context, checkpoint
        order, and a readable price strictly below the CET
        floor -- at or above it, redeem/roll are the paths
        and nothing accrues, books or journals here."""
        state = self._require_tracked_open(vault_id,
                                           "gap-settle")
        self._require_rate(rate_bps)
        self._precheck_context(rnd, stress_fired,
                               breaker_active, now)
        if now < state["checkpoint"]:
            raise InsuranceError(
                f"now {now} is before the accrual checkpoint "
                f"{state['checkpoint']} for vault "
                f"{vault_id!r}; refusing to gap-settle "
                "before accruing, so keeper state is "
                "unchanged")
        engine_state = self._engine.vault(vault_id)
        cls = engine_state.get("leverage_class", "2x")
        price = self._readable_price(state["currency"], rnd)
        if price is not None and price > 0 \
                and not lifecycle.below_cet_floor(
                    engine_state["p0_cents"], price, cls):
            raise InsuranceError(
                f"attested price {price} cents is at or "
                f"above the CET floor "
                f"[{lifecycle.cet_floor_label(cls)} "
                f"{engine_state['p0_cents']}]; refusing to "
                "gap-settle before accruing or booking, so "
                "keeper state is unchanged and the round "
                "is not burned")
        return state

    def _precheck_roll(self, state, vault_id, successor_vault_id,
                       rnd):
        """engine.roll's pre-checks, mirrored before accruing
        so its EngineError cannot land after the accrual."""
        if not isinstance(successor_vault_id, str) \
                or not successor_vault_id \
                or successor_vault_id == vault_id \
                or self._engine.vault(successor_vault_id) is not None:
            raise InsuranceError(
                f"successor vault {successor_vault_id!r} is not "
                "a fresh vault id; refusing before accruing or "
                "booking")
        pins = {e["vault_id"]: e
                for e in self._engine.booking_ledger.entries
                if e["kind"] == "pin"}
        pin = pins.get(vault_id)
        stray = pins.get(successor_vault_id)
        if stray is not None and pin is not None and (
                stray["currency"] != pin["currency"]
                or stray["oracle_set_id"] != pin["oracle_set_id"]
                or stray["tier_pubkeys"] != pin["tier_pubkeys"]):
            raise InsuranceError(
                f"successor vault {successor_vault_id!r} is "
                "already pinned to different oracle terms; "
                "refusing before accruing or booking")
        engine_state = self._engine.vault(vault_id)
        price = self._readable_price(state["currency"], rnd)
        signed_at = rnd.get("signed_at") \
            if isinstance(rnd, dict) else None
        if price is None or not _is_int(signed_at):
            return  # unreadable: the booking judge records it
        if price > 0 and lifecycle.collateral_sats(
                price, engine_state["mint_cents"]) == 0:
            raise InsuranceError(
                "new collateral rounds to 0 sats; refusing "
                "before accruing or booking")
        if not lifecycle.roll_due(engine_state["p0_cents"], price,
                                  signed_at,
                                  engine_state["maturity"]):
            raise InsuranceError(
                f"roll not due: attested price {price} cents is "
                f"within +-30% of P0 {engine_state['p0_cents']} "
                f"and the vault matures at "
                f"{engine_state['maturity']} (attested "
                f"{signed_at}); refusing before accruing or "
                "booking -- redeem stays available anytime")

    @staticmethod
    def _readable_price(currency, rnd):
        if not isinstance(rnd, dict):
            return None
        price = rnd.get("btc_usd_twap_cents" if currency == "USD"
                        else "btc_eur_derived_cents")
        return price if _is_int(price) else None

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
        return {"version": INSURANCE_VERSION,
                "kind": INSURANCE_KIND,
                "engine": self._engine.to_dict(),
                "journal": copy.deepcopy(self._journal)}

    @classmethod
    def from_dict(cls, data):
        """Strict load (header): engine re-judged by its own
        loader, keeper journal replayed with every split,
        accrual, settlement, carry, draw and claims
        recomputed, and every applied engine mint/redeem/roll consumed exactly
        once in engine order. Anything a live keeper could not
        have produced raises InsuranceError."""
        if not isinstance(data, dict) or set(data) != {
                "version", "kind", "engine", "journal"}:
            raise InsuranceError(
                "keeper state is not the exact writer shape")
        if data["version"] != INSURANCE_VERSION \
                or isinstance(data["version"], bool) \
                or data["kind"] != INSURANCE_KIND:
            raise InsuranceError("keeper version/kind mismatch")
        if not isinstance(data["journal"], list):
            raise InsuranceError("keeper journal is not a list")
        try:
            eng = engine.Engine.from_dict(data["engine"])
        except engine.EngineError as exc:
            raise InsuranceError(
                f"engine state does not load: {exc}") from exc
        keeper = cls(eng)
        engine_journal = eng.journal
        # Vault currency never changes under a live engine:
        # opens name it, roll successors inherit it.
        currency_of = {}
        for entry in engine_journal:
            if entry["kind"] == "open":
                currency_of[entry["vault_id"]] = entry["currency"]
            elif entry["kind"] == "roll":
                currency_of[entry["successor_vault_id"]] = \
                    currency_of.get(entry["vault_id"])
        required = {e["seq"] for e in engine_journal
                    if e["kind"] in ("mint", "redeem", "roll",
                                     "gap_settlement")}
        consumed = set()
        last_consumed = -1
        for raw in data["journal"]:
            last_consumed = keeper._load_entry(
                raw, engine_journal, currency_of, consumed,
                last_consumed)
        if consumed != required:
            raise InsuranceError(
                "applied engine mint/redeem/roll/gap entries not "
                f"consumed by the journal (seqs "
                f"{sorted(required - consumed)}): a transition "
                "made by bypassing the keeper does not load")
        return keeper

    def _load_entry(self, raw, engine_journal, currency_of,
                    consumed, last_consumed):
        if not isinstance(raw, dict):
            raise InsuranceError("journal entry is not an object")
        fields = _FIELDS.get(raw.get("kind"))
        if fields is None or set(raw) not in fields:
            raise InsuranceError(
                "journal entry kind/fields are not the writer's "
                f"({raw.get('kind')!r})")
        try:
            entry = json.loads(_canonical(raw))
        except (TypeError, ValueError) as exc:
            raise InsuranceError(
                f"journal entry does not canonicalize: {exc}") \
                from exc
        if entry["seq"] != len(self._journal) \
                or isinstance(entry["seq"], bool):
            raise InsuranceError("journal seq breaks the chain order")
        expected_prev = self._journal[-1]["entry_hash"] \
            if self._journal else GENESIS_PREV_HASH
        if entry["prev_hash"] != expected_prev:
            raise InsuranceError("journal prev_hash breaks the chain")
        if entry["entry_hash"] != _entry_hash(entry):
            raise InsuranceError(
                "journal entry_hash does not recompute")
        kind = entry["kind"]
        if kind == "accrual":
            rebuilt = self._apply_accrual(
                entry["vault_id"], entry["checkpoint_after"],
                entry["rate_bps"],
                legacy="payable_remainder_after_num"
                not in entry)
        elif kind == "funding_accrual":
            rebuilt = self._apply_funding_accrual(
                entry["vault_id"], entry["checkpoint_after"],
                entry["leverage_class"], entry["reserved_cents"],
                entry["capacity_cents"])
        elif kind == "funding_settlement":
            rebuilt = self._apply_funding_settlement(
                entry["vault_id"], entry["hp_id"])
        elif kind in ("divergence_fee", "mining_surcharge"):
            seq = entry["engine_journal_seq"]
            if not _is_int(seq) or not 0 <= seq < len(engine_journal):
                raise InsuranceError(
                    "stored B10 entry names no engine entry")
            engine_entry = engine_journal[seq]
            if engine_entry["vault_id"] != entry["vault_id"] \
                    or engine_entry.get("booking_seq") \
                    != entry["booking_seq"]:
                raise InsuranceError(
                    "stored B10 entry does not match its engine entry")
            rebuilt = self._apply_divergence_fee(
                engine_entry, replay=True) \
                if kind == "divergence_fee" else \
                self._apply_mining_surcharge(
                    engine_entry, entry["shape"],
                    entry["actual_fee_rate_sat_vb"],
                    entry["cap_fee_rate_sat_vb"], entry["hp_id"])
        elif kind == "in_kind_credit":
            self._require_currency(entry["currency"])
            if not _is_int(entry["amount_cents"]) \
                    or entry["amount_cents"] <= 0:
                raise InsuranceError(
                    "stored in-kind credit amount is not "
                    "positive")
            rebuilt = self._apply_in_kind_credit(
                entry["currency"], entry["amount_cents"])
        elif kind == "in_kind_draw":
            self._require_currency(entry["currency"])
            if "obligation_ref" in entry:
                # Current shape: every amount recomputes
                # from the obligation; a forged amount,
                # currency or balance fails the equality
                # check below even rechained.
                rebuilt = self._apply_in_kind_draw(
                    entry["obligation_ref"])
            else:
                if not _is_int(entry["amount_cents"]) \
                        or entry["amount_cents"] <= 0:
                    raise InsuranceError(
                        "stored legacy in-kind draw amount "
                        "is not positive")
                rebuilt = self._apply_legacy_in_kind_draw(
                    entry["currency"], entry["amount_cents"])
        elif kind == "unallocated_insurance_claim":
            self._require_currency(entry["currency"])
            rebuilt = self._apply_unallocated_insurance_claim(
                entry["currency"])
        elif kind == "unallocated_lp_claim":
            self._require_currency(entry["currency"])
            # Recompute from the recorded amount: a legacy
            # full-slice claim records amount == claimable
            # and loads unchanged; a partial holder/bucket
            # claim (section 13) records its exact amount,
            # validated inside the outstanding slice here
            # and against the derived holder claimable by
            # composed.py replay.
            rebuilt = self._apply_unallocated_lp_claim(
                entry["currency"], entry["amount_sats"])
        elif kind == "keeper_fee_claim":
            self._require_currency(entry["currency"])
            rebuilt = self._apply_keeper_fee_claim(
                entry["currency"], entry.get("keeper_id"),
                record_keeper_id="keeper_id" in entry)
        elif kind == "hp_fee_claim":
            self._require_currency(entry["currency"])
            rebuilt = self._apply_hp_fee_claim(
                entry["currency"], entry.get("hp_id"),
                record_hp_id="hp_id" in entry)
        elif kind == "draw":
            self._require_currency(entry["currency"])
            if "obligation_ref" in entry:
                rebuilt = self._apply_draw(
                    entry["obligation_ref"])
            else:
                if not _is_int(entry["shortfall_sats"]) \
                        or entry["shortfall_sats"] <= 0:
                    raise InsuranceError(
                        "stored legacy draw shortfall is "
                        "not positive")
                rebuilt = self._apply_legacy_draw(
                    entry["currency"],
                    entry["shortfall_sats"])
        else:
            seq = entry["engine_journal_seq"]
            if not _is_int(seq) or seq <= last_consumed \
                    or seq >= len(engine_journal):
                raise InsuranceError(
                    "stored entry consumes no unconsumed engine "
                    "entry in engine order")
            engine_entry = engine_journal[seq]
            if not isinstance(entry["vault_id"], str) \
                    or engine_entry["kind"] != _CONSUMES[kind] \
                    or engine_entry["vault_id"] \
                    != entry["vault_id"] \
                    or engine_entry["booking_seq"] \
                    != entry["booking_seq"]:
                raise InsuranceError(
                    "stored entry does not match the engine "
                    "entry it claims to consume")
            currency = currency_of.get(entry["vault_id"])
            if currency is None or entry["currency"] != currency:
                raise InsuranceError(
                    "stored entry currency does not match the "
                    "vault's pinned currency")
            consumed.add(seq)
            last_consumed = seq
            if kind == "mint_fee":
                rebuilt = self._apply_mint_fee(engine_entry,
                                               currency)
            elif kind == "redeem":
                rebuilt = self._apply_redeem(
                    engine_entry, currency, entry.get("hp_id"),
                    record_hp_id="hp_id" in entry)
            elif kind == "gap_settlement":
                rebuilt = self._apply_gap_settlement(
                    engine_entry, currency)
            else:
                rebuilt = self._apply_roll_carry(
                    engine_entry, currency,
                    entry.get("keeper_id"),
                    record_keeper_id="keeper_id" in entry,
                    legacy="roll_fee_charge_times_after"
                    not in entry)
        if rebuilt != entry:
            raise InsuranceError(
                "journal entry does not recompute from the "
                "consumed engine entry and keeper state: the "
                "amount, rate or balance was forged or tampered "
                "with")
        return last_consumed
