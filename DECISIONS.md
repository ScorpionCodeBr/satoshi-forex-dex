# Decision record — rollup, BULL2, oracle lag

Decided 2026-12-15 by technical delegation from the project owner.
Every decision below is reversible by the owner at any time before
Phase 2 deployment; nothing here deploys anything, moves funds, or
touches mainnet. The same decisions were recorded for the sibling
SATD design (satoshi-dollar) on the same date, so both projects
share one rollup target and one oracle-lag rule.

## 1. Rollup: Citrea (Phase 2 target)

**Decision.** Phase 2 targets Citrea, the EVM-equivalent ZK rollup
settling on Bitcoin, over Alpen Strata and over a custom BitVM2
rollup. The rollup-agnostic interface (ARCHITECTURE.md) is kept, so
this choice decides the bridge proof and the deployment target, not
the DLC math, and switching later remains possible before launch.

**Why, by maturity and verifiability (state checked 2026-12-15).**

- Citrea has run on Bitcoin mainnet since 2026-01-27, with its
  BitVM2 bridge (Clementine, 1-of-N honesty: one honest signer,
  watchtower, and challenger) operating in production since then —
  roughly eleven months of live operation by this decision date.
  Its bridge code is open source and its proving stack was upgraded
  in production in November 2026 without a network halt, which is
  evidence the system can be maintained, not only launched.
- Alpen Strata reached a public Signet testnet (Testnet III) in
  July 2026 and mainnet support only around November 2026. Its
  bridge design (garbled-circuit verifier) is newer, has less
  production history, and had less external review as of this
  decision. It remains the fallback candidate, not the target.
- A custom BitVM2 rollup is rejected: it would make this project
  the author and auditor of its own bridge, the largest possible
  audit surface for the part of the system that holds no vault BTC.

**Fit with this design.** The rollup holds accounting only — SATX
balances, vault state, the insurance fund — and never vault BTC,
which stays in L1 DLCs. Two known Citrea constraints are therefore
acceptable, and are recorded rather than discovered later:

- The bridge moves BTC in fixed 10 BTC denominations (as of
  September 2026 documentation). That would be disqualifying if
  vault collateral had to bridge; it does not. Bridged BTC is
  needed only as the rollup gas asset, acquired in bulk by
  operators, never per vault or per user.
- Sequencer censorship: the design requires a forced exit to L1
  within 7 days (ARCHITECTURE.md). Before any Phase 2 deployment
  with value, the forced-exit path on the target rollup must be
  demonstrated on testnet, not assumed from documentation. If it
  cannot be demonstrated, this decision reopens and Alpen Strata
  is re-evaluated first.

**Re-evaluation gates (any one reopens the decision):** a bridge
incident or halt on the target; forced exit not demonstrable on
testnet; bridge denomination or operator set changing for the
worse; the fallback reaching a full year of mainnet operation with
independent review before this project deploys.

## 2. BULL2: tradable, one token per currency (Phase 2)

**Decision.** BULL2 is a tradable token, issued per currency
(BULL2 for SATUSD, a separate BULL2 for SATEUR, and so on), not
internal accounting only and not one basket token across
currencies. Phase 1 is unchanged: the hedge provider's position
stays an accounting entry on Signet; tradability starts only with
the Phase 2 rollup deployment.

**Why.** The hedge provider's problem is path risk, not expected
return: in the SATD simulation the mean year is profitable, yet
about 35% of hedge providers at some point lose more than their
entire initial lock and gross top-ups average about 430% of
initial capital over a year of rolls. A position only a
reserve-backed operator can hold caps supply at exactly the
moment (a deep bear market) when minting needs hedge providers
most. A tradable BULL2 spreads that position across many holders.
Per-currency tokens keep each exposure honest: a basket token
would mix BTC/USD and BTC/EUR risk into one price nobody can
verify against a single vault grid.

**Design constraints that come with the decision.**

- BULL2 is a transferable claim on the hedge-provider leg's
  economics, settled each roll cycle. Transferring the token does
  not transfer the DLC counterparty keys: the hedge provider of
  record keeps the top-up and roll obligations toward the vault,
  so a token transfer can never strand a vault mid-cycle.
- No redemption promise beyond the vault mechanics themselves:
  BULL2 value is whatever the hedge leg pays at settlement, minus
  the fees already in the design. It is not a yield product and
  must never be marketed as one.
- Issuance is 1:1 against funded vaults only, minted and burned
  with the vault lifecycle on the rollup; no BULL2 exists without
  a corresponding funded hedge leg.

**Amendment (2026-12-17, section 21; original text above kept).**
BULL2 tradability is gated on the omnibus HP pool: the token is a
pool NAV share, the pool holds the DLC keys and pays top-ups, and
redemption is queued at least one roll cycle at post-roll NAV. Until
that pool exists, BULL2 is non-tradable accounting, or transfers only
by novation at a roll boundary with the buyer posting the lock. The
original constraint above -- token transfer while the HP of record
keeps the top-up obligation -- must not ship: it pays the seller
exactly the top-up due (60 per 100 at the -30% trigger) to default.
Per-currency issuance is further split per leverage class (section 21).

## 3. Oracle lag: 15-minute TWAP in stress hours

**Decision.** For Phase 2, the attested price uses the 1-hour TWAP
normally, and the TWAP of the last 15 minutes of the hour when the
1-hour move exceeds 20% (strictly greater; exactly -20% does not
fire it). This applies to settlement and roll-check attestations
alike, so the early-roll trigger is also evaluated on the
shortened-window price in a stress hour. The circuit breaker
reading is pinned at the same time: "BTC moves >20% in 1 hour"
means hour-over-hour TWAP against the previous hour's TWAP, not
within-window. Phase 1 keeps the plain 1-hour TWAP; this rule
arrives with the Phase 2 threshold oracle.

**Why this option, from the quantified candidates** (whitepaper
§5.4 of the sibling SATD design, verified in its `simulate.py`;
same vault math here). On a -30% crash hour, user loss versus peg:
1-hour TWAP baseline 17.65%; 15-minute TWAP in stress 5.08%;
window-end spot 0.00% if the spot is honest; refuse-and-re-attest
17.65% again if the crash continues. The spot option is rejected
despite the best number: its trigger fires exactly during the
large moves when distorting a spot print is most profitable, and
a +21.43% distortion makes it worse than the baseline it replaces.
Re-attestation is a bet on mean reversion, not a fix. The
15-minute window keeps a TWAP's manipulation resistance — moving
it still costs sustained capital — while removing most of the lag
loss, and it also lets the roll trigger fire earlier in a fast
crash, where the plain TWAP trigger can only fire after spot has
already passed the DLC floor.

**SFD specifics.** The shortening applies to the BTC/USD leg; the
EUR/USD leg (daily reference fix plus live feeds) and the derived
BTC/EUR cross keep their current construction, and the 0.5%
cross-divergence halt is unchanged. A stress hour in BTC therefore
shortens one leg of the cross, and the halt remains the guard if
the two legs disagree.

## 4. Next milestone: WP6 roll at maturity

The WP6 cross leg is already done on Signet (2026-12-15, 0.66 bps
cross divergence, inside the 0.5% tolerance). Both settled vaults
finished inside the ±30% band, so their rolls fall due at
maturity, not before: SATUSD at epoch 1797918628
(2026-12-22 02:50 -03) and SATEUR at epoch 1797938074
(2026-12-22 08:14 -03). The next milestone is therefore fixed and
dated:

1. Fund the exact 500-sat HP top-up UTXO the roll planner derived
   for SATEUR (`wp5.py roll-plan`); SATUSD is the withdrawal shape
   (HP excess 2,784 sats) and needs no top-up.
2. At/after maturity, run `wp5.py roll-setup` for both vaults
   (due-gated, top-up verified on chain before any file exists,
   fresh oracle announcement for the reopened vaults).
3. Broadcast both roll transactions on Signet and confirm them;
   verify the reopened vaults' pre-signed CET grids and refunds
   against the roll outputs before recording WP6 as closed.

Signet only, test coins only. Nothing in this record authorizes
mainnet, real funds, or a public launch.

## 5. Protocol roll fee: 1 bp, user pays, fund/keeper split

Decided 2026-12-15 by a decision council (proponent /
adversary / consensus) under the same delegation as sections
1-3. Phase 2 parameter only; Phase 1 / WP6 on-chain rolls
are unchanged, and this is not the L1 roll transaction fee
(the satoshi amount a roll transaction pays miners), which
stays a separate on-chain cost.

**Decision.** Every roll through the Phase 2 keeper charges
a protocol roll fee of **1 bp (0.01%) of the successor
collateral per side** (`prototype/insurance.py`:
`ROLL_FEE_BPS = 1`), **paid by the user side** -- collected
from the user side's roll excess first, then as an added
user top-up; the HP leg and the successor collateral are
untouched. Recipients: **floor-50% to that currency's
insurance fund, the remainder to the keeper that executed
the roll** (`keeper_claimable_sats`). **Ceiling:** charged
at most once per 7 days per vault lineage, so early rolls
inside the interval are free and the annualised ceiling is
52 bps of notional however often crisis rolls fire.
**Floor:** 0 sats -- floor rounding, no minimum, dust
vaults pay nothing. No stress surcharge, no algorithmic
adjustment: the rate is a constant, revisable only by a
new decision record before Phase 2 deployment.

**Proponent.** A roll is recurring protocol work -- oracle
round, keeper liveness, reopened CET grid -- and the
insurance fund is otherwise slow: at zero churn it earns
20% of the 3% stability fee = 0.60%/yr of supply, reaching
its 5% target in ~8.3 years. At 52.14 maturity rolls/yr,
1 bp/roll costs the holder 0.52%/yr (holding cost 3.00% ->
3.52%/yr at the default stability rate), adds 0.26%/yr to
the fund (0.86%/yr total, target in ~5.8 years), and pays
the executing keeper 0.26%/yr of supply -- the first
liveness income the auto-roll keeper has. On a EUR 10,000
vault that is EUR 1.00 per roll: EUR 0.50 fund, EUR 0.50
keeper. The user pays because the fund insures the holder's
peg and continuity is the holder's benefit; charging the HP
would come straight off the return the stability fee buys
and shrink HP bear-market tolerance, the scarcest input.

**Adversary.** The readings the engine recorded as would-be
legs are ruinous at weekly cadence, as the sibling SATD
simulation prices exactly (same vault math): mint-only
10 bps/roll = 5.21%/yr, holding cost 8.21%/yr; mint+redeem
20 bps/roll = 10.43%/yr, holding cost 13.43%/yr -- the
"stable" coin bleeds a tenth of its value a year. Even
2 bps (holder 4.04%/yr, fund target ~4.5 years) doubles
the holder's added cost for a fund that churn already
feeds (50% of mint/redeem fees). A per-roll fee also taxes
crisis frequency if early rolls compound it, and it stacks
on the L1 cost every roll already pays (~370 vB; at
20 sats/vB ~7,400 sats, ~6.2 bps on a EUR 10,000 vault --
the 1 bp protocol fee is ~16% on top, and at 5 sats/vB it
rivals the L1 cost). Keeper income at 0.5 bp is small per
vault and does not by itself guarantee liveness for tiny
vaults; batching remains necessary. Zero was the
adversary's fallback: simplest, no bleed, fund fed by
stability/churn only.

**Consensus.** 1 bp with the once-per-7-days ceiling is
the smallest fee that materially changes both deficits
(fund +43% income at zero churn, keeper paid at all)
while staying an order of magnitude below the would-be
readings and below the stability fee it supplements. The
ceiling answers the crisis-compounding objection by
construction (early rolls add <1/yr even at 120% annual
volatility in the sibling simulation, and are free inside
the interval regardless); the floor answers dust. What it
does not solve is recorded honestly: L1 roll cost still
dominates at high fee rates, keeper liveness for small
vaults still needs batching, and the other 50% of
mint/redeem fees remains unallocated pending its own
decision. Implementation: `InsuranceKeeper.roll` charges
and routes it in the `roll_carry` journal entry (fee,
split, excess/top-up after fee, balances after), replay
recomputes it exactly, and the keeper journal version
moved 1 -> 2 (old journals fail closed, never silently
re-priced). Bypassing the keeper at the engine still
charges nothing -- booking/keeper policy, not an L1 lock,
as everywhere in Phase 2 emulation.

## 6. Oracle: authenticated transport before share resharing

Decided 2026-12-15 by the same council. Applies to the
SFD oracle and, by the shared design, to the sibling SATD
oracle.

**Decision.** **Authenticated transport first; share
resharing/rotation only over it.** No resharing protocol
is built until the channel it runs on authenticates the
sender, encrypts subshares to exactly one recipient, and
broadcasts commitments identically to every operator.

**Evidence in code.** That transport already exists in
both projects, which is why this decision incorporates
rather than duplicates it. SFD: `prototype/oracle/
transport.py` (pinned BIP340 identity roster, session
binding, signed envelopes, equivocation evidence,
confidential kinds encrypted to one recipient and refused
plaintext/broadcast, broadcast kinds refused addressed to
one recipient), with the DKG, tier operator and emulated
carrier already running over it. SATD:
`prototype/frost/auth_transport.py` (mutual-authentication
handshake against a pinned roster, directional encrypted
channels, sender identity derived from the handshake,
never caller-asserted), with DKG and evidence-signing
adapters wired over it. Resharing exists in neither repo.

**Proponent (transport first).** A resharing subshare is
exactly as secret as a DKG share: threshold-many
intercepted subshares for one recipient rebuild that
recipient's new share, and threshold-many new shares
rebuild the tier secret. Over an unauthenticated channel a
man in the middle can also substitute subshares and
commitments so a victim accepts a share of an
attacker-chosen polynomial -- a split view against the
pinned group key -- or silently drop/reorder to force
inconsistent share sets. Rotating shares over such a
channel can therefore leak or corrupt the very secret it
is meant to protect; the rotation would be worse than the
stale shares.

**Adversary.** Proactive resharing is the standard defence
against slow share leakage, and delaying it leaves
long-lived tier shares exposed; a resharing design could
encrypt subshares to pinned recipient keys and sign
commitments itself. But that is authenticated transport
rebuilt inside the resharing module, worse: one more
bespoke channel to audit, and identity/roster handling
duplicated. The adversary also notes what resharing never
fixes, whenever it lands: a compromised identity key
(roster change needs its own authenticated update, old
and new key signing), threshold-or-more collusion, and
old shares whose deletion cannot be proven. Suspected
compromise is an emergency re-DKG / tier-key rotation and
re-pin, not a routine resharing over a suspect channel.

**Consensus.** Transport first -- and, it already being
built, the applied step now is extending its contract so
resharing cannot bypass it later: `reshare_share` is a
confidential kind (encrypted to exactly one recipient,
refused plaintext or broadcast, MITM substitution refused
by signature/MAC) and `reshare_commitment` /
`reshare_response` are broadcast kinds (refused addressed
to one recipient), with tests in
`prototype/oracle/tests/test_transport.py`. The resharing
protocol itself is the next oracle slice, over these
kinds in SFD and over the authenticated channels in SATD;
identity-key rotation remains a separate recorded limit
in both transports. Emulation only: no sockets, no real
operators, no mainnet keys.

## 7. Pool parameters: A = 50, CL range 25 bps, fee split 70/30/0

**Superseded in part by section 8 (same day): A, range
and split were revised to A = 25, 50 bps scaled by pair
volatility, and 80/20/0. This section is kept as the
record of the first decision and its evidence.**

Decided 2026-12-16 by the council (risk, economics, user
cost, adversarial) under the project owner's delegation:
the owner reviews the result, the council decides. Evidence
is the quantified grid in DECISIONS_PENDING.md (illustrative
US$ 1M SATEUR/SATUSD pool, oracle rate 1.08, each design
priced alone on the full US$ 1M) plus fine simulations the
council ran locally. The grid's recommendations were
A = 100, range 25 bps, split 70/20/10; the council
overturned two of the three. Reversible by the owner at
any time before Phase 2 deployment, like every decision
above. The fourth, minor question -- swaps during the
circuit breaker -- was not delegated and stays open in
DECISIONS_PENDING.md.

**Decision.** Genesis defaults: stableswap amplification
**A = 50**; CL range **25 bps** half-width; fee split
**70% LP / 30% insurance fund / 0% protocol**, applied to
both fee stacks (the 5 bp AMM swap fee and the previously
unallocated half of mint/redeem fees), **until the
insurance fund reaches its 5%-of-supply target or a named
protocol budget exists** -- then the protocol slice is
reopened (candidate 70/20/10) with real volume numbers.
The sub-pool reserve split is not decided here and stays a
caller-supplied genesis term; A and the range reopen with
it (below).

**A = 50 (3-1; user-cost dissent).** The stableswap leg is
the fallback, not the main path: normal flow is the CL
leg's job (2.69 bp slippage at EUR 100k, 25 bp range), so
the fallback is only reached in stressed, unbalanced
states -- CL exhausted, minting paused, centre stale --
where a price glued to the oracle subsidizes the fast
seller. On the grid's toxic EUR 400k sale, A = 50 pays
US$ 420,194 against A = 100's US$ 425,499: US$ 5,305 less
extracted per event, and the seller's haircut against the
oracle value rises from 1.50% to 2.73%, so a drainer only
profits if the true rate has already fallen more than
2.73% below the centre. The adversarial's fine simulation
showed the grid criterion for A = 100 ("first grid value
beating the 20 bp backstop at EUR 100k") is an artifact of
a coarse grid: the real threshold is A ~ 75. And the
break-even does not close for a fallback leg: moving
50 -> 100 saves a normal EUR 100k fallback trade 11.11 bp
(~US$ 120), so ~44 normal fallback trades pay for one
toxic event -- but normal flow belongs to the CL leg by
design, so fallback flow is stress-conditioned by
construction. A = 25 was rejected: it beats the backstop
only up to ~EUR 35k, against ~EUR 68.7k at A = 50, making
the reserve near-decorative. Accepted cost, recorded as
the dissent: at EUR 100k the A = 50 fallback costs
27.36 bp all-in and loses to the mint/redeem backstop --
the user-cost councillor's point that the reserve is then
illusory for mid-large trades. The council judged that a
feature: flow that size belongs in mint/redeem, not out
the reserve at a subsidized price, and one avoided toxic
event pays for ~44 such trades. Reopening gate: if the
reserve split gives the stableswap half or more of pool
reserves and legitimate overflow during mint pauses
proves to be its main use, A = 75-100 is retested with
that data.

**CL range 25 bps (unanimous; rationale corrected).** At
EUR 100k the all-in cost is 7.69 bp (2.69 slippage + 5
fee), far under the 20 bp backstop, and the leg beats the
backstop up to near its EUR 463,541 maximum fill.
Narrowing to 10 bp saves EUR 16.10 on a EUR 100k trade
but exhausts on a 10 bp oracle error, routinely pushing
flow onto the weaker legs exactly when the centre is
stressed. Widening to 50 bp costs 10.38 bp all-in at
EUR 100k and its break-even against the backstop falls to
~EUR 279k. Capacity barely moves with width (~EUR 463k
maximum fill in every row): concentration buys price, not
size, so 25 bps is a compromise under uncertainty, not a
demonstrated optimum -- the adversarial's break-evens
against both neighbours need implausible exhaustion
frequencies (~19% of large trades in the 10-25 bp error
window against 10 bps; symmetric against 50 bps). One
grid justification is explicitly retired: the "halt
margin" column compared the range edge with the 50 bp
cross-divergence halt, but that halt measures divergence
between oracle sources, not centre error against spot, so
"25 bps is half the halt band" proves nothing and must
not be cited. The range also reopens with the reserve
split: on a US$ 500k CL sub-pool the same 25 bps slips
5.39 bp at EUR 100k, above the swap fee itself.

**Fee split 70/30/0 until the fund target (synthesis; no
single scheme had a majority).** Votes: economics and
user-cost for the grid's 70/20/10; risk for 70/30/0 until
the target; adversarial for swap 100/0/0 plus the free
mint/redeem half 0/100/0, protocol 0 until a named
budget exists. The synthesis keeps what three of four
agreed on -- the LP's 70%, because without a token the
fee is the LP's only pay, depth is the first line of
defence against drainage, and at low volume no split
fixes APR (0.50% even at 100/0/0 under 10x turnover) --
and moves the protocol's 10% to the insurance fund until
the target: at 50x volume that slice is US$ 3,500/year
across both stacks, too little to fund oracle operators
or audits (the keeper is already paid by half the roll
fee), and it has no named recipient or budget, while the
fund is the cushion that has to exist before the first
draw. Combined-scenario arithmetic on the grid (50x swap
volume, US$ 10M + US$ 10M mint/redeem churn, including
already-decided fund income and the stability-fee share):
LP US$ 24,500/year (2.45% of TVL, unchanged from
70/20/10), fund ~US$ 26,500/year reaching the US$ 50,000
target in ~1.9 years (against ~2.2 at 70/20/10 and the
grid's swap-only 10-year upper bound), protocol US$ 0
until the reopening trigger. Recorded dissents: user-cost
valued the protocol slice as the only funding for oracle
and keeper upkeep -- answered by its size and by the
reopening trigger; the adversarial objected that a
uniform split pays the LP 70% of mint/redeem fees for
flow that never used the pool, while the fund covers
exactly that risk -- accepted as a real cost of one
simple split, to be revisited at the same trigger, and
if mint/redeem churn stays near zero while swap volume
is high, the split is reopened early, since the fund
would then live on the stability share alone. LP APR is
gross of toxic-flow losses and re-centring costs in every
scenario; no split fixes LP bootstrap, and the fund does
not cover LP losses -- it covers the holder's peg.

**Weakest point of the set, recorded.** All three numbers
were optimized on a balanced, standalone US$ 1M pool with
a correct oracle and one toxic-flow shape, but A and the
range only matter in the states the grid does not
simulate: CL exhausted, sub-pools unbalanced by the
still-undecided reserve split, centre stale under the
TWAP. The first future review re-examines the reserve
split with a composed simulation of the whole path (CL
exhausts -> unbalanced stableswap -> backstop) under a
realistic centre-error and flow distribution, because
that missing number decides whether A = 50, 25 bps and
this split are optima or grid artifacts.

**Implemented with the decision.** `prototype/amm.py`:
GENESIS_SS_AMPLIFICATION = 50 and GENESIS_CL_RANGE_BPS =
25 are constructor defaults (explicit terms still
override; the journal records the values used, so
non-default geneses replay as themselves), and
fee_split_balances allocates cumulative swap fees
70/30/0, exact sum, rounding remainder to the fund;
recentre dust is not a swap fee and stays unallocated.
`prototype/bound_amm.py` and `prototype/composed.py`
mirror the defaults and the allocation accessor.
`prototype/insurance.py`: unallocated_split_sats
allocates the unallocated mint/redeem half on the same
split via amm.split_fee_amount; the journal evidence
format is unchanged. Allocation is accounting claims
only: no claim payout is designed, withdraw never pays
fees, and the pool's insurance claim is not routed to the
insurance keeper -- those are named later slices, not
silent gaps. Emulation only: no token, no deployment, no
real funds.

## 8. Pool parameters revised: A = 25, range 50 bps scaled by volatility, fee split 80/20/0

Decided 2026-12-16, same day as section 7, under the
project owner's order to rethink the council's numbers
from zero and revert whatever is not technically best
("reverta oq for necessário, faça o que for tecnicamente
melhor para o projeto; repense; imagine"). Section 7
priced each leg alone on a standalone US$ 1M pool with a
correct oracle. This revision prices the composed hybrid
pool (CL first to its hard stop, remainder stableswap,
sub-pools 50/50 of TVL) under a stale centre, in
simulate.py "Pool re-examination", and was voted by a
second council (risk, LP/insurance economics, user cost,
adversarial). Criteria and weights were declared before
the vote: protect the LP in stress 30%, normal user cost
25%, attract initial liquidity 20%, fill the insurance
fund 15%, auditable simplicity 10%. The fourth, minor
question -- swaps during the circuit breaker -- was again
not delegated and stays open in DECISIONS_PENDING.md.

**Decision.** Major-pair genesis defaults (EUR/USD,
~8% annual vol): stableswap amplification **A = 25**; CL
range **50 bps** half-width; fee split **80% LP / 20%
insurance fund / 0% protocol** on both fee stacks, until
the fund reaches its 5%-of-supply target, when the split
is reopened (recorded candidate: 100/0/0, resuming
80/20/0 if the fund falls below 4%). Genesis terms scale
with pair volatility (below). Everything in section 7
not named here stands.

**What the composed simulation showed.** A is nearly
invisible in normal composed flow -- the CL leg absorbs
trades up to ~EUR 232k on the US$ 1M pool, so EUR 100k
costs 10.4 bp all-in at A = 25, 50 or 100 alike. The
range is the adverse-selection dial: expected toxic
profit per stale-centre event at sigma 10 bp is $21
(25 bp range), $10 (50 bp), $5 (100 bp), roughly halving
per doubling, while A moves it by under 10%. Annualised
as an upper bound (attacker exploits every centre-lag
opportunity against a freshly re-centred pool, unlimited
capital, no gas, no external spread): at EUR/USD vol 8%
and a 15-minute centre lag, LVR is 3.13% of TVL/yr at
25 bps, 1.56% at 50 bps, 0.78% at 100 bps, against gross
swap fees of 2.50% of TVL at 50x annual volume. The
25 bp range can bleed more than the whole fee pool; the
LP break-even volume (swap fees only, 80% share) falls
from ~87x TVL/yr at 25 bps to ~43x at 50 bps. The user
price of that protection is small where most flow is:
EUR 10k costs 5.5 -> 6.1 bp (+EUR 0.60), EUR 100k
10.4 -> 15.7 bp, still under the 20 bp mint/redeem
backstop; at 100 bps EUR 100k costs 26.4 bp and large
flow routes to the backstop instead, which is why 100
bps was not chosen for the major pair (risk dissent:
100 bps survives volume halving, and the backstop caps
the large user's cost at 20 bp anyway; adversarial
dissent: at the whitepaper's 5-minute re-centring TWAP
the bound shrinks several-fold and 50 bps is a permanent
toll for a conditional risk -- see limits below).

**Volatility scaling.** LVR grows with vol squared and
falls with the range, so genesis range =
clamp(25, round(50 * (vol/8%)^2), 200) bps: vol ~5.7%
-> 25 bps, 8% -> 50, ~11.3% -> 100, 16% -> 200 (cap).
A = 25, or 10 above 11% vol. This is a genesis choice
per pair, journaled like any explicit term
(amm.genesis_params_for_volatility); a live pool's range
never migrates, so re-tiering is a new pool or a
reopening, not a silent parameter drift. The cap is a
listing warning, not a solution: above ~11% vol, two
councillors recorded that a 5 bp swap fee may not pay
the LP at any range (weak-pair vol 16% LVR bound is
11.20% of TVL/yr even at 100 bps), and such a pair needs
a fee decision before listing, not a wider range.

**A = 25 (2-1-1; user-cost for 100, adversarial for
keeping 50).** In the tail -- EUR 400k composed sale --
A = 25 cuts attacker profit at a 500 bp centre error
from $18,175 (A = 50) to $15,904 and keeps the same sale
unprofitable at a 100 bp error, where A >= 50 already
pays the attacker. The recorded cost: a legitimate
EUR 400k exit at a correct centre pays 132 bp instead
of 79 bp, which only bites when minting is paused,
since the backstop caps the cost at 20 bp otherwise.
User-cost and adversarial dissents hold that this taxes
exactly the stressed legitimate exit to save ~12% of a
rare tail extraction; if launch data shows the tail is
mostly legitimate breaker exit, A returns to 50.

**Fee split 80/20/0 (LP 80% near-consensus; risk 85/15,
adversarial 80/10/10 with the protocol slice locked to
paying the re-centre keeper).** The fund is already
financed by decided income -- 50% of mint/redeem fees
plus 20% of the stability fee reach the 5% target in
~3.12 years in the base scenario (50x swap volume, 10x
mint/redeem churn, supply = TVL) even at 100/0/0 -- so
the split buys speed, not existence: 70/30 reaches the
target in 1.89 years, 80/20 in 2.17, a 3.4-month delay,
while LP APR rises 2.45% -> 2.80%. At the margin the LP
actually lives on (fee share minus LVR), that is a large
relative gain, and the fund does not cover LP losses.
Protocol stays 0: 10% is ~US$ 3,500/yr in the base
scenario, too little to pay oracle operators or the
re-centre keeper, and a slice without a named budget is
a pot without an owner; it reopens when 10% of fees is
of budget order (~US$ 50k/yr) with the recipient named
first. The adversarial's keeper point is recorded as a
real gap, not solved by this split.

**Limits of this evidence, recorded by the
adversarial.** The annualised LVR is an upper bound with
known exaggerations: the attacker volume it implies
also pays swap fees (partly diverted from the LP by the
split itself); it assumes zero external spread, unlimited
attacker capital, free re-centring after every event
(the pool's own skew defends it without re-centring),
and a centre lag nobody has measured -- the whitepaper
specifies a 5-minute TWAP for AMM re-centring, and the
amm_rate cadence/latency has no SLA in code. Volume is
held fixed while price worsens, though 50 bps loses to
the backstop above ~EUR 140k against ~EUR 288k at
25 bps. Small-pool launch is unchanged by any of this:
at US$ 10k TVL a EUR 5k sale costs ~857 bp in every
design, so the backstop is the launch product and the
pool serves small trades. The decision is therefore a
robustness choice under uncertainty, not a measured
optimum: 50 bps keeps the LP solvent across a wider set
of lag/volume outcomes for a small, bounded user toll.

**Reopening gates.** (1) The sub-pool reserve split,
still undecided: at a 100 bp centre error, attacker
profit on the composed pool moves $1,591 (CL share 20%)
-> $2,494 (50%) -> $3,429 (80%) at A50/r25, so it is at
least as decisive as A. (2) Measured centre lag, LVR and
volume/TVL from genesis, with mandatory review of all
three numbers at US$ 250k TVL or six months; if measured
LVR at 50 bps is far below the bound, narrow back toward
25 bps and return the toll to the user. (3) The
amm_rate cadence/latency specification and who pays for
re-centring. (4) Claim payout design for the split, and
the breaker swap-pause decision, still the owner's.

**Implemented with the decision.** prototype/amm.py:
GENESIS_SS_AMPLIFICATION = 25, GENESIS_CL_RANGE_BPS = 50,
split 80/20/0, and genesis_params_for_volatility();
bound_amm.py, composed.py and insurance.py mirror the
defaults and allocation. Explicit genesis terms still
override and replay as themselves, so pools journaled
under section 7 values are unaffected. Allocation is
accounting claims only: no claim payout is designed and
withdraw never pays fees. Emulation only: no token, no
deployment, no real funds.

## 9. Genesis reserve split: CL 50% / stableswap 50%

Decided 2026-12-16 by the council (risk, LP/insurance
economics, user cost, adversarial) under the same
delegation as sections 7-8: the owner reviews the
result, the council decides. This closes reopening
gate 1 of section 8 -- the sub-pool reserve split was
the one genesis term still caller-supplied without a
default, and section 8's numbers were all priced at an
assumed 50/50. Reversible by the owner at any time
before Phase 2 deployment, like every decision above.
The breaker swap-pause question was again not delegated
and stays open in DECISIONS_PENDING.md; nothing here
decides it.

**Decision.** Genesis default: the CL sub-pool takes
**50% of the genesis reserves of each currency**, the
stableswap sub-pool the other 50%
(`prototype/amm.py`: `GENESIS_CL_RESERVE_SHARE_PERCENT
= 50` and `genesis_reserves(total_base_cents,
total_quote_cents, cl_share_percent=50)` returning
`(cl_base, cl_quote, ss_base, ss_quote)`, CL leg
floored per currency, exact remainder to stableswap,
so the legs sum to the totals exactly). The share is
the same for every pair: the volatility-scaled range
of section 8 is what holds the LVR bound roughly
constant across pairs, so the split does not need a
second scaling dial. It is a genesis default, not a
live-pool invariant -- flow, deposits and withdrawals
move the realised split -- and an explicit caller
split still overrides and replays as itself, because
the constructor and the journal record the four
reserve amounts, not the share.

**Evidence.** `simulate.py` "Reserve-split sweep": the
decided terms held fixed (A = 25, range 50 bps, US$ 1M
TVL, oracle 1.08, fee 5 bp), only the CL share varied.
Criteria were fixed before the vote: normal user cost
against the 20 bp mint/redeem backstop, LP adverse
selection (expected toxic profit per stale-centre
event; annualised LVR upper bound, vol 8%, 15-minute
centre lag, same method as section 8), the EUR 400k
tail (legitimate exit at a correct centre -- the
mint-paused price -- and attacker profit at a 500 bp
centre error), CL capacity, and simplicity.

| CL share | cost 50k (bp) | cost 100k (bp) | cost 200k (bp) | CL max fill (EUR) | toxic/event, sigma 10 bp (US$) | LVR bound (% TVL/yr) | tail 400k legit (bp) | tail attacker @500 bp (US$) |
|---|---|---|---|---|---|---|---|---|
| 10% | 28.23 | 30.24 | 73.96 | 46,412 | 2.06 | 0.308 | 396.5 | 4,470 |
| 20% | 18.42 | 28.38 | 49.38 | 92,824 | 4.11 | 0.623 | 321.2 | 7,722 |
| 30% | 13.95 | 22.89 | 33.84 | 139,236 | 6.17 | 0.940 | 251.1 | 10,751 |
| 40% | 11.72 | 18.42 | 28.84 | 185,648 | 8.23 | 1.248 | 187.5 | 13,500 |
| **50%** | **10.37** | **15.74** | **26.46** | **232,059** | **10.29** | **1.561** | **131.9** | **15,904** |
| 60% | 9.48 | 13.95 | 22.89 | 278,471 | 12.36 | 1.870 | 86.1 | 17,882 |
| 80% | 8.36 | 11.72 | 18.42 | 371,295 | 16.50 | 2.495 | 32.9 | 20,180 |

(EUR 10k costs, same sweep: 10.37 / 7.69 / 6.79 /
6.34 / 6.08 / 5.90 / 5.67 bp. The 50% row reproduces
section 8's composed numbers exactly, as it must.)

**Votes (2-1-1 for 50%).** LP/insurance economics and
adversarial for 50%; risk for 40%; user cost for 60%.

- **Economics (50%).** 50% is the knee of both curves
  that pay the LP. Below it, user cost crosses the
  backstop at sizes the pool exists to serve -- at 30%
  EUR 100k already costs 22.89 bp, so that flow routes
  to mint/redeem and the fee pool the LVR bound is
  compared against never materialises. Above it, the
  LVR bound closes on the LP's fee share: at 50x
  annual volume gross swap fees are 2.50% of TVL and
  the LP's 80% share 2.00%, against bounds of 1.561%
  (50%), 1.870% (60%) and 2.495% (80%, past the LP
  share and level with the whole gross pool). 50%
  keeps a real margin on both sides: EUR 100k at
  15.74 bp, 4.26 bp under the backstop, and 0.44% of
  TVL/yr of fee cover above the LVR bound at 50x
  volume.
- **Adversarial (50%).** Every column is monotone and
  near-linear in the share -- there is no measured
  optimum in this grid, only a choice of which side to
  err on, and a finer grid would manufacture precision
  the model does not have (unmeasured lag, fixed
  volume). 50% is also the split section 8's A/range/
  fee evidence was priced at, so adopting it keeps
  that record true of the genesis pool instead of
  silently re-basing it; and it is the only share a
  future reader can verify at a glance. Recorded
  objection, accepted: half the reserves sit in a
  fallback leg that normal flow rarely touches, which
  is capital the CL leg could quote with -- that is
  the price of the tail exit below, stated plainly.
- **Risk (40%, dissent).** The LVR bound falls to
  1.248% and the 500 bp tail extraction to US$ 13,500,
  while EUR 100k still beats the backstop (18.42 bp).
  Answered: the margin there is 1.58 bp, which drift,
  an unbalanced sub-pool or a smaller launch TVL
  erases, and CL capacity (EUR 185,648) no longer
  absorbs a EUR 200k trade inside the range; the
  legitimate mint-paused EUR 400k exit also worsens
  from 131.9 to 187.5 bp. If measured centre lag after
  launch is far above the 15-minute assumption, 40%
  is the first retest.
- **User cost (60%, dissent).** EUR 100k falls to
  13.95 bp and the legitimate tail exit to 86.1 bp --
  the stressed exit is exactly when the user has no
  backstop. Answered: 60% buys that with an LVR bound
  (1.870%) within 0.13% of TVL/yr of the LP's whole
  fee share at 50x volume, so a volume shortfall or a
  longer lag puts the LP underwater and the depth the
  user is exiting through disappears; and even 60%
  still loses to the backstop at EUR 200k (22.89 bp),
  so it does not actually win the large-trade flow it
  pays for. If launch data shows the tail is mostly
  legitimate breaker exit and measured LVR is far
  below the bound, 60% is the first retest -- the same
  condition that reopens A in section 8.

**Limits of this evidence.** The section 8 limits
apply unchanged: the annualised LVR is an upper bound
(attacker exploits every lag opportunity against a
freshly re-centred pool, zero external spread,
unlimited attacker capital, free re-centring, a centre
lag nobody has measured), and volume is held fixed
while the price worsens, which flatters the low shares
(their worse prices would in reality route flow to the
backstop) and penalises none. One pool size (US$ 1M),
one oracle rate (1.08), one tail shape (a single
EUR 400k sale), balanced sub-pools at genesis; the
split's interaction with drift, deposit allocation and
re-centring over time is not simulated. The decision
is a robustness choice at the knee of two monotone
curves, not a measured optimum.

**Reopening gates.** (1) Measured centre lag, LVR,
volume/TVL and trade-size mix from genesis, with the
mandatory review of A/range/split/fee-split together
at US$ 250k TVL or six months (section 8 gate 2): lag
far above assumption retests 40%, LVR far below the
bound with a mostly-legitimate tail retests 60%.
(2) The breaker swap-pause decision, still the
owner's: if swaps pause in a breaker, the mint-paused
tail exit this split prices is partly designed away
and the user-cost dissent weakens; if they continue at
a stale centre, the risk dissent strengthens.
(3) Claim payout design and the amm_rate cadence/
latency specification (section 8 gates 3-4), unchanged.

**Implemented with the decision.** `prototype/amm.py`:
the constant and `genesis_reserves()` above, with
strict validation -- positive integer totals, integer
share in [1, 99] (0 and 100 refused: each would zero
one sub-pool, and a hybrid pool with an empty leg is
not this design), and any split whose flooring would
zero one of the four legs refused whole. Constructor,
journal format and existing pools are untouched: the
four amounts are the genesis terms, however the caller
derived them. `bound_amm.py`, `composed.py` and
`router.py` are deliberately not touched: bound and
composed `open`/`open_pool` already take the four
amounts as explicit journaled terms, so a caller
computes them with `amm.genesis_reserves()` and passes
them in -- a pass-through would duplicate the helper
in two more signatures and, if journaled, change the
evidence shape for no new information; the router
routes swaps and has no genesis to split. The stale
header line claiming the composed keeper does not yet
expose LP (it does, since the composed-LP round) is
corrected in the same change. Emulation only: no
token, no deployment, no real funds.

## 10. Swaps during a circuit breaker: pause until a stress-tier re-centring

Decided 2026-12-16 by the council (risk, LP/insurance
economics, user cost, adversarial) under the owner's
delegation of this smaller decision the same day
(decision 4 of DECISIONS_PENDING.md, whose options and
recommendation are the material voted on). Votes 3-1 for
pause-until-re-centring, risk dissenting for a full-hour
pause; the LP-deposit sub-question was unanimous.
Reversible by the owner at any time before Phase 2
deployment, like every decision above.

**Decision.** While a circuit breaker is active, AMM
swaps pause until the pool centre is booked at the
stress 6-of-7 tier during a breaker, and resume for at
most the breaker's own hour from that booking
(`prototype/bound_amm.py`:
`BREAKER_CENTRE_MAX_AGE_SECONDS = 3600`, the whitepaper's
one-hour mint pause). Precisely, quote/swap/deposit take
the same `breaker_active` keeper context every booking
takes, plus `now`, and refuse during a breaker unless
the current centre's consumed booking was itself made
with `breaker_active` -- which the booking rule only
allows at the stress tier for `amm_rate` -- within the
last hour. A centre booked in an earlier breaker does
not carry into a later one; once the breaker clears,
trading resumes on the same centre with the mint
backstop restored. LP deposits pause under the same
gate: shares priced at a stale centre are a synthetic
swap at that price, diluting existing LPs. Withdraw and
both fee claims never pause: they price nothing (a
proportional reserve slice, fees already accrued), and
refusing them would trap exit and earned fees behind
the breaker. The router quotes the AMM leg under the
same context, so a paused pool is the recorded AMM
refusal and the backstop -- whose mint leg the breaker
also pauses -- is chosen or refused on its own recorded
verdict, never silently replaced by the paused pool.
The context is journaled on every swap/deposit entry
(bound, router and composed journals) and re-judged on
replay against the centre booking the journal consumed;
pre-decision entries without the context fields load as
the historical record they are.

**Evidence.** Sections 8-9's numbers, no new simulation:
at 50x annual volume the LP's 80% fee share is 2.00% of
TVL/yr against a 1.561% LVR upper bound -- 0.44% of
TVL/yr of margin -- while one 500 bp centre-error tail
event extracts US$ 15,904 from a US$ 1M pool (1.59% of
TVL, about 3.6 years of that margin), with minting
paused removing half the arbitrage that bounds pool
deviation and the insurance fund covering the holder's
peg, not LP drain. Continuing at the stale centre is an
uncompensated drain subsidy, and a keeper could delay
re-centring for a confederate to drain first. Pausing
for the full hour protects equally but charges users
the whole hour even when a fresh signed centre exists
in minutes, needs breaker start/end state this layer
does not hold, and -- decisive for the adversarial
member -- reopens on the same stale centre if nobody
re-centred. Pause-until-re-centring ties the pause to
the actual defect, reuses the tier rule re-centring
already requires during a breaker, and its resumption
event is already in the journal and replay-verifiable;
no new signal is invented.

**Votes (3-1).** LP/insurance economics, user cost and
adversarial for pause-until-re-centring; risk for the
full-hour pause.

- **Economics.** The margin arithmetic above: one tail
  event consumes years of LP fee cover, and the fund
  does not cover LP loss. The full-hour pause sacrifices
  fees and exit after a fresh centre is available, for
  no added protection.
- **User cost.** Continuing charges the user a wrong
  price with no ceiling (the 20 bp backstop is paused
  with minting) and destroys the depth users exit
  through; the legitimate breaker exit is already
  expensive (EUR 400k at 131.9 bp at a correct centre),
  so the pause should last only until the defect is
  fixed, with redeem/settlement open at the raised tier
  throughout. A deposit is not an urgent exit and is
  priced at the stale centre, so pausing it costs
  almost nothing.
- **Adversarial.** Continuing is indefensible (drain
  subsidy plus keeper-delay attack); the full-hour pause
  protects by the clock, not the defect, and reopens
  stale; pause-until-re-centring is the only option
  implementable without a new signal. An open deposit
  would be a synthetic stale-price swap, so it pauses
  too. Residual, recorded: the keeper context is
  keeper-supplied, so a keeper can suppress the pause by
  lying about the breaker or censor by withholding the
  re-centring -- the booking ledger's known policy-not-
  L1-lock limit, with the lie journaled as evidence --
  and a 6-of-7 five-minute TWAP in a crash can still
  book a lagging centre, contained but not zeroed by
  A = 25 and the 50 bp range.
- **Risk (full-hour pause, dissent).** A stress
  re-centring fixes the centre for an instant, but the
  breaker signals a regime where it goes stale again in
  minutes, the `amm_rate` cadence/latency has no measured
  SLA yet (section 8 gate 3), and minting stays paused
  the whole hour; the cost of pausing is bounded (one
  hour without the pool path, settlement/redemption and
  withdraw/claims open), while one 500 bp error costs
  about 80% of a year of LP fee share. Answered: the
  one-hour centre-age bound re-pauses if the breaker
  outlasts the booking, and the reopening gate below is
  exactly risk's test -- measured re-centring latency
  and centre error under stress.

**Reopening gates.** (1) If launch/testnet data show the
6-of-7 re-centring routinely does not book within the
breaker hour (the pause becoming long censorship, i.e.
the full-hour pause in fact without its bound), or
measured centre error during breakers is systematically
far below the 50 bp range with the tail mostly
legitimate exit, retest the full-hour pause or
continuing, with measured LVR, at the mandatory
US$ 250k TVL / six-month review (section 8 gate 2).
(2) The `amm_rate` cadence/keeper-pay specification
(section 8 gate 3) now also carries swap availability
during breakers: whoever pays for re-centring is paying
to reopen the pool.

**Implemented with the decision.** `bound_amm.py` (the
gate, `centre_trusted` reporting, journaled context,
replay re-judging, legacy entries loading),
`router.py` (AMM leg quoted and executed under the
caller's breaker context, context journaled, legacy
entries loading) and `composed.py` (`deposit_pool`
context, `quote_swap` context, requote under the
recorded context, legacy deposits loading). Withdraw
and both claims are deliberately ungated. Emulation
only: no token, no deployment, no real funds.

## 11. Re-centring cadence: 25 bp trigger, 24 h maximum centre age

Decided 2026-12-16 by the internal council (three votes;
dissents recorded below). This closes the cadence half of
the item section 10 left open -- how often `recentre()`
is called. Who pays the keeper was left open here -- no
funding source is invented in this section, and the
decided 80/20/0 fee split (section 8) is unchanged; it
was decided later the same day in section 14, and
cadence enforcement in section 15.

**Decision.**

- **Soft trigger.** Re-centre when the centre-vs-oracle
  deviation reaches clamp(50% of the CL half-width,
  15 bps, 50 bps) -- 25 bps at the genesis 50 bps
  half-width. The trigger scales with the range the
  section 8 volatility rule sets, floored so a narrow
  pool does not pay the keeper to chase noise and capped
  so a wide pool does not sit stale.
- **Maximum centre age 24 hours**, a hard deadline: a
  centre that old is refreshed however quiet the market,
  and the fees guard below never defers it.
- **Minimum interval 30 minutes** between ordinary
  re-centrings, so one move does not pay the keeper
  twice.
- **Fees-vs-cost guard.** A soft-trigger re-centring is
  deferred while fees accrued since the last booking are
  below the estimated keeper cost. The guard never
  defers the max-age deadline or the hard override.
- **Hard override.** Deviation at or past min(50 bps,
  75% of the half-width) -- 37.5 bps at genesis -- is
  due at once, ignoring the guard and the minimum
  interval: the centre is most of the way to the edge of
  its range.
- **Breaker.** No routine re-centring. Only a
  stress-tier booking is due: immediately if the current
  centre was not booked during this breaker, and as a
  refresh if a centre booked during the breaker is at
  least 1 hour old or has drifted to the soft trigger,
  ignoring guard and interval. This reconciles with
  section 10: a stress centre inside its hour is what
  unpauses swaps, so the cadence maintains exactly that
  and nothing routine on top.

**Measurement.** Seeded GBM, 5-minute steps, 30 days,
annualised volatility 5/8/15% (recentres/day, mean
deviation, share of time past 25 bps). Decided trigger
25 bps with 24 h max age: vol 5% 1.5/day, 7.7 bps, 0%;
vol 8% 2.6/day, 8.5 bps, 0%; vol 15% 7.6/day, 8.9 bps,
0%. A 4 h max age imposes a floor of 6 recentres/day
even in calm markets (vol 5%, trigger 25: 6.0/day for a
5.4 bps mean deviation). A 15 bp trigger at vol 15%
costs 19.7/day for a 5.6 bps mean deviation; a 50 bp
trigger with 4 h max age at vol 15% re-centres 6.4/day
yet leaves the centre past 25 bps 17.1% of the time
(mean deviation 13.8 bps). At vol 8%, trigger 15 with
4 h max age is 8.5/day, 5.1 bps. Honest limit: GBM has
no jumps, no weekend gaps and no booking latency; the
hard override and breaker rule exist for exactly what
the simulation cannot show. The reproduction in
`simulate.py` (seed 20261216, deviation sampled after
judging, minimum interval applied to the decided
policy) lands on the same ordering and near-identical
numbers, with one visible difference: at vol 15% the
30-minute minimum interval lets the centre sit past
25 bps for 0.03% of steps rather than exactly 0%.

**Votes.** The 50%-of-half-width fraction was unanimous.
Maximum age 24 h carried 2-1, the dissent preferring
12 h against heartbeat gaps and weekend staleness --
answered by the trigger and hard override bounding
deviation, not age, while the market moves, and by the
reopening gates below if testnet booking latency says
otherwise. Minimum interval votes were 15/30/60
minutes; 30 is the median. One vote preferred
min(25 bps, 50% of half-width) as the trigger; the
clamp's 15 bps floor and 50 bps cap carried 2-1. On
breakers, one vote wanted active hourly maintenance;
the other two suspended routine re-centring, and the
stress-tier rule above is the synthesis: maintenance
only where section 10 makes it load-bearing.

**Reopening gates.** Retest this cadence against
testnet data -- measured booking latency for
`amm_rate` rounds, realised LVR against keeper cost,
and centre error during breakers -- at the mandatory
US$ 250k TVL / six-month review (section 8 gate 2),
together with the keeper-pay specification (section 8
gate 3, decided in section 14) and partial cadence
enforcement (section 15, whose reopening gate is the
same review): whoever pays for re-centring is
paying to reopen the pool during breakers (section 10),
and the fees guard's cost estimate needs a measured
keeper cost to be more than the cap proxy section 14
adopted.

**Implemented with the decision.**
`prototype/recentre_policy.py`, a pure judge (exact
Fraction deviation and thresholds, strict input refusal,
no journal) with hand-computed boundary tests, and the
GBM reproduction in `simulate.py`. It is now wired into
the keeper path as an advisory judgement
(`BoundAmm.recentre_due()`, mirrored as
`ComposedKeeper.pool_recentre_due()`): the pool derives
the centre, half-width, centre age and
booked-during-breaker flag itself, and the caller
supplies only the current oracle rate, `now`, the
breaker flag and the optional fees/cost pair. At this
decision the wiring enforced nothing -- `recentre()`
did not consult the judge, because refusing an early
re-centring was not decided, and judgements are not
journaled. Keeper pay was decided in section 14 and
partial cadence enforcement in section 15, both
2026-12-16; the advisory accessor remains as above.
Emulation only: no token, no deployment, no real funds.

## 12. In-kind insurance balance: counts zero, never converted

Decided 2026-12-16 by the internal council (risk, fund
economics, adversarial) under the delegated technical
decision method of the same day. Votes 3-0 on both questions: count zero, no
conversion; no dissent.
Reversible by the owner at any time before Phase 2
deployment, like every decision above.

**Decision.** The segregated in-kind cents (the pool's
insurance slice paid in the insured currency's own
token, credited by `credit_in_kind`) count **zero**
toward coverage and toward the 500 bps (5%) fund
target -- not face, not any haircut -- and there is
**no conversion** of in-kind cents into sats, at a
caller price, at an oracle price, or by redeeming and
burning supply. The balance is spent only in kind, in
the same currency, by the existing `draw_in_kind`.
The official figures are `decided_coverage_bps` (sats
fund only), `coverage_target_met` and
`coverage_shortfall_bps` against the 500 bps target,
and `in_kind_counted_cents`, always 0; the hypothetical
face accessors (`in_kind_coverage_bps`,
`coverage_bps_including_in_kind`) remain reporting
only and gate nothing. No conversion API exists, so
there is no recipient, dust, rounding, cadence or
authorization to specify for one.

**Measurement.** Exact integer arithmetic, reproduced
in `simulate.py`: supply EUR 10,000,000
(1,000,000,000 cents), sats fund worth 300 bps,
in-kind face 200 bps. Counting face declares exactly
500 bps -- target met; a 50% haircut declares 400 bps.
Under a depeg of the same currency the in-kind value
falls with the insured asset (wrong-way risk): true
coverage at a 5/10/25/50/90% depeg is
490/480/450/400/320 bps, so face overstates by
10/20/50/100/180 bps and even the 50% haircut
overstates by 80 bps in the 90% tail the fund exists
for. True assets cover only 98/48/18/8/3.6% of the
peg-restoration shortfall (depeg x supply) at those
depegs, so counting in-kind mostly manufactures
confidence. Declaring the target met on face can also
stop or reopen sats accumulation 200 bps early: at
insurance inflows of 5/10/20/50 bps of supply per
year that is 40/20/10/4 years of sats never
accumulated. Conversion is worse than counting:
converting at face during a 10/25/50% depeg extracts
an excess of 20/50/100 bps of supply from vault
collateral (first-mover socializing the loss), a
caller price understated by 10/25% credits
11.11/33.33% more sats, and redeem-burn lifts
coverage to 510 bps by shrinking the denominator
(supply 980M cents, target 49M) without adding a sat
-- while the fund's tokens belong to no vault, so the
burn would extinguish some vault's debt arbitrarily
or strand its collateral. Floor dust is the only
conversion cost batching fixes (2.47% converting
1 cent at BTC EUR 97,531, ~0 at 20M cents); it fixes
none of the above.

**Votes.** Unanimous (3-0) on both questions.

- **Risk.** The in-kind balance is the insured
  currency's own liability -- perfect wrong-way risk:
  it is worth least exactly when the fund is called.
  Face counting declares the target met and can skip
  200 bps of sats accumulation (4-40 years of inflow);
  a 50% haircut still skips 100 bps and overstates the
  tail by 80 bps at a 90% depeg, while a tail-calibrated
  haircut would count ~20 bps -- complexity and gaming
  surface for nothing. Conversion at a caller/oracle
  price credits unbacked sats or extracts collateral
  first-mover; redeem-burn must extinguish some vault's
  debt arbitrarily. Spend in kind only.
- **Fund economics.** Face and haircut are disclosure,
  never a gate input: the haircut is the same error at
  smaller scale, calibrated arbitrarily to a 50% depeg
  (at 400 bps face it would meet the target with
  300 bps in sats while true coverage at a 90% depeg
  is 340 bps). Zero keeps the split accumulating until
  500 bps exist in sats; the in-kind is not lost --
  segregated, disclosed and spendable in kind, and
  when it pays an obligation that would have been paid
  in sats the benefit is realized then. Redeem-burn is
  the only economically legitimate conversion in
  principle, but not now: no vault allocation, no
  proved debit invariant, and face redemption during a
  depeg reproduces the same extraction. Revisit if
  in-kind face exceeds 500 bps or sits persistently
  unused, under the gates below.
- **Adversarial.** Face counting lets an attacker fill
  the fund with the protocol's own token instead of
  external collateral and stop the fee split; a caller
  price understated 25% credits 33.33% more sats;
  oracle-face conversion during a depeg is a
  first-mover drain; redeem-burn manipulates the
  denominator to 510 bps without adding a sat. Zero
  counting and no conversion cost visible inefficiency
  -- idle in-kind, longer accumulation -- never
  solvency. Batching fixes dust, nothing else.

**Reopening gates.** (1) Conversion returns only with
sats actually received before any credit -- a real
sale settled into the fund, in which case what counts
is the sats received, not the in-kind -- or a burn
with specified, proved pro-rata extinction of vault
debt and no windfall -- sats credited exactly equal
to collateral debited, supply consistent after the
burn, a pre-registered health gate (never during a
relevant depeg, never caller-chosen), a minimum batch
that makes floor dust negligible (economics proposed
10,000 cents), and rule-based cadence/authorization
with no caller price parameter; practical trigger to
revisit: in-kind face above 500 bps or persistently
unused in kind. (2) Counting returns only if
the in-kind balance becomes a claim on segregated
sats, at which point it is sats; realized same-currency
payouts under stress could at most support a low cap
at the worst realized value, never face. (3) Who
authorizes a `draw_in_kind` and what same-currency
obligation it pays stay open, the same governance
question `draw` already carries; nothing here decides
keeper pay or LP attribution.

**Implemented with the decision.** `insurance.py`
(`IN_KIND_COUNTED_PERCENT = 0`, the four decided
accessors above, hypothetical accessors relabelled as
face-size reporting), `composed.py` (the same four
mirrored via `_report`), the measurement in
`simulate.py` with literal asserts, and hand-computed
tests (55 fund sats = 4 bps of a 10,000-cent supply;
500 in-kind cents = 504 bps hypothetical face sum,
target still not met, shortfall still 496 bps).
Journal shapes are unchanged -- this is reporting
semantics, no new transition -- so legacy journals
load exactly as before. Honest limit: in-kind may sit
idle or evaporate in a depeg, accepted because it was
never counted as coverage. Emulation only: no token,
no deployment, no real funds.

## 13. Unallocated-half LP slice: fee-per-share attribution in sats

Decided 2026-12-16 by the internal council (risk, fund
economics, implementation) under the delegated
technical decision method of the same day. Votes 3-0,
no dissent. Reversible by the owner at any time before
Phase 2 deployment, like every decision above.

**Decision.** The LP slice of the unallocated half of
mint/redeem fees (80% of 5 bp = 4 bp of notional,
section 8) is attributed to individual pool holders
by a fee-per-share accumulator **in sats, credited at
the mint/redeem event** (option B), implemented in the
composed keeper only. Snapshot-at-claim and
collective-until-rollup are rejected (measurement
below).

**Measurement.** Section 8 scenario, reproduced in
`simulate.py` with literal asserts: pool TVL
US$ 1,000,000, mint plus redeem flow
US$ 20,000,000/yr, so the slice is US$ 8,000/yr =
0.80% APR, on top of 2.00% swap-fee LP APR -- 2.80%
total attributed, 2.00% realized if the slice stays
collective until a rollup, with the just-in-time
premium growing as the unattributed balance does.
Under snapshot-at-claim a flash deposit of 9x the
pool (US$ 9,000,000) just before the snapshot holds
90% of the shares and captures US$ 7,200 of the
US$ 8,000 accumulated; incumbents who carried the
pool all year split US$ 800, and an LP who exited
before the snapshot receives 0. Under the accumulator
the same late deposit is charged reward debt at the
current index and its claimable from past flow is
exactly 0. Wash mint/redeem cannot farm the slice: a
round trip pays 20 bp of notional in fees (10 bp mint
+ 10 bp redeem; US$ 2,000 on US$ 1,000,000) and
recaptures at most 8 bp (the 4 bp LP slice of each
leg; US$ 800), and that only as sole LP -- net
negative before stability and other costs.

**Design (implementation vote: the composed variant).**
State lives only in `composed.py` -- `insurance.py`
learns no shares, `amm.py` learns no sats. Per
currency: a sats-per-share index at scale 10^18,
reward debt / settled / paid per known holder (the
genesis holder and every depositor, surviving a full
exit). Every mint/redeem applied through the composed
keeper -- direct, or a backstop swap's redeem and
mint legs -- credits the increment
`split(credited_after).lp - split(credited_before).lp`
of that currency's unallocated half to the index over
the open pool's `total_shares`, locked genesis shares
included, their portion stranded as in the swap fees.
With no open pool containing the currency (pre-pool
or out-of-pair), the increment goes to an exact
unattributed bucket per currency: never
retro-attributed, never blocking the mint/redeem,
never attributed to another pair. `open_pool`
registers the genesis holder at zero debt;
`deposit_pool`/`withdraw_pool` settle pending accrual
before adjusting debt, mirroring `amm.py`, so a late
depositor earns zero of the past and an exited holder
keeps the claim. No existing journal entry changes
shape and the attribution state is never serialized:
replay recomputes index/debt/settled/paid in journal
order from the insurance `mint_fee`/`redeem` slices
and bound genesis/deposit/withdraw slices each
composed entry tiles. Payout is
`claim_unallocated_lp_for(holder, currency)`: the
holder's whole claimable, no amount argument,
unknown/malformed holder, unknown currency or zero
claimable refusing whole and journaling nothing,
through an internal partial claim in `insurance.py`
validating `0 < amount <= claimable` in the unchanged
`unallocated_lp_claim` shape (a legacy full-slice
claim, amount == claimable, stays valid). The caller
receives no sats: claimable moves to that holder's
paid ledger, the identity is a caller assertion, and
real sats transfer awaits authenticated
identity/rollup (risk vote; keeper/HP precedent).
The collective `claim_unallocated_lp(currency)` is
restricted to the exact unattributed bucket only: it
never sweeps a holder's claimable, and never the
locked-genesis/index-dust residual, because index
dust can still attribute to holders on later flow --
sweeping it would pay the same sats twice. With no
pool ever opened the bucket is the whole outstanding
slice, so the legacy collective claim is unchanged
there. Conservation per currency is exact: cumulative
LP allocation == holder paid total + holder claimable
total + unattributed (exact bucket + locked-genesis/
index-dust residual) + collective paid; equivalently
the insurance outstanding slice == holder claimable
total + unattributed.

**Votes.** Unanimous (3-0).

- **Risk.** Snapshot-at-claim pays whoever holds
  shares at an arbitrary instant, not whoever carried
  the pool while the flow accrued: a 9x flash deposit
  captures 90% and an exited LP gets 0, so the slice
  becomes a timing game around claim events. The
  accumulator pays for shares held at each fee event,
  which is the risk actually borne. Its honest limit
  is payout identity: a claim moves claimable to a
  named holder's paid ledger and the caller receives
  nothing, because nothing here authenticates the
  holder; real sats transfer waits for authenticated
  identity/rollup, exactly as keeper/HP claims do.
- **Fund economics.** The slice is 0.80% of the 2.80%
  LP APR in the section 8 scenario -- too large to
  leave collective: realized APR stays 2.00% and the
  just-in-time premium grows with the unattributed
  balance. Attribution at the event makes the full
  2.80% earnable by the holders present for the flow,
  and wash flow cannot farm it (20 bp paid, at most
  8 bp recaptured). Pre-pool flow belongs to no
  holder who was not there; the exact bucket keeps it
  visible and sweepable without inventing recipients.
- **Implementation.** The composed variant keeps each
  module ignorant of the other's domain and reuses
  proven shapes: `amm.py`'s accumulator discipline
  (settle before share changes, sub-sat remainder in
  the debt), `insurance.py`'s claim entry (partial
  amounts in the same shape), and derived-state replay
  (no serialized attribution, no existing entry shape
  changed, forged claim amounts fail rechained). The
  one deliberate restriction is the collective claim:
  sweeping the locked-genesis/index-dust residual is
  unsafe while dust can still attribute, so only the
  exact bucket sweeps and the residual strands, as
  the swap-fee genesis portion already does.

**Honest limits and reopening gates.** Holder
identity is unauthenticated and no sats move to the
caller; authorization and cadence for holder and
collective claims are unspecified; pre-pool and
out-of-pair increments are never retro-attributed;
the locked-genesis/index-dust residual is stranded
and swept by nobody (revisit only with a proof that
no part of it can still attribute, or a genesis
holder named at open); a legacy journal that opened a
pool, accrued holder-attributed flow by this
derivation and then swept the whole slice
collectively no longer loads composed -- the amount
is not the exact bucket -- rather than double-paying
holders (the insurance journal alone still loads, and
legacy no-pool journals replay identical, collective
claim included). Flow that never used the pool is
still paid to pool holders: that is the section 8
split as decided, recorded with its objection, and
this decision attributes it, it does not re-decide
it. Reopening the split at the fund target remains
section 8 governance.

**Implemented with the decision.** `composed.py`
(derived `_UnallocatedLpAttribution`, hooks on
mint/redeem/backstop legs and open/deposit/withdraw,
`claim_unallocated_lp_for`, the restricted collective
claim, claimable/paid/holders/unattributed/collective
accessors, replay checks), `insurance.py` (internal
partial claim, same journal shape), the measurement
in `simulate.py` with literal asserts, and
hand-computed tests (two equal holders split a 44-sat
increment 21/21 with 2 sats of dust; late depositor
0 of the past; exit keeps 21; locked genesis strands
23; pre-pool bucket 44 swept collectively while the
holder's 44 and 1 dust sat stay). Emulation only: no
token, no deployment, no real funds.

## 14. Who pays the re-centring keeper: the LP,
through a pre-funded bucket carved from the LP slice

Decided 2026-12-16 by the internal council (risk, LP
economics, implementation/adversarial seats,
unanimous). This closes the open item named in
sections 8, 10 and 11 and in DECISIONS_PENDING.md
("who pays that keeper is likewise still open"). It
does not decide who triggers the insurance claim in
production, cadence enforcement (decided later the
same day, section 15), or identity
authentication; those remain open below. Reversible
by a later council with measurement; genesis terms
make the parameters per-pool.

**Decision.** The LP pays, because the LP is the
beneficiary: a stale centre leaks loss-versus-
rebalancing against the LP margin (section 11), the
insurance slice covers the holder peg, not LP loss,
and the protocol slice stays 0 under the section 8
gate. The mechanism is a pre-funded recentre-keeper
bucket carved from the LP slice of swap fees at
accrual time. A bounty is paid only on a due
re-centring, to the keeper recorded at that
re-centring, capped per event; the excess stays in
the bucket as breaker reserve. Pre-funding is the
point: during a breaker swap fees are zero, so
pay-as-you-go from recent fees would fail exactly
when liveness matters most -- the stress-tier
re-centring that reopens the pool (section 10).
Nothing already accrued to LPs is touched
retroactively; the carve applies at accrual, before
the LP fee-per-share accumulator, so LP claimable is
net of the carve from the first swap.

**Terms and mechanism.** Two genesis terms are
journaled at pool open: the keeper carve percent of
the LP slice (default 5) and the bounty cap in quote
cents (default 200). A legacy genesis without these
terms means carve 0 forever for that pool, and legacy
re-centring entries load with keeper None and payout
0; only the exact legacy shapes load without the new
fields. The carve uses cumulative-floor discipline
like `split_fee_amount`: each swap credits the bucket
the increment of floor(cumulative LP allocation x
carve percent / 100) in the fee currency, so rounding
is exact and replay-recomputable and the carve can
never exceed the LP slice that funded it. The bounty
is min(bucket value at the newly booked centre rate,
cap), allocated pro-rata across the bucket currencies
with floor cents, the remainder staying in the
bucket; a bucket worth at most the cap pays whole,
exactly. The bounty is credited to that keeper_id's
claimable bucket, per currency, in kind.
`claim_recentre_keeper_fees(keeper_id)` mirrors
`claim_lp_fees`: it pays the named bucket in kind,
reduces fee balances exactly, refuses whole on a
zero, unknown or malformed keeper, the caller
receives nothing beyond the named bucket, and it is
never breaker-gated. Conservation is exact per
currency: keeper allocation == bucket + claimable +
paid, and the overall fee-balance identity holds
including dust, insurance, protocol and LP net.

**Due gate.** Eligibility gates the payout; at this
decision it never gated the re-centring itself, so a
non-due re-centring still applied, paid 0 and
preserved the bucket. Section 15 later added partial
enforcement: two anti-abuse cases now refuse
pre-booking, everything else still applies as here.
Eligibility is judged in `bound_amm` at re-centring
time from journaled inputs -- the old centre, the
booked round rate, centre age from the booking
ledger's `booked_at`, the breaker flags of the centre
booking and of this booking, and the swap fees
accrued since the centre was booked, derived exactly
from the journaled swaps (re-centring dust is not a
swap fee and is excluded), valued in quote cents at
the newly booked rate -- using `recentre_policy.judge`
semantics: soft trigger, hard override, maximum age
and breaker stress-tier re-centrings are due;
minimum interval, fees-guard deferral, breaker hold
and not-due pay 0. The keeper_id, due reason and
judging inputs are journaled; replay re-judges and
recomputes the payout, so a forged reason, judging
input or payout fails load even if rechained, and a
keeper identity forged in only one journal fails the
composed mirror/slice check. The fees-guard keeper
cost is the genesis bounty cap -- the most the
re-centring can pay, a journaled term, never an
invented caller-supplied price. `keeper_id` is
optional (None pays no bounty, the legacy behaviour);
a malformed value refuses whole before any mutation
or journaling at the amm, bound and composed layers.
Exposed through `bound_amm.recentre(...,
keeper_id=None)` and `composed.recentre_pool(...,
keeper_id=None)`, with the claim through bound and
composed following the `claim_pool_lp_fees` pattern,
journaled by mirror/slice so a bypass fails composed
replay. The router deliberately does not expose it.

**Measurement** (reproduced in `simulate.py` with
literal asserts; council base scenario as corrected by
the 2026-12-17 amendment below: TVL US$ 1,000,000,
gross swap fees US$ 25,000/yr):

| Figure | Value |
|---|---|
| LP slice of swap fees (80%) | US$ 20,000/yr = 2.00% APR |
| Insurance slice of swap fees (20%) | US$ 5,000/yr, fund timeline unchanged 2.17y |
| Carve 5% of LP slice = 4% of swap fees | bucket US$ 1,000/yr |
| Swap LP net | US$ 19,000/yr = 1.90% APR (2.70% with section 13's 0.80% unallocated slice) |
| Re-centrings at 8% vol | 888/yr (the cadence run printed in `simulate.py`: 73 in 30 days) |
| Bucket per re-centring | about US$ 1.13, cap US$ 2.00 |
| Keeper cost US$ 0.10 / US$ 1 / US$ 5 | US$ 88.80 / 888 / 4,440 a yr: covered, covered (by US$ 112), NOT covered |
| US$ 5 scenario | 17.8% of all swap fees; no slice pays it |
| 15% vol (same run, 234 in 30 days) | 2,847/yr, bucket about US$ 0.35/re-centring, fees held fixed |
| US$ 10k TVL, same fee rate | fees US$ 250/yr, bucket US$ 10/yr |

**Amendment 2026-12-17 (B9 independent validation,
council reasoning recorded).** The validation front
re-derived this section's printed numbers from published
literals and isolated two real defects. First, the base
scenario called US$ 35,000 "swap fees": that is both fee
stacks (US$ 25,000 gross swap at 2.50% of TVL, section 8,
plus the US$ 10,000 unallocated mint/redeem half), while
the mechanism decided above carves at swap accrual from
the LP slice of swap fees only -- the code was always
swap-only, so the measurement overstated the bucket by
40% (US$ 1,400 against US$ 1,000), the LP slice, the
insurance slice and every figure built on them, including
sections 16 and 17 below. Second, the re-centring counts
mixed two runs: 949/yr was the council run's 2.6/day
(section 11), scaled by the reproduction run's ratio to
3,042/yr at 15% vol, a count neither run produced; both
counts are now the run printed in `simulate.py` itself,
annualised the same way (888/yr at 8%, 2,847/yr at 15%).
The choice the correction forced -- keep the 5% carve on
the true base, raise it to about 7% to restore
US$ 1,400, or widen the base to both stacks -- was
decided on the numbers, not by preserving the old dollar
figure. Widening the base was rejected: the unallocated
half is sats at the mint/redeem event (section 13), the
bucket is pool cents at swap accrual, and section 12
forbids inventing a conversion between them. Raising the
carve was rejected for now: no measured keeper cost
exists, the US$ 1-per-re-centring scenario is still
covered (US$ 888 against US$ 1,000, a US$ 112 margin --
thinner than the old figures claimed, and stated as
such), the US$ 5 scenario was never covered by any slice,
and the reopening gate below (bucket empty in more than
10% of hard/breaker events at US$ 250k TVL) is exactly
where a measured cost raises the carve or cap. The
genesis default in code (5%, cap 200 quote cents) is
therefore unchanged; what changed is that the documents
now price it honestly. At 15% vol with fees held fixed
the bucket is about US$ 0.35 per re-centring, so a
high-vol pair needs its per-pool genesis carve set with
that arithmetic in front of it, not the major-pair
default assumed sufficient.

**Dissents and rejected alternatives.** Paying from
the insurance slice was rejected as wrong-way money:
the US$ 1-5 cost scenarios are 17.8-88.8% of that
slice and would delay the fund target to subsidize
LP margin. Reopening the protocol slice was rejected:
the section 8 gate (a named budget of roughly
US$ 50k/yr) is not met, and a nonzero protocol
percent would also alter the unallocated mint/redeem
split that shares `split_fee_amount`. Unpaid service
or a roll-keeper cross-subsidy was rejected: there is
no transfer mechanism between sats and cents
(section 12), and breaker availability cannot depend
on goodwill. The LP seat's fixed bounty with a
payable debt, and a 3x hard/breaker multiplier, were
rejected: an unbounded-ish LP liability where the
bucket already bounds the total. The implementation
seat's volatility-scaled carve was deferred to review;
the genesis term already allows per-pool variation.
The risk seat's soft-trigger reserve floor of 10x the
cap was not adopted; the cap-retained excess is the
reserve instead, with the floor noted as a reopening
candidate if breaker bounties starve.

**Reopening gates.** Measured re-centring cost above
the cap, or the bucket empty in more than 10% of
hard/breaker events at US$ 250k TVL over a six-month
review: raise the carve or cap, or reopen the
protocol slice with a named budget -- never raid the
insurance slice. Measured cost at or below US$ 0.10
with the bucket accumulating more than a year of caps:
cut the carve. When the fund reaches the 5% target
and the split reopens toward 100/0/0, the carve
survives inside the LP slice; confirm that explicitly
then. Keeper concentration above 80% with delay
evidence: redesign.

**Honest limits.** Keeper identity is a caller
assertion, not authenticated; authentication awaits
the rollup, the same open item as the roll keeper, so
a keeper identity forged consistently in every journal
cannot be distinguished from a real one. At launch or
near-zero fees the bucket is empty, the payout is 0
and LP self-service is the fallback: re-centring
frequency is vol-driven, not TVL-driven, and at
US$ 10k TVL no fee formula pays. Who triggers the
insurance claim in production remains open, a separate
item. Claim authorization and cadence for the keeper
claim are unspecified beyond the named-bucket whole
claim. Cadence enforcement was undecided at this
decision -- the due judgement bound only the payout --
and was decided partially in section 15. The fees
guard is judged against the cap, not a measured
keeper cost, because
no measured cost exists yet; the reopening gates above
are where a measured cost enters.

**Implemented with the decision.** `amm.py` (genesis
terms, cumulative carve at accrual, bucket/claimable/
paid accounting, bounty at re-centring, whole-bucket
claim, legacy genesis and re-centring shapes, replay
recompute), `bound_amm.py` (due judging from journaled
inputs, judging-input journaling, re-judging replay,
claim mirror), `composed.py` (keeper on
`pool_recentre`, terms on `pool_open`,
`pool_claim_recentre_keeper_fees` by slice, bypass
fails replay; router not exposed),
`recentre_policy.py` (header: the payout gate was
then the judge's one binding use; section 15 added
partial enforcement as the second), the measurement in
`simulate.py` with literal asserts, and hand-computed
tests in `prototype/tests/test_recentre_keeper.py`
(carve 39/40 cents on the two 2,000,000-cent swaps,
cap-binding pro-rata 25/24 of a 79-cent bucket at
rate 1 and 16/16 at rate 2, cumulative rounding
0/0/1/1/1/2, every due reason paying and every
not-due reason paying 0 while applying, forged
reason/input/payout/keeper failing rechained replay,
legacy journals loading unchanged, composed bypass
failing load). Existing claim suites pin the carve to
0 in their fixtures so their hand-computed claim
literals keep testing claim mechanics; the default
carve is covered by the new suite. Emulation only: no
token, no deployment, no real funds.

## 15. Re-centring cadence enforcement: partial,
anti-abuse only

Decided 2026-12-16 by the internal council (risk, LP
economics, implementation seats) under the owner's
delegation of this minor decision to the council. The
question section 11 left open and section 14 repeated:
does `BoundAmm.recentre()` refuse a re-centring the
section 11 judge calls not due, or only refuse its
bounty? Three options: A, full enforcement (refuse
every non-due reason); B, partial enforcement (refuse
only the anti-abuse cases below); C, none (the section
14 status quo). **B carried 3-0.** The scope of B
carried 2-1, dissent recorded below. Reversible by a
later council with measurement, at the reopening gate
below.

**Decision.** `BoundAmm.recentre()` refuses whole,
pre-booking -- `BoundAmmError` raised, the presented
round unburned, nothing journaled in any journal --
iff either:

1. a breaker is claimed and the judge reason is
   `breaker_hold`: the centre was already booked
   during this breaker, is under 1 hour old and has
   not drifted to the soft trigger; or
2. no breaker is claimed, the centre age is inside
   the 30-minute minimum interval (under 1,800s) and
   the deviation is below the hard threshold
   min(50 bps, 75% of the CL half-width) -- 37.5 bps
   at the genesis 50 bp half-width. This covers judge
   reasons `min_interval` and `not_due` inside the
   interval (`deferred_fees` cannot arise there: the
   judge answers `min_interval` first); section 11's
   interval is between ordinary re-centrings, not
   only between paid ones.

Everything else books exactly as before section 15:
due reasons (`trigger`, `hard_deviation`, `max_age`,
`breaker_stress`) apply and pay per section 14; hard
deviation inside the interval and `breaker_stress`
inside the hold window apply; `not_due` and
`deferred_fees` at or past 1,800s apply paying 0 --
LP self-service / voluntary re-centring, the
small-pool fallback section 14 names, is preserved.
Genesis `open()` is untouched; the first re-centring
is judged against the genesis booking context with no
special case. The unbound `amm.HybridAmm.recentre`
and the router are untouched: enforcement lives only
in the bound layer, where the booked centre, its age
and the breaker context are recorded facts. Replay
re-judges both conditions for current-shape entries,
so a forged or rechained non-compliant entry fails
load; legacy pre-section-14 entries are exempt and
load keeper None as before. No new journal fields:
`centre_age_seconds`, the breaker flags, the
fees/cost pair, the old/new rates and the genesis
half-width already recompute both conditions.

**Why not A (full enforcement).** A non-due
re-centring already pays 0 (the section 14 gate), the
centre moves only to a signed 5-minute TWAP rate,
and the rounding dust stays in LP outstanding, so
the unpaid act itself extracts nothing from the
pool. The fees guard is judged against the genesis
bounty cap as a proxy, not a measured keeper cost,
so `deferred_fees` is not evidence a re-centring is
wasteful. A would block LP self-service exactly
where section 14 names it as the fallback: at
US$ 10k TVL, swap fees are about US$ 350/yr and the
keeper bucket about US$ 14/yr, while the US$ 2 guard
is about 2.1 days of fees -- longer than the 24 h
maximum centre age -- so full enforcement leaves a
small pool sitting on a stale centre against an LVR
bound of 1.56% of TVL/yr. And `now` /
`breaker_active` are caller assertions, so A would
bind only honest keepers.

**Why not C (no enforcement).** Unpaid churn is not
free. Each applied re-centring resets the centre-age
and fees-snapshot clocks, sniping an honest keeper's
due-ness, deferring the max-age deadline and
stranding the bucket; it burns single-use signed
rounds; it gives the caller centre-timing
optionality against order flow; and `breaker_hold`
refreshes extend the section 10 one-hour unpause
window indefinitely in sub-hour steps, keeping swaps
open through a breaker on centres the cadence never
called due. B targets exactly those abuses and
nothing else.

**Dissent on scope (risk seat, outvoted 2-1).**
Refuse only the `min_interval` reason, not `not_due`
inside the window. The LP-economics and
implementation seats answered that section 11's
30 minutes is an interval between ordinary
re-centrings, and the judge expresses it only as a
soft-trigger delay because it answers "due?", not
"allowed?" -- a flat re-centring at minute 5 resets
the same clocks as a soft-trigger one at minute 5,
so exempting it would leave the churn C was rejected
for, at zero deviation.

**Risks and honest limits.** A refused attempt
leaves no audit evidence: it raises and journals
nothing, the malformed `keeper_id` / negative-age
precedent; a composed replay still requires
`pool_recentre` to consume a booking, so refusal
cannot be forged into history either. Pre-judging on
the readable rate means a forged-rate round inside
the interval raises the cadence error before its
booking rejection would be recorded. `now` is a
caller assertion fuzzed by the signed TWAP freshness
bound (about 600s), so the interval boundary is
fuzzy by that much. Lying about `breaker_active`
bypasses the `breaker_hold` refusal and can
manufacture a `breaker_stress` bounty -- the
pre-existing section 14 hole, not closed here. A
25-37.5 bp deviation at genesis terms can be refused
for up to 30 minutes, bounded by the hard override.
Griefing at about a 31-minute cadence remains,
self-funded, with the centre staying fresh. Keeper
identity authentication and authorizing the keeper
claim's cadence remain open, as in section 14.

**Reopening gate.** The section 8 gate-2 review
(US$ 250k TVL / six months), with measured booking
latency, centre error in breakers, realised LVR
against keeper cost, and non-due frequency,
round-burning and bounty sniping. Move to A only if
a measured keeper cost replaces the cap proxy AND LP
self-service is no longer the small-pool fallback
(or voluntary re-centrings show measurable MEV/LVR
extraction); relax toward C, or to judge-reason-only
scope, if honest refusals cost more than the
clock-flipping and unpause-extension prevented.

**Implemented with the decision.** `bound_amm.py`:
`_judge_recentre` refactored to judge from (rate,
breaker_active, now) so the live pre-judge, the
apply-judge and the replay re-judge share one path;
`recentre()` pre-judges only on a readable rate with
strict-int `now` and strict-bool `breaker_active`,
falling through to today's booking path otherwise so
malformed-input error precedence is preserved;
`_refuse_cadence_violation` is the section 15
predicate; `_load_recentre` re-judges it for
current-shape entries only. Header and docstrings in
`bound_amm.py`, `recentre_policy.py` (the judge stays
pure; enforcement is the bound layer's) and
`composed.py` updated from advisory/not-decided to
the three wirings: advisory `recentre_due`, section
14 payout, section 15 partial enforcement. Tests in
`prototype/tests/test_recentre_keeper.py`: the
deliberate `min_interval` / `breaker_hold`-applies
tests rewritten to refusal semantics (round unburned,
retry at exactly 1,800s books and pays; drift to the
soft trigger inside the hold window is
`breaker_stress` and pays; flat refresh at exactly
3,600s applies), `not_due` refused inside the
interval and applying paying 0 at 1,800s,
`deferred_fees` applying paying 0 at 1,800s, hard
deviation inside the interval applying (existing),
forged rechained `not_due`-inside-interval and
`breaker_hold` entries failing load, a legacy
inside-interval journal still loading, malformed
context / unreadable rate falling through to the
booking path, and the composed path refusing while
journaling nothing. Incidental fixtures elsewhere
that presented flat rounds inside the interval now
present hard-deviation rounds or wait out the
interval, listed in the slice report. Emulation
only: no token, no deployment, no real funds.

## 16. Insurance-claim trigger: permissionless, unpaid,
keeper piggyback cadence, no enforcement gate

Decided 2026-12-16 by the internal council (risk,
LP/fund economics, implementation/adversarial seats)
under the delegated technical decision method of the
same day. The question sections 8, 10, 11 and 14 left
open: who triggers the pool insurance claim
(`claim_insurance_fees` / `claim_pool_insurance_fees`)
in production, at what cadence, and whether that
trigger is paid. The caller receives nothing -- amount
and destination are fixed by the 80/20/0 split, the
payout is credited in kind to the insurance fund
atomically in composed.py -- so the triggerer is
unpaid today and no caller authorization exists.
**Who, pay and cadence carried 3-0. Rejecting an
enforcement gate carried 2-1**, dissent recorded
below. Reversible by a later council with measurement,
at the reopening gate below.

**Decision.**

1. **Who: anyone, permissionlessly, as today.** No
   designated or authorized claimer is invented, and
   the claim stays callable at any time, in any amount
   outstanding above zero, during a breaker included
   (it prices nothing; refusing would trap fund fees).
   The production duty piggybacks on the re-centring
   keeper process: the keeper that already monitors
   the pool and is paid for its presence through the
   section 14 bucket checks the cadence judge below
   whenever it evaluates a re-centring, and at least
   daily, and triggers the claim when due. Whoever
   executes a `draw_in_kind` claims first if the
   in-kind balance needs the outstanding slice; that
   is a second call, not a coupled transition.
2. **Pay: none.** No bounty, no carve from any slice,
   the caller still receives nothing, and the 80/20/0
   split and the section 14 carve/cap are unchanged.
3. **Cadence: due at 10,000 quote cents of claimable
   value at the booked centre rate, or when the oldest
   unclaimed accrual is 30 days old, whichever first**
   -- judged advisedly by the pure
   `prototype/insurance_claim_policy.py`, wired as
   `BoundAmm.insurance_claim_due()` and mirrored as
   `ComposedKeeper.pool_insurance_claim_due()`. The
   age is a caller assertion (the keeper's wall clock;
   the journals record no claim timestamps and none
   are added). Zero claimable is never due.
4. **No enforcement gate.** A claim below the
   threshold, at any age, still applies exactly as
   before this section, journal shapes and replay
   unchanged, so legacy journals load exactly as
   before and a forged payout still fails replay
   recomputation. The claim is likewise not made
   atomic inside `recentre()` or a roll: the in-kind
   credit lives in composed.py, a zero-outstanding
   claim is common (and refuses whole), roll cadence
   is per-vault maturity unrelated to pool fees, and
   coupling would change recentre's journal shape and
   failure semantics to save one call the keeper
   process can simply make next.

**Measurement.** Section 8/14 base scenario, reproduced
in `simulate.py` with literal asserts: swap fees scale
with TVL at US$ 25,000/yr per US$ 1M (swap stack only,
section 14 amendment), so the insurance slice is
US$ 50/yr at US$ 10k TVL (US$ 0.14/day, about 5.6 cents
per re-centring interval at 888/yr), US$ 1,250/yr at
US$ 250k (US$ 3.42/day), US$ 5,000/yr at US$ 1M
(US$ 13.70/day, US$ 5.63 per re-centring) and
US$ 50,000/yr at US$ 10M (US$ 136.99/day). The US$ 100
threshold binds every 7.3 days at base (50 claims/yr),
every 29.2 days at US$ 250k (12.5/yr -- barely before
the 30-day age rule) and every 0.73 days at US$ 10M
(500/yr); at US$ 10k it would take 730 days, so the
30-day age sweep binds there instead, moving about
US$ 4.11 a month. Delay costs the fund
nothing measurable: the in-kind cents count zero
toward coverage and the 500 bps target and are never
converted (section 12), so an unclaimed slice
understates no coverage figure and delays no sats
accumulation, and the outstanding amount is already
disclosed by `insurance_claimable`; unclaimed cents
sit in the pool fee balance, which withdraw and swaps
cannot touch. The only delay cost is `draw_in_kind`
availability, covered by claiming on demand first.
Pay buys speed nobody needs: at the threshold cadence
a US$ 0.10/1.00 per-claim cost is US$ 5/50 a year at
base -- 0.10/1.00% of the insurance slice, 0.50/5.00%
of the section 14 keeper bucket the piggybacking
keeper already earns -- while a daily cadence costs
US$ 36.50/365 and a per-recentring cadence US$
88.80/888 (17.76% of the slice at US$ 1, the section
14 wrong-way arithmetic again). Funding a bounty from
the insurance slice would divert the fund's own
in-kind cents to pay for moving them; funding it from
the LP bucket would compete with the re-centring
bounty the bucket is sized for (US$ 1.13 accrued per
re-centring against a US$ 2 cap). At US$ 10k TVL the
monthly age sweep costs US$ 1.20/12.00 a year against
a US$ 50 slice and a US$ 10 bucket -- at US$ 1 a claim
the sweep alone exceeds the whole bucket -- so if the
transaction cost is at the high end the keeper stretches the age
sweep or the LP self-serves -- the cadence is policy,
not a gate, precisely because skipping it harms
nothing. Spam is self-funded: zero-outstanding claims
refuse whole and journal nothing, and after the first
cent each further cent of insurance allocation needs
5 cents of cumulative swap fees (allocation at
cumulative fee 1/5/6/10/11 cents is 1/1/2/2/3 cents),
about US$ 100 of swap notional at the 5 bp fee, with
the caller paying its own transaction cost; worst-case
journal growth is therefore proportional to
fee-generating volume, and the honest threshold
cadence journals at most 5 entries per composed claim
(pool, bound mirror, composed, up to 2 in-kind
credits), 250 entries/yr at base.

**Votes.** 3-0 on who, pay and cadence; 2-1 against an
enforcement gate.

- **Risk.** Delay is not a solvency exposure: section
  12 already counts the slice at zero, the fee balance
  cannot leak to LPs or swaps, and the one real need
  -- same-currency cents for a draw -- can claim on
  demand, permissionlessly, during a breaker included.
  Paying from the insurance slice is wrong-way money
  for bookkeeping; paying from the LP bucket raids the
  breaker reserve. Dissent on the gate, below.
- **LP/fund economics.** The beneficiary of a prompt
  claim is nobody in particular: coverage, target,
  LP APR and the fund timeline are all unchanged by
  claim timing, so there is no beneficiary to charge
  as section 14 charged the LP. The threshold keeps
  the swept amount two orders of magnitude above a
  plausible per-claim cost at base (US$ 100 against
  US$ 0.10-1.00), and the age backstop keeps a small
  pool's cents from sitting in the pool indefinitely
  without forcing daily dust claims (US$ 0.14/day at
  US$ 10k) that would cost more than the slice.
- **Implementation/adversarial.** An advisory judge
  mirroring section 11 is the smallest correct
  mechanism: no journal field, no replay change, no
  legacy break, no identity invented, and the value
  is judged exactly (Fraction at the booked centre,
  boundary inclusive) from facts the pool itself
  records. Atomic piggyback inside recentre couples
  bound-layer booking to composed-layer crediting and
  must special-case the common zero-outstanding
  refusal inside a transition whose refusal semantics
  section 15 just settled; policy piggyback gets the
  same cadence with none of that. A gate would need a
  new journal field to be re-judged on replay, and a
  forged entry could simply present the legacy shape
  without it -- cadence enforcement that forgery
  bypasses by omission, bought with a trapped-draw
  failure mode.

**Dissent on the gate (risk seat, outvoted 2-1).**
Refuse claims below a minimum claimable value (the
threshold itself) in the bound/composed layer, so
tiny-claim journal bloat is impossible rather than
merely self-funded, with the age rule as the escape
for small pools. The LP/fund-economics and
implementation seats answered that the escape needs a
judged age the journals do not record, that a
draw-need escape asserted by the caller defeats the
gate against exactly the griefer it targets, that a
wind-down residual below the gate would strand
forever, and that the measured bloat is bounded by
fee volume the caller pays for -- a gate trades a
bounded, self-funded cost for an unbounded
availability failure.

**Risks and honest limits.** The unpaid duty is
production policy, not a code guarantee: if no keeper
runs, the slice waits, disclosed and claimable by
anyone, and only `draw_in_kind` availability is
affected. The keeper bears the marginal transaction
cost of about 70 claims/yr at base against its
section 14 bucket; at small TVL and high transaction
cost that cost can exceed the bucket, and the honest
answer is a stretched age sweep or LP self-service,
as in section 14. The age input is unauthenticated
keeper assertion, advisory only. Who authorizes a
`draw_in_kind` and what same-currency obligation it
pays remain open, the same governance question as
`draw` (section 12); the unallocated-half claims'
trigger, and every attributed claim's authorization
and cadence, likewise remain open at this section --
this section decides the pool insurance claim only
(since decided in section 17).

**Reopening gate.** The section 8 gate-2 review
(US$ 250k TVL / six months), with measured transaction
cost per claim, realised claim latency against the
threshold, `draw_in_kind` usage, and tiny-claim
journal growth against the swap journal. Pay returns
only if the unpaid duty demonstrably is not performed
AND delay has acquired a measured cost (for example
`draw_in_kind` becoming a production path with a
deadline), with the funding slice named first; a gate
returns only if tiny-claim bloat is measured material
against the swap journal, with a replay-judgeable
design that cannot trap a draw.

**Implemented with the decision.**
`prototype/insurance_claim_policy.py` (the pure judge:
threshold 10,000 quote cents, max unclaimed age
2,592,000 seconds, exact Fraction value floored for
reporting, strict-int validation, reasons
`threshold` / `max_age` / `not_due` / `zero`),
`bound_amm.py` (`insurance_claim_due()` deriving
claimable amounts and centre rate from the pool;
header and claim docstring updated from unspecified
to this decision), `composed.py`
(`pool_insurance_claim_due()` mirror; header updated),
`amm.py` (header updated; claim mechanics untouched),
the measurement in `simulate.py` with literal asserts,
and hand-computed tests (pure judge boundary literals
at rates 3/2 and 1/3, age boundary at 2,591,999 /
2,592,000 seconds, malformed-input refusals; bound
and composed wiring with the fixture claimable judged
not due, due by age, judging journaling nothing, the
below-threshold claim still applying and crediting in
kind, zero never due, unopened/no-pool refusal).
Journal shapes are unchanged -- this is cadence
policy, no new transition -- so legacy journals load
exactly as before and forged payouts still fail
replay. DECISIONS_PENDING and PHASE1_PLAN EN+PT
synced. Emulation only: no token, no deployment, no
real funds.

## 17. Attributed claims: permissionless unpaid trigger,
destination binding, advisory cadence, no gate

Decided 2026-12-16 by the internal council (risk,
economics, implementation seats) under the delegated
technical decision method of the same day. The question
sections 13 and 14 and the insurance.py / composed.py
headers left open: for the five whole-bucket claims
whose caller receives nothing -- the executing keeper's
roll-fee remainder (`claim_keeper_fees`), the hedge
provider's stability-fee remainder (`claim_hp_fees`),
one holder's unallocated-LP slice
(`claim_unallocated_lp_for`), the re-centring keeper's
bounty bucket (`claim_recentre_keeper_fees`), and the
unallocated insurance slice into the fund
(`claim_unallocated_insurance`) -- who may trigger them,
what proves the payee, at what cadence, and whether the
trigger is paid. **Carried 3-0.** Reversible by a later
council with measurement, at the reopening gate below.
Section 16 decided the pool insurance claim only; this
section decides the attributed claims and the
unallocated-half claims it left open.

**Decision.**

1. **Trigger: permissionless and unpaid, whole-bucket
   only.** Anyone may trigger any of these claims; the
   caller controls neither amount nor destination and
   receives nothing. There is no bounty: a bounty would
   be a skim/tax on the beneficiary and a farming
   surface. The beneficiary normally self-triggers and
   bears the transaction cost. The unallocated-insurance
   claim, whose beneficiary is the fund, piggybacks
   unpaid on the re-centring keeper process like the
   section 16 pool insurance claim -- with one
   difference: unlike section 16's in-kind cents, which
   count zero toward coverage and never convert
   (section 12), these sats count toward coverage once
   claimed, so this cadence is not stretched the way a
   zero-counting slice could be.
2. **Authentication binds identity to payout
   destination on the rollup, not the per-claim
   trigger.** The identity ultimately is the
   destination/pubkey bound at or before the first
   credit. Registration or change needs a
   domain-separated signature from the identity key plus
   proof of control of the new destination, under a
   timelock/two-step change with cancellation; claims
   during the window pay the old destination. If no
   destination is bound, a production attributed claim
   refuses and the amount stays claimable -- it never
   moves to the paid ledger and never to the triggerer.
   Unattributed (None) buckets have no payee, are never
   the triggerer's, and stay until bound or governance
   decides; legacy string buckets are paid-ledger-only
   until bound via an earning credential, retroactively
   unprovable. A recipient-set minimum/opt-out is an
   allowed production preference, not a protocol gate.
3. **Cadence: advisory, no gate.** Due at the threshold
   OR at the maximum unclaimed age, whichever first; a
   claim below the threshold, at any age, still applies
   exactly as before this section, journal shapes and
   replay unchanged. Thresholds are per unit, with no
   conversion invented: **100,000 sats** for the sats
   claims (0.001 BTC; US$ 47.50 at the paper's
   US$ 47,500 level, US$ 90 at the US$ 90,000 design
   base -- around the economics seat's US$ 50, where a
   US$ 0.10-1.00 claim cost is 0.2-2%) and **5,000
   quote cents** for the re-centring keeper's cents
   valued at the booked centre. Maximum age **30 days**
   for keeper / hedge-provider / re-centring-keeper /
   unallocated-insurance; a **365-day reminder** for the
   unallocated-LP holder, because dispersed small
   holders forced monthly would burn over 12% (below).
   The age is a caller assertion: the journals record no
   timestamps and none are added, because the judge is
   advisory. Zero claimable is never due, however old.

**Measurement.** Section 8 base scenario (US$ 1M TVL),
reproduced in `simulate.py` with hand-literal asserts.
Roll keeper: the remainder is 0.5 bp of rolled
collateral (section 5), so weekly rolls accrue
US$ 2,600/yr and US$ 50 in 7.02 days. Hedge provider:
80% of the 3% stability fee is US$ 24,000/yr in total,
lumpy at redeem; a 10% share is US$ 2,400/yr, US$ 50 in
7.60 days. Re-centring keeper bucket: US$ 1,000/yr
(section 14 as corrected), US$ 50 in 18.25 days,
US$ 83.33/month.
Unallocated half (US$ 20M/yr mint-plus-redeem flow,
section 13): the LP slice is US$ 8,000/yr in total -- a
10% holder accrues US$ 800/yr (US$ 50 in 22.81 days), a
1% holder US$ 80/yr (228.13 days), a 0.1% holder
US$ 8/yr, whose 12-month accrual is US$ 8 and a US$ 1
claim 12.5% of it, which is why the holder rule is a
365-day reminder and not the 30-day rule -- and the
insurance slice is US$ 2,000/yr (US$ 50 in 9.13 days,
40 claims/yr, 30-day accrual US$ 164.38; the unpaid
piggyback costs US$ 4-40/yr at US$ 0.10-1.00 a claim
against the US$ 1,000 bucket the keeper already earns).
Monthly professional amounts: roll keeper US$ 216.67,
10% hedge provider US$ 200, re-centring keeper
US$ 83.33; a US$ 1 monthly claim is 0.46% / 0.50% /
1.20% of those years respectively, so monthly self-triggering
by the professionals is cheap and no bounty is needed
to make it happen.

**Votes.** 3-0 (risk, economics, implementation).

- **Risk.** The destination precondition is the
  security core: because amount and destination are
  fixed by the bucket and its bound destination, a
  permissionless trigger cannot divert anything, while
  an unbound bucket must refuse in production rather
  than pay a paid ledger nobody can draw on or, worse,
  the triggerer. Binding at or before first credit,
  with signed registration, proof of control of the new
  destination and a timelock/two-step change with
  cancellation (claims during the window to the old
  destination), is what makes destination fraud a
  detectable, cancellable event instead of a silent
  redirect. Unattributed buckets have no payee and are
  never the triggerer's; legacy string buckets stay
  paid-ledger-only until bound via an earning
  credential, because retroactive proof of who earned
  them does not exist.
- **Economics.** The threshold sits around US$ 50
  (100,000 sats is US$ 47.50-90 across the paper/design
  BTC levels; 5,000 quote cents is US$ 50 exactly),
  where a US$ 0.10-1.00 claim cost is 0.2-2% -- cheap
  enough that the beneficiary self-triggers without a
  bounty, and a bounty would only skim the beneficiary
  and invite farming. At base the professionals reach
  US$ 50 in 7-18 days and a US$ 1 monthly claim costs
  0.46-1.20% of their year. The exception is
  the dispersed unallocated-LP holder: a 0.1% holder
  accrues US$ 8/yr, so forcing monthly claims burns
  over 12% of the slice; the 365-day reminder respects
  that arithmetic. The unallocated-insurance piggyback
  costs US$ 4-40/yr against the keeper's US$ 1,000
  bucket, and its sats count toward coverage once
  claimed, so the duty is worth performing on cadence.
- **Implementation.** An advisory pure judge mirroring
  section 16 is the smallest correct mechanism: no
  journal field, no replay change, no legacy break, no
  identity invented in the prototype, exact Fraction
  valuation of the re-centring keeper's cents at the
  booked centre, and due accessors that derive the
  claimable from the existing accessors and journal
  nothing. The two rejected alternatives both fail on
  mechanism, below.

**Rejected.**

- **Signed self-claim only (option B).** Requiring the
  beneficiary's signature on every claim needs a hot
  key online, strands the balance on liveness failure
  or key loss, opens a replay/phishing surface around
  claim signing, and -- decisively -- authenticates
  whoever bound the string, not whoever earned the
  bucket. Destination binding authenticates the payout,
  which is the thing at risk, without putting a key in
  the claim path.
- **Enforcement minimum (option C).** Refusing claims
  below a minimum strands exit/wind-down dust forever,
  cannot be re-judged on replay because the journals
  record no age, and a legacy-shape entry would bypass
  it by omission -- the section 16 gate argument again,
  with a beneficiary's own money trapped this time. A
  recipient-set minimum/opt-out remains allowed as a
  production preference; it is not a protocol gate.

**Risks and honest limits.** The prototype cannot
enforce destination binding: until the rollup registry
exists these claims are ledger moves, not payment, and
the earning-event identity is still a caller-asserted
string -- an upstream forgery/squatting surface this
section does not close (whoever records a keeper/hp/
holder string at the earning event names the bucket).
Permissionless triggering can force timing on a
beneficiary (tax/accounting/dust/privacy linkage); the
claim credits the paid ledger and the actual transfer
is owner-batched in production, which bounds but does
not remove that. The age input is an unauthenticated
caller assertion, advisory only. Who authorizes a
`draw` / `draw_in_kind` and what a nonzero protocol
budget would pay remain open governance questions.

**Reopening gate.** The section 8 gate-2 review
(US$ 250k TVL / six months), or earlier on forced-claim
harm, destination fraud, journal bloat or inactive
balances. The threshold rule of thumb is 50-100x the
measured transaction cost, dropping toward US$ 10 if
cost settles at US$ 0.10.

**Implemented with the decision.**
`prototype/attributed_claim_policy.py` (the pure judge:
sats threshold 100,000, re-centring-keeper threshold
5,000 quote cents valued exactly as a Fraction at the
booked centre and floored for reporting, maximum ages
2,592,000 / 31,536,000 seconds, strict-int validation
with bool refused, reasons `threshold` / `max_age` /
`not_due` / `zero`), `bound_amm.py`
(`recentre_keeper_claim_due()` deriving that keeper's
claimable cents and centre rate from the pool; header
and claim docstring updated from unspecified to this
decision), `composed.py` (`pool_recentre_keeper_claim_
due()` mirror plus `keeper_claim_due()` /
`hp_claim_due()` / `unallocated_insurance_claim_due()` /
`unallocated_lp_claim_due_for()` over the existing
claimable accessors, a None identity refusing whole --
no payee; header and claim docstrings updated),
`amm.py` and `insurance.py` (headers and claim
docstrings updated; claim mechanics untouched, draw /
draw_in_kind authorization left open), the measurement
in `simulate.py` with hand-literal asserts, and
hand-computed tests (pure-judge boundary literals at
99,999/100,000 sats and 4,999/5,000 cents, Fraction
valuation at rates 3/2 and 1/3, age boundaries at
2,591,999/2,592,000 and 31,535,999/31,536,000 seconds,
zero-but-old never due, bool/float/negative refusals;
bound and composed wiring with fixture claimable judged
not due, due by age, None/unknown/malformed refusing
whole, judging journaling nothing, below-threshold
claims still applying). Journal shapes are unchanged --
this is authorization/cadence policy, no new transition
-- so legacy journals load exactly as before and forged
amounts still fail replay. DECISIONS_PENDING and
PHASE1_PLAN EN+PT synced. Emulation only: no token, no
deployment, no real funds.

## 18. Per-holder haircut allocation: largest-remainder
exact-sum over the event-time snapshot, reporting only

Decided 2026-12-16 by the internal council (risk,
economics, implementation seats) under the delegated
technical decision method of the same day. The question
the insurance headers left open: `draw()` records only
the uncovered total -- how is one draw's uncovered
(haircut) sats allocated per holder? **Carried 3-0** on
the allocation rule, snapshot and reporting-only status;
the tie-break seed carried **2-1** (implementation seat
dissenting, recorded below). Reversible by a later
council with measurement, at the reopening gate below.

**Decision.**

1. **Largest-remainder exact-sum allocation.** Each
   holder's floor is `U * b_i // S` (U the draw's
   uncovered sats, b_i the holder's snapshot balance in
   cents, S the supply at the draw); the residual
   `R = U - sum(floors)`, always `0 <= R < N`, goes one
   sat each to the largest exact remainders
   `U * b_i mod S` (common denominator, exact integers).
   The allocations sum to exactly U and every holder is
   within < 1 sat of the exact pro-rata share. No
   minimum and no exemption for tiny holders: a cliff
   would invite splitting to stay under it.
2. **Tie-break:** remainder descending, then larger
   snapshot balance, then ascending SHA256 hex of
   `f"{draw_seq}\0{holder_id}"`. Deterministic and
   insertion-order independent; the draw-seeded hash
   means no holder class is systematically favored
   across draws.
3. **Snapshot at the shortfall/draw event** (event time,
   not computation time), summing exactly to the supply
   as at that draw -- caller-supplied, because supply may
   have moved since, and never rescaled. A later snapshot
   would trade the loss to uninformed buyers and reward
   exiting first: if half the supply exits, the remainers
   bear double the rate. Production must hash-commit the
   snapshot at the draw; the prototype cannot enforce
   that (honest limits).
4. **Reporting only.** No balance moves, no journal
   entry, no debit: holders hold cents, not sats, so
   enforcement, if it ever exists, is redemption scaling,
   never a debit on this figure and never double-counted
   with it. A forged snapshot redistributes the whole
   haircut, which is exactly why this figure must never
   be debited on.
5. **Validation refuses whole**, mutating and journaling
   nothing: the snapshot a dict; keys non-empty,
   non-whitespace strings recorded exactly as given
   (None refused); values strict ints (bool refused)
   > 0 (zero refused -- a zero-balance holder is not in
   the snapshot); empty snapshot refused when U > 0; the
   sum must equal the supply at draw exactly. The amount
   is the one draw's explicit uncovered sats, validated
   `0 <= amount <= cumulative uncovered_sats(currency)`:
   allocating the cumulative total against one snapshot
   would retro-assign past haircuts to that snapshot's
   holders. `draw_seq` is a strict int >= 0. U = 0 with a
   valid snapshot returns all zeros; U = 0, empty
   snapshot and supply 0 returns {}.

**Measurement.** Reproduced in `simulate.py` with
hand-literal asserts. U = 500 sats over 100,000 holders
of 1,000 cents each (supply 100,000,000, exact share
0.005 sats each): floor allocates 0, ceiling allocates
100,000 (200x), largest-remainder allocates exactly 500.
Base vector U = 100,003 over whale 50,000,000 / mid
30,000,000 / small 19,999,900 / tiny 100 cents: exact
shares 50,001.5 / 30,000.9 / 20,000.499997 / 0.100003,
floors sum to 100,001, the 2 residual sats go to mid
and whale (remainders 90,000,000 and 50,000,000, small
just behind at 49,999,700), giving 50,002 / 30,001 /
20,000 / 0. Sybil floor escape at a haircut rate of
0.01 sat/cent: one 100,000-cent holder's exact share is
1,000 sats; split into 10,000 holders of 10 cents, each
exact share is 0.1 sat and floors to 0 -- floor-only
allocation is escaped entirely by splitting.

**Votes.** 3-0 on the rule; tie-break 2-1.

- **Risk.** The event-time snapshot and reporting-only
  status are the security core: the loss belongs to who
  held at the shortfall, not to whoever is slowest to
  exit afterwards, and a figure computed from an
  unverifiable snapshot must never move value. Exact-sum
  removes both the unallocated-residual leak and the
  ceiling's invented sats.
- **Economics.** Largest-remainder is the only candidate
  that is exact in aggregate and within < 1 sat per
  holder, with no cliff to game and no dust exemption to
  split into. The fractional carry-forward memo (banking
  sub-sat remainders across draws) is **deferred**: it
  needs journaled state, and is recorded as a reopening
  item, not implemented.
- **Implementation.** A pure function plus a keeper bound
  check is the smallest correct mechanism: no journal
  field, no replay change, exact integer remainders.
  **Dissent on the tie-break seed:** lexicographic holder
  id would be more auditable -- anyone can verify the
  order by eye, no hash recomputation -- and the
  systematic-favoritism cost is bounded at < 1 sat per
  tied holder per draw. The majority held that a fixed
  order favors the same ids at every draw forever, while
  the seeded hash rotates the residual sat and stays
  fully deterministic and recomputable.

**Rejected.**

- **Floor plus unallocated residual.** Leaves up to
  N - 1 sats unallocated -- the whole haircut on the
  measured example (500 sats over 100,000 holders floors
  to 0 allocated) -- and splitting escapes it entirely
  (the Sybil example above). The shortfall would be
  recorded but assigned to nobody.
- **Ceiling.** Over-allocates by up to N - 1 sats --
  200x the haircut on the measured example -- inventing
  sats nobody lost, regressive on dust holders whose
  exact share is a fraction of a sat.
- **Computation-time snapshot.** Trades the loss to
  uninformed buyers and creates a bank-run incentive to
  exit before the snapshot; remainers bear a multiple of
  the event-time rate.
- **Tiny-holder minimum/exemption.** A cliff: splitting
  under it escapes, and holders just above it bear more
  than pro-rata.

**Risks and honest limits.** The prototype cannot
enforce the event-time snapshot or its hash commitment:
the snapshot is a caller assertion, and a forged one
redistributes the whole allocation -- hence reporting
only, never a debit. Exact sum is an aggregate property,
not Sybil-proofness (B9 correction, 2026-12-17): splitting
one holder into pieces whose remainders all rank below the
other holders' shifts sats onto them -- supply 30 cents,
U = 3, a 20-cent holder allocated 2 sats whole and 1 split
into five -- each identity still within < 1 sat of exact,
so the shift grows with the identities used. Reporting-only
is what bounds that harm. Holder balances are not modelled
in the keeper; only the uncovered total is recorded.
Who authorizes a `draw` / `draw_in_kind` and what event
proves a shortfall remain open governance questions;
this section allocates a recorded draw's uncovered
amount, it does not authorize the draw.

**Reopening gate.** The section 8 gate-2 review
(US$ 250k TVL / six months), or earlier if a
debit/enforcement mechanism is designed, an
authenticated holder registry exists, or fractional
carry-forward is needed.

**Implemented with the decision.**
`prototype/insurance.py` (`allocate_haircut_sats`, the
pure largest-remainder allocation with the validation
above, and `InsuranceKeeper.haircut_allocation_sats`
bounding the amount by the currency's cumulative
uncovered total; header honest-limits and
`uncovered_sats` docstring updated -- allocation now
computed reporting-only, draw authorization still open),
`prototype/composed.py` (mirror via `_report`,
`ComposedError` on bad input), the measurement in
`simulate.py` with hand-literal asserts, and
hand-computed tests (`prototype/tests/
test_haircut_allocation.py`: base-vector and tie-break
literals, hash winner flipping with `draw_seq`,
insertion-order independence, exact-sum / within-1-sat
Fraction invariants, U = 0 and empty cases, the full
validation-refusal matrix, snapshot unmutated, journal
unchanged, composed mirror). Journal shapes are
unchanged -- this is reporting, no new transition -- so
legacy journals load exactly as before. DECISIONS_PENDING
and PHASE1_PLAN EN+PT synced. Emulation only: no token,
no deployment, no real funds.

## 19. Draw / draw_in_kind authorization and proof: the
journaled gap event authorizes, reference-only trigger,
escrow destination

Decided 2026-12-16 by the internal council (risk,
economics, implementation seats) under the delegated
technical decision method of the same day. The question
sections 16-18 left open: who authorizes a `draw` /
`draw_in_kind`, and what event proves the shortfall it
pays? Until now both recorded a caller-asserted amount
and invented no authorization -- anyone could assert
any shortfall and drain the fund on paper. **Carried
2-1 on the two contested points** (implementation seat
dissenting on `stability_unpaid` as a drawable origin
and on a caller-asserted claim with executor ==
registrar; economics seat dissenting on in-kind order),
3-0 on the rest. Reversible by a later council with
measurement, at the reopening gate below.

**Decision.**

1. **The event authorizes, not a person.** The trigger
   is permissionless and unpaid, and the caller supplies
   ONLY a reference to a journaled obligation (the
   `gap_settlement` journal seq). Currency, amount and
   destination are derived from the journal, never
   asserted. Multisig/governance authorization, a
   designated keeper, a bounty and a per-event cap are
   rejected: each adds a person or a price where the
   journaled event already fixes every term, and a cap
   would strand a proved obligation above it.
2. **The only drawable obligation in sats is the holder
   peg shortfall of a journaled gap settlement.** A gap
   settlement is an attested settlement strictly below
   the CET floor (p1 < 0.5x P0, where no CET on the grid
   can pay the peg): the vault closes, the whole
   collateral is credited to the user side, the hedge
   provider gets 0, supply is burned, no redeem fee is
   charged, and the stability payable is recorded unpaid
   whole (never collected from the gap proceeds, which
   would deepen the holder shortfall past the formula).
   The obligation is derived, never asserted:
   `owed_sats = ceil(burned_cents * 10^8 / p1_cents)`,
   `deductible_sats = floor(50 bps * owed_sats / 10,000)`
   (holder first loss, absorbing CET-grid noise),
   `shortfall_sats = max(0, owed - total_collateral -
   deductible)`. A zero shortfall creates no obligation.
   Consumption is single-use, derived from the journal;
   refusals mutate and journal nothing; strict type
   validation (bool is not an int); a forged or replayed
   entry fails replay even rechained.
3. **`stability_unpaid` is NOT a drawable obligation.**
   It is circular (20% of it is due to the fund itself),
   it would let the fund pay the hedge provider's income
   (at the 8% ceiling on EUR 10M supply the HP share is
   EUR 640,000/yr, draining a EUR 500,000 target fund in
   under a year -- measurement below), and it is
   fabricable through the rate/now inputs. It stays a
   recorded total only.
4. **Destination is the currency's holder-settlement
   escrow** (sats escrow for `draw`, in-kind escrow for
   `draw_in_kind`), never the caller, hedge provider or
   keeper. Covered is `min(fund, shortfall)` from that
   currency's fund only; uncovered is final -- no second
   draw when the fund recomposes. Per-holder allocation
   of the uncovered amount remains section 18
   reporting-only.
5. **`draw_in_kind` pays only the uncovered residual,
   only after the same obligation's sats draw**, in
   cents at the obligation's own attested p1:
   `obligation_cents = floor(uncovered_sats * p1 /
   10^8)`, partial payment `min(in-kind balance,
   obligation_cents)`, uncovered cents recorded,
   single-shot. No sat is credited and nothing converts,
   so section 12 (in-kind counts zero, no conversion)
   is not violated.
6. **Legacy cutover is monotone.** Pre-section-19
   `draw`/`in_kind_draw` entries (caller-asserted amount,
   no reference) load only as exact history, and only
   before the first gap settlement or current-shape
   draw; after that cutover the legacy shape fails
   replay even rechained. The live asserted-amount API
   `draw(currency, amount)` / `draw_in_kind(currency,
   amount)` is gone.

**Measurement.** Reproduced in `simulate.py` with
hand-literal asserts. Council vector: mint 1,000,000
cents, P0 10,000,000, total collateral 20,000,000 sats,
p1 4,000,000 (0.4x P0): owed 25,000,000, deductible
125,000, shortfall 4,875,000; a fund at the 5% target
covers 1,250,000 sats, uncovered 3,625,000, in-kind
residual obligation 145,000 cents. Coverage on EUR 10M
supply with a EUR 500,000 fund, whole supply
gap-settling: pre-deductible shortfall (1 - 2r) of face
is EUR 500,000 at -52.5% (fund exactly covers),
EUR 1,000,000 at -55% (haircut EUR 500,000 = 5%),
EUR 2,000,000 at -60% (haircut EUR 1,500,000 = 15%).
With the decided 50 bps deductible (EUR 50,000) the
shortfalls are EUR 450,000 / 950,000 / 1,950,000 and
the haircuts 0 / EUR 450,000 (4.5%) / EUR 1,450,000
(14.5%); the fund covers a gap down to -52.75%.
Stability drain: 8% on EUR 10M is EUR 800,000/yr, the
HP 80% share EUR 640,000/yr against the EUR 500,000
fund.

**Votes.** 3-0 on event authorization, escrow
destination, single-use and the cutover; 2-1 on the
contested points.

- **Risk.** A caller-asserted amount is a drain however
  it is dressed: authentication binds a person, not the
  truth of the amount. Only a journaled event with
  every term derived removes the assertion. In-kind
  after sats, on the residual only, keeps one
  obligation, one order, no netting surface.
- **Economics.** The 50 bps deductible absorbs grid
  noise and prices first loss to holders; the
  measurement shows the 5% fund covering to -52.75%
  with it. **Dissent on in-kind order:** if a separate
  cents-denominated obligation ever exists, in-kind
  should pay it first (it is the same currency, no
  translation), with no netting against sats
  obligations. The adopted design is residual-after-sats
  because today the only obligation is the sats
  shortfall.
- **Implementation.** Single-use derived from the
  journal, monotone legacy cutover, strict types,
  refusals mutating/journaling nothing and rechained
  forgery failing are the smallest correct mechanism,
  and are adopted. **Dissents, both outvoted 2-1:**
  (a) `stability_unpaid` as a proved drawable origin --
  rejected as circular, income-securing and fabricable
  (decision 3); (b) a caller-asserted claim accepted
  when executor == registrar -- rejected because the
  assertion remains a drain and timing games remain.

**Rejected.**

- **Multisig/governance/designated keeper/bounty/
  per-event cap.** A person, a price or a ceiling where
  the journal already fixes currency, amount and
  destination; each reintroduces the assertion or
  strands a proved obligation.
- **`stability_unpaid` as drawable** and
  **caller-asserted claim with executor == registrar**
  (implementation dissents above).
- **In-kind first / netting.** No separate cents
  obligation exists today; paying in-kind before the
  sats draw would spend the segregated balance against
  an unmeasured residual (economics dissent recorded
  for the day one exists).

**Risks and honest limits.** A false oracle print below
the CET floor fabricates an obligation: the proof is
only as good as the attested round (residual
threshold-oracle risk, 5-of-7 / 6-of-7 stress tiers
mitigate, they do not eliminate). The section 18
event-time holder snapshot remains unverifiable and
uncommitted in the prototype, so escrow is a ledger,
not per-holder payment. BTC correlation across
currencies makes simultaneous gap obligations likely
exactly when every fund is needed; per-currency funds
never socialize (section 7), so correlation is borne
as simultaneous haircuts, not hidden. Obligations
outside the gap-shortfall enum (stability unpaid,
future obligation types) have no draw path by design
until a council adds one with proof. Gap settlement
itself is emulation: no CET is completed, no L1
transaction is built, booking remains keeper policy.

**Reopening gate.** The section 8 gate-2 review
(US$ 250k TVL / six months), or earlier on a fabricated
obligation, a separate cents-denominated obligation
existing (economics dissent), an authenticated holder
registry making escrow payable per holder, or measured
deductible mispricing.

**Implemented with the decision.**
`prototype/engine.py` (`gap_settle`: below-floor
pre-check before booking, settlement single-use, whole
collateral to the user side, HP 0, burn, no fee,
journaled and replay-recomputed),
`prototype/insurance.py` (`gap_settle` deriving and
journaling the obligation, `gap_obligation_sats`,
`draw(obligation_ref)` / `draw_in_kind(obligation_ref)`
reference-only into the per-currency holder-settlement
escrow ledgers, single-use consumption, strict replay,
legacy shapes with monotone cutover, escrow/obligation
reporting accessors), `prototype/composed.py` (mirror
by slice with the same shapes and legacy variants,
parity on replay), the measurement in `simulate.py`
with hand-literal asserts, and hand-computed tests
(`prototype/tests/test_gap_draw_authorization.py`:
council vector, ceiling/floor rounding, gap exactness,
floor refusal, zero-shortfall, stability-unpaid
non-obligation, draw without obligation, escrow-not-
caller, single-use, uncovered final after refunding,
in-kind before-sats/partial/full/reuse, legacy load,
legacy-after-cutover failure, forged rechained failure,
composed parity; existing draw call sites migrated to
the reference-only flow or exact legacy history without
weakening assertions). Emulation only: no token, no
deployment, no real funds.

## 20. PTAX side: the exact midpoint of buy and sell

Decided 2026-12-17 by the internal council (risk,
economics, implementation seats) under the delegated
technical decision method of 2026-12-16. The question
`prototype/oracle/brl_leg.py` left open since the SATBRL
leg was prototyped: PTAX is published as two rates, buy
and sell (WHITEPAPER.md section 3.5) -- which one does
the settlement/roll fix bind to? **Carried 3-0.**
Reversible by a later council with measurement, at the
reopening gate below.

**What the two sides are.** Under Resolution BCB 45/2020
(arts. 1-4), each accredited dealer answers each of the
four daily polls with a buy quote and a sell quote for
the dollar in the interbank spot market (settlement
D+2); the central bank drops the two highest and two
lowest quotes on each side, averages the rest per poll,
and publishes the day's PTAX buy and PTAX sell as the
averages of the four polls. The buy side is the dealers'
average price for buying dollars; the sell side is
their average price for selling them. Neither is a price
anyone transacts at in the vault: no dollars change
hands at the fix, the user is owed a fixed BRL amount
and the hedge provider takes the residual collateral.

**Decision.** The leg binds to the **exact midpoint**
of the PTAX buy and sell sides. Both sides are required
inputs, named separately (`ptax_buy_usd_brl_micro`,
`ptax_sell_usd_brl_micro`, micro-units); the settlement
price is `btc_usd_cents x (buy + sell) / 2_000_000` in
integers only, rounding half to even at the centavo --
the midpoint itself is never rounded to a micro first,
so an odd buy+sell sum prices as the exact half-micro
midpoint it is. The leg carries both sides and
`ptax_midpoint_twice_micro` (= buy + sell) and the
verifier recomputes all three. A missing side, a
non-positive or non-integer side, or an inverted pair
(buy above sell -- a swapped or corrupted feed, not a
dealer market) halts/refuses by name before any price
is selected, booked or journaled. The pre-decision leg
shape -- one `ptax_usd_brl_micro` whose side was never
recorded -- refuses by name everywhere (selection,
round verification, engine, lifecycle); it is never
reinterpreted as buy, sell or midpoint. Mint/redeem is
unchanged: live spot median between fixings (section
3.5).

**Measurement.** The section 3.5 average PTAX buy/sell
gap is 0.012% (1.2 bps, July 2026), so either side alone
sits about 0.6 bps from the midpoint. At the design
rates with the pair straddling 5.68 at that gap -- buy
5.679660, sell 5.680340, midpoint 5.68 exactly -- BTC/USD
90,000 gives: buy-only fix R$ 511,169.40, midpoint fix
R$ 511,200.00, sell-only fix R$ 511,230.60. For the
section 3.5 R$ 10,000 vault the user's exact entitlement
is 1,956,299 sats at the buy fix, 1,956,182 at the
midpoint, 1,956,064 at the sell fix: choosing a side
moves about 117 sats (about R$ 0.60, 0.60 bps of face)
from one party to the other at every settle and every
roll, in the same direction every time -- sell side to
the hedge provider, buy side to the user. Small per
event, but systematic, predictable and unearned: a rent
for naming a side, compounding across weekly rolls and
across supply. The midpoint pays it to nobody. It is
also the centre the live-spot cross-check already
compares against (a venue median is a mid-like price),
so the 0.5% divergence halt stays centred instead of
biased half a spread toward one side; and moving the
midpoint a given distance through one poll side alone
takes twice the quote distortion moving that side's own
average the same distance would, on top of the trimming
both sides already get. The NDF precedent does not
choose a side for us: a cash-settled BRL contract names
its PTAX side in its own terms, which is exactly the
choice being made here, and a two-party vault with no
dollar leg has no dealer side to inherit.

**Votes.** 3-0.

- **Risk.** Both sides required and inverted pairs
  refused turns a swapped feed from a silently wrong
  fix into a named halt. Legacy single-micro legs
  refusing by name closes the ambiguity instead of
  laundering it into a side nobody chose.
- **Economics.** The half-spread is tiny and entirely
  one-directional; neutrality is worth more than the
  0.6 bps, because a known rent invites the party it
  favours to defend it and the other to price it in.
- **Implementation.** Exact integer midpoint with no
  pre-rounding (odd sums are half-micro midpoints,
  carried as `ptax_midpoint_twice_micro`) is the
  smallest change that makes the fix recomputable from
  named inputs in every consumer.

**Rejected.**

- **Sell side** (the side a BRL NDF term sheet often
  names): pays the hedge provider ~0.6 bps at every
  settle/roll for a dollar sale that never happens.
- **Buy side**: the same rent, reversed, to the user.
- **One side with the other as a sanity bound**: keeps
  the rent and adds a second rule; the bound's only
  real content -- inverted or absurd pairs -- is kept
  as the inverted-pair refusal.
- **Reinterpreting legacy legs as midpoint**: the old
  value's side was never recorded; assuming it would
  settle vaults on an ambiguity.

**Risks and honest limits.** The midpoint is still a
daily morning average nobody transacts at -- section
3.5's lag, weekend-gap and single-publisher limits are
unchanged, and the live-spot cross halt remains the
guard, not a replacement fix. Inputs are still
caller-supplied: no live PTAX feed is wired, so nothing
here measures the real buy/sell gap distribution or
proves a feed reports the sides unswapped beyond the
inverted-pair refusal. No Signet SATBRL vault exists
yet. Emulation/test design only: no token, no
deployment, no real funds.

**Reopening gate.** A wired live PTAX feed measuring a
materially wider or systematically asymmetric gap, the
central bank publishing a single PTAX rate, or an audit
finding against midpoint settlement -- whichever first.

**Implemented with the decision.**
`prototype/oracle/brl_leg.py` (both sides required,
exact integer midpoint, inverted/missing/malformed
refusals, legacy-leg refusal in `select_price_cents`,
settlement recomputation on selection),
`prototype/oracle/oracle.py` and
`prototype/oracle/attestation_v2.py` (builders take both
named sides; the shared leg judge verifies both sides,
the midpoint field and the recomputed fix, and refuses
the legacy field), engine/lifecycle headers and refusal
paths (a legacy or one-sided leg refuses before booking
/ journaling through the same selection check),
WHITEPAPER.md and WHITEPAPER.pt-BR.md section 3.5,
ROADMAP.md Phase 2, the measurement in `simulate.py`
with hand-literal asserts (buy-only R$ 511,169.40 /
midpoint R$ 511,200.00 / sell-only R$ 511,230.60;
missing-side and inverted-pair halts), and
hand-computed tests (design pair straddling 5.68 so the
R$ 511,200 literals stand, odd-sum half-micro midpoint
51,120,004 centavos, missing/inverted/malformed sides,
legacy-leg refusal in selection, round verification,
engine and lifecycle). 52 BRL tests pass (2 new), the oracle suite passes from
the repo root (349 tests), the prototype suite passes
(766 tests), and `simulate.py` exits 0.

**Sources.** Banco Central do Brasil, Resolution BCB
45/2020, arts. 1-4 (PTAX buy/sell construction: dealer
polls, per-side trimming, daily averages) -- text at
https://www.normasbrasil.com.br/norma/resolucao-45-2020_404869.html
(consulted 2026-12-17). Section 3.5's July 2026 average
buy/sell gap (0.012%) is the whitepaper's researched
figure, reused here, not re-measured.

## 21. Audit economics council: capped kinked funding, 1.5x class, no BTC tranche, divergence fee, BULL2 gated on omnibus pool

Decided 2026-12-17 by the adversarial economics council
(proponent / adversary / market / holder seats) on the evidence of
`scripts/abm_stress_sim.py` (TASK-16; Merton jump-diffusion, seeds
20261217/20261218, 2,000 paths/scenario; record:
`docs/council-2026-12-17-audit-economics.md`). Phase 2 parameters;
nothing here authorises mainnet or changes live Phase-1 economics.
Candidate code is disabled by default in
`prototype/funding_curve.py`.

**Decision.** (1) The stability fee becomes a kinked funding curve
on HP-liquidity utilisation, charged on notional, split floor-20%
insurance fund / remainder HP, settled weekly at each roll: 3% APY
up to 80% utilisation, linear to a hard cap of 12% at 100%; excess
demand pauses minting instead of raising the fee. The audit's
30–50% segment is rejected: at 30% funding the holder pays
30.5%/yr and the bear-scenario HP still loses 58 per 100 notional
in mean (breakeven funding 102.8%); no holder-tolerable fee makes
a 2x long whole in a bear year, so quantity adjusts, not price
without bound. Utilisation is authenticated, bonded HP capacity
per currency and leverage class, never caller-asserted.
(2) A 1.5x vault class (HP lock 200% of notional, floor −66.7%)
is added, default for new/thin currencies and whenever fund
coverage is below 2.5% of supply; 2x remains for mature currencies
with fund at target. In simulation the 1.5x class takes bear ruin
0.85% → 0.00%, bear fund draws 0.80% → 0.00%, and gap residual to
zero through −65% (2x: 27.8 per 100 supply), at the cost of double
HP lock and halved funding yield on lock. BULL2 is per currency
and class. (3) No BTC-denominated subordinated insurance tranche:
covering a −60% gap residual requires pre-funding 43.8% of supply
in the asset that gaps, paid 1.14% at 10x churn from the
unallocated mint/redeem half — insurance nobody will sell at that
price. Tail cover is the 1.5x class, the 5% fund (which covers a
2x gap only to ≈−51.5%), and the stated pro-rata haircut beyond.
Per-currency funds do not isolate BTC-gap risk and the docs must
stop implying they do. (4) A divergence fee on mint/redeem claws
back oracle-vs-spot divergence beyond 100 bp (slope 100%, cap
2,000 bp, proceeds to the insurance fund, symmetric), with mint
paused while divergence exceeds 10%: arbitrageur net in a −30%
crash hour falls 17.55 → 0.90 per 100 minted, expected honest-user
cost 0.001% at 60% BTC vol. The divergence input is authenticated
oracle data. (5) BULL2 tradability is gated on the omnibus HP pool
(token = pool NAV share, pool holds DLC keys and pays top-ups,
redemption queued ≥1 roll cycle at post-roll NAV); until the pool
exists BULL2 is non-tradable accounting or transfers only by
novation at a roll boundary with the buyer posting the lock. A
tradable claim whose top-up obligation stays with the seller pays
the seller exactly the top-up due (60 per 100 at the −30% trigger)
to default, and must not ship.

**Limits of this evidence.** Daily steps; HP re-enters after ruin
and funding is paid on constant notional (funding income in ruin
paths is an upper bound); utilisation elasticity, churn, volume
and jump parameters are declared scenarios, not measurements; LVR
is the §8 upper-bound anchor scaled, not a simulated pool; no
demand elasticity, FX-leg, oracle-failure, L1-fee or tax modelling.
The simulator prices mechanisms under stated assumptions; it does
not prove solvency, demand, or that HP/LP capital shows up.

**Reopening gates.** Measured utilisation, churn and centre lag
from genesis; HP capacity response at the 12% cap; fund coverage
trajectory vs the 2.5% class-switch threshold; any gap event or
divergence-fee activation in production. The tranche question
reopens only with a non-BTC collateral design answering custody.

**Integrator correction (2026-12-17).** The ABM record's fund income
of 1.86/yr per 100 supply omits the decided 20% of the unallocated
mint/redeem half (0.10/yr at 10x churn). Decided income is **1.96/yr**
per 100 (0.60 stability + 0.60 mint/redeem + 0.50 swap + 0.26 roll).
The ABM runs at 1.86 were therefore conservative and are not rerun
or relabelled; see section 22, where the modified split's 1.86/yr is
a different, honestly derived figure.

## 22. SOL economics council: cap stands, no volatility fee, M8 over worst-of, capped SATX forwards, oracle slice from genesis

Decided 2026-12-17 by the adversarial economics council (proponent /
adversary / market / holder seats) verifying SOL-01/02/05/06/13 of the
formal-solutions audit in exact rational arithmetic
(`prototype/sol_economics.py`, `prototype/forwards_satx.py`, 21 tests,
both disabled by default; record:
`docs/council-2026-12-17-sol-economics.md`). Phase 2 parameters;
nothing here authorises mainnet or changes live economics.

**Decision.** (1) The 12% funding cap stands and SOL-01's
`rmax >= 35%` and kappa1 sigma^2 fee term are rejected. The audit's
kappa1 under-compensates volatility drag by a factor k on the decided
notional base; corrected, the volatility term alone is 45% (k=1) /
33.75% (k=2) at 60% BTC volatility and busts the cap in every class
even at 40%. Full drag compensation only closes at prices no holder
pays, realised-volatility indexing is lagged and procyclical, and the
utilisation kink already prices stress. The docs must state the HP is
not compensated for volatility drag. The k return identity
`(1+1/k)(P1/P0-1)` is exact only above the floor `P0/(1+k)`; below it
the holder takes the shortfall. An issuance discount delta (issuer
(1+delta)C, HP (k-delta)C, collateral unchanged) is a Phase-2
candidate only while mint is paused at the cap, by competitive bids,
hard-capped and time-boxed. (2) Worst-of-spot-and-TWAP is rejected as
the default price: its arbitrage proof is exact, but it charges every
honest operation the full divergence (~14.8 bp expected at 60% vol,
against the decided M8 threshold fee's 0.001%) to buy the last 0.90
per 100 in the tail. M8 stands. Commit-and-settle is adopted modified
(irrevocable burn at commit, authenticated future TWAP, bias
disclosed): the audit's zero-expected-value claim is false, with an
exact martingale counterexample at 14/15 of face. The real peg band
(fees + divergence + fixed costs/size + capital x time) replaces the
theoretical 0.20% in the docs, as a cost identity, not a guarantee.
(3) SATX collar forwards are adopted modified as a disabled new module,
the live BTC forward untouched: |payoff| <= delta*N*K exactly, no
margin calls, no re-strike — and a hard cap beyond +-delta, 60% of
notional locked in total at delta=30%, collateral in the protocol's
own BTC-backed token (wrong-way risk, stability bleed), explicit
premium, CIP on effective SATX rates rather than fiat rates. A capped
forward, never the section 4.4 guarantee; delta per pair. (4) A minimum
L1 vault size binds at inception only, with grandfathering, from
declared fee/price percentiles and measured transaction sizes: the
audit's US$ 104,000 reproduces only at its own criticised stale BTC
price (US$ 196,714 at US$ 90,000, 20 sat/vB, 524 vB, 0.25%/yr), and no
single dollar figure may be printed without price, fee rate and date.
The roll-fee sliding window is adopted with its exact statement: at
most 52 charges in any semi-open 365-day window (53 in a closed
interval), 1 bp of then-current collateral each, fee block never a
roll block. (5) Stratified immutability is adopted (immutable core and
fee routing, no admin keys, PoolV2 migration; oracle recipient registry
mutable by quorum, core bugs fixable only by migration — stated, not
hidden). Mint/redeem fees route 50% fund / 25% LP / 25% oracles from
genesis, not SOL-13's 50/30/20: as written SOL-13 zeroes the LP's
0.40/yr per 100 supply and funds an undefined HP reserve, halving LP
margin; the modified split costs the fund the same ~1.6 months to
target (1.96 -> 1.86/yr per 100 at ABM volumes; the ABM's 1.86 omitted
a decided 0.10) and gives oracles 0.25% of supply at 10x churn — routing
bought cheaply now, not a claim operators are paid at launch scale.
Swap fees: 80/20 LP/fund, hysteresis to 90/5/5 LP/oracles/fund at
>= 500 bp sats coverage, back below 400 bp; hysteresis reduces chatter,
it does not eliminate oscillation, and the BTC-held fund keeps
maintenance income.

**Reopening gates.** Measured HP capacity at the 12% cap and mint-pause
frequency (delta parameters); measured roll transaction composite and
fee percentiles (Mmin); per-pair FX tails (collar delta); churn, supply
and operator costs against the oracle slice; any hysteresis crossing in
production.

## 23. SOL-09 Tier 2: Tier 1 bilateral, non-fungible for now; fungible SATX is a post-v1.0 limit

Decided 2026-12-17 by delegation: presented with the three shapes
and the recommendation, the project owner answered "choose the
technically correct one". The technically correct choice on the
evidence already recorded in `docs/sol09-two-tier-omnibus.md` is
option C of that choice -- Tier 1 bilateral, non-fungible for now,
fungible Tier-2 SATX registered as an honest post-v1.0 limit. Note
the lettering: this is not shape (c) of the SOL-09 document (bonded
brokers); bonded brokers are not adopted either. This item is no
longer waiting on the owner anywhere. Nothing here authorises
mainnet, real funds, or a Tier-2 build.

**Decision.** v1.0 is Tier 1 plus accounting emulation: direct DLC
vaults, self-custody, no transferable SATX issued against them.
Fungible SATX must not be described as sovereign-exit backed, and
BULL2 tradability stays gated on an omnibus pool that does not
exist (section 21), so no tradability is claimed today.

**Why, on the existing record (no new numbers).** A DLC vault is
2-of-2 between the original user key and the hedge provider; a
secondary SATX holder does not hold that key and cannot co-sign
weekly rolls or an L1 exit, so fungible SATX cannot be a direct
claim on bilateral vaults. Option A, collateral held on the rollup
itself, is the only shape whose components exist in production
today, but the DLC is then gone, bridge risk replaces it, and the
whitepaper's "rollup holds no vault BTC" claim dies -- a different
protocol wearing this one's name. The production bridge checked
2026-12-17 is not a generic omnibus vault: fixed 10 BTC
denominations, pre-approved exit paths, 1-of-N honesty as a safety
assumption rather than liveness or a guaranteed exit, operator
collateral well below the lot, and no application-level ZK burn
proof for SATX. Option B, a custom BitVM2 omnibus program, reopens
exactly the custom bridge section 1 rejected, making this project
author and auditor of its own bridge, and would need independent
review before any value. Bonded brokers are disclosed counterparty
risk with broker-held roll-signing power -- a trust and regulatory
surface, not its removal. Tier 1 is the tier that is buildable and
built as the prototype: holder and key are the same person, so
rolls and exits work.

**Post-v1.0 limit and reopening gates.** Fungible Tier-2 SATX,
omnibus/batched rolls and broker shapes stay unbuilt limits, not
pending decisions. Reopen only on evidence: a mature, verifiable
bridge or demonstrated real demand for fungibility, plus the gates
already recorded -- demonstrated forced exit on a testnet of the
actual target (a section 1 gate), partial-exit liquidity under
stress, bond sizing against lot size, broker key-compromise and
roll-signing limits, and independent review. Until a gate is met
and recorded, no round re-presents this as an owner decision.

## 24. Fund-conditioned mint cap wired, with the tier-0 bootstrap floor

Decided 2026-12-17 (hard mode, slice B5) by internal council on
the code as it stood. `dynamic_cap_usd_cents` existed and nothing
called it; `check_mint` judged the tier alone.

**The defect, in numbers.** Promotion is gated on the fund being
2.5% of *current* supply, not of the new cap. A currency promoted
at US$ 100,000 of supply with a US$ 2,500 fund could then mint
straight to the US$ 1,000,000 tier cap: coverage 0.25%, a tenth
of the gate it had just passed, with no rule broken. The raw
SOL-03 cap `fund/2.5%` cannot simply bind instead: at genesis the
fund is zero, and minting cannot fund its own gate (the 0.10%
mint fee routes 0.05 per 100 minted to the fund against 2.5
required, 50x short), while section 21 already prices sub-2.5%
coverage with the 1.5x class -- a state a hard 2.5% mint cap
would make unreachable by growth.

**Decision.** The effective mint cap is
`min(tier cap, max(tier-0 cap, fund/2.5%))`
(`cap_ladder.effective_cap_usd_cents`, enforced in `check_mint`).
Tier 0 is the bootstrap floor and needs no fund figure; growth
past it is fund-gated cent for cent; above tier 0 a missing or
malformed fund figure raises, never falls back to the tier alone.
A fund that later shrinks blocks new mint above the shrunken cap
and forces no burn (section 25). At the section 22 fund income
of 1.86/yr per 100 supply -- ABM volumes, a declared scenario,
not a promise -- the gate admits about 74 per 100 of supply
growth a year, so it rations growth, it does not freeze it. Who
pays: growth speed above US$ 100,000, in exchange for coverage
that is true at every supply, not only on promotion day.

**Integration bit, landed 2026-12-17 (same round, sequential
integrator).** The composed caller passes the fund derived
exactly as `advance_cap_tier` derives it (insurance `fund_sats`
at the attested round's BTC/USD TWAP, floor, judged before the
mint's own fee lands), never a caller assertion, and journals
the fund figure and effective cap with the cap facts; replay
recomputes the effective cap from tier and fund and refuses the
pre-section-24 shape after the first fund-carrying entry (the
round itself is not journaled, so replay cannot re-derive the
figures from prices). The two tests that encoded the unfunded
tier were redesigned around a fund financed by 28 real
fee-paying mint+redeem cycles at the tier-0 cap (3,113,208 sats;
effective cap 11,207,520 cents, not the 100,000,000 tier), plus
a regression that promotion with an empty fund refuses one cent
past the bootstrap floor. B5 is closed on that evidence. Fund
valued at TWAP, not spot, is inherited from the promotion gate
and noted, not silently improved here.

## 25. Supply shrink in Tier 1: settle, do not socialise; B10 prerequisites named

Decided 2026-12-17 (hard mode, slice B10) by internal council,
numbers from `scripts/council_supply_shrink.py`, which prices the
options through the real lifecycle CET code (integer sats,
nearest grid step, conservation asserted), emulation labelled.

**Numbers, per US$ 100 notional, 2x.** At every price ratio from
the 0.5x floor to 1.3x the user settles at 99.90 -- peg minus the
decided 0.10% redeem fee. Continuity is the expensive side: the
HP top-up to roll is 100.00 at 0.5x, 80.00 at 0.6x, 60.00 at the
-30% trigger, 30.00 at 0.85x; a BTC reserve able to pay that
top-up after the crash must idle pre-crash at 200.00 / 133.33 /
85.71 / 35.29 respectively, for a trigger that is correlated
across all vaults. The 60 and 85.71 reproduce the audit-economics
council's algebra through the CET code independently.

**Decision.** v1.0 has no continuity reserve and no socialised
top-up: section 23 made it Tier-1 bilateral, so there is no pool
to hold a reserve, and the insurance fund (5% target) is two
orders of magnitude below a correlated top-up bill. Quantity
adjusts, as section 21 decided for the funding cap: mint pauses
above 100% authenticated utilisation
(`funding_curve.mint_paused_at_funding_cap`), and a vault whose
HP does not top up at a roll settles at its CET and its supply
burns. Shrink costs the holder continuity and the 0.10 fee, not
principal above the floor; below the floor the existing gap path
and its stated haircut govern, unchanged. Adversary point
recorded: the holder pays a redeem fee for an exit the HP chose.
Whether HP-refusal settlement is fee-free must be decided where
refusal becomes detectable (keeper co-sign timeout, slice A13),
not asserted here; until then the existing fee applies and the
docs must not call shrink free. Reopening gate: a Tier-2 pool
(section 23 gates), where reserve drag can be priced against
real churn.

**Why the rest of B10 is not wired in this round -- prerequisites,
not effort.** (1) Kinked funding needs utilisation derived from
bonded HP capacity (section 21: never caller-asserted); no
capacity registry exists, and a capacity argument passed per
call is asserted utilisation in disguise. It also needs its own
journaled accrual shape that replay recomputes from capacity:
insurance caps the governance rate at 800 bps and replay enforces
it, so widening the bound to 1,200 would weaken a forgery check.
The curve's default knots are now the decided capped ones -- the
default used to be the audit's rejected 30-50% segment, so the
obvious call would have shipped the rejected fee. (2) The M8
divergence fee needs an authenticated spot: the signed v2 round
carries source *names*, the TWAP and derived crosses, but no spot
price, so divergence today could only be caller-asserted, which
section 21 forbids. That is a signed-round field change (oracle
front, exact field sets), not an engine edit. Worst-of-spot-and-
TWAP stays rejected (section 22); M8 is the fee to wire. (3) The
1.5x class breaks the equal-sides assumption of the lifecycle
CET grid, the engine journal and the L1 vault terms (HP lock 200%
of notional, floor -66.7%); it is a cross-front slice, not an
economics flag. B10 therefore stays partial, with the shrink rule
decided and these three prerequisites as its named missing bits.

## 26. Fractional routing (M11): denomination ladder, no buffer pool

Decided 2026-12-17 (hard mode, slice B13), implemented in
`prototype/fractional_router.py` (13/13 tests), emulation labelled.
The audit's suggested shape -- a partial-redemption buffer pool --
is rejected for v1.0: section 23 settled Tier 1 as bilateral and
non-fungible, and a pool that can redeem part of someone's vault
needs exactly the custody / fungible claim section 23 rejected.
A "break one vault, re-mint change" split is also not the v1.0
mechanism: it redeems the whole vault (10 bp on the whole face),
needs the hedge provider to co-open two new 2-of-2 vaults, charges
two mint fees, and cannot fund the same total face from proceeds
alone; resizing belongs at the weekly roll.

**Mechanism.** (1) A holding opens as a binary denomination ladder
(unit, 2u, 4u, ..., remainder), so any multiple of the unit up to
the holding is an exact subset of whole vaults, with
log2(total/unit) vaults. The unit is an economic choice: finer
fractions cost more DLC setups, rolls and network fees, priced,
never hidden. (2) The router quotes every candidate through the
existing Router (amounts read from the engine vault, never
caller-asserted), selects the subset filling the most of the order
without ever overfilling -- then value after network fees, fewer
slices, lexicographic ids, so plans are deterministic -- and
executes each slice as an ordinary Router.swap, inheriting
signed-round pricing, booking validation, trial-clone atomicity
and the journal per slice. Duplicates or a round presented twice
refuse the whole plan. Remainders are first-class: a partial plan
executes only on explicit allow_partial, and cross-slice atomicity
is not claimed (independent 2-of-2 vaults have no such primitive);
a refused slice stops execution and the result names applied,
unexecuted and true remainder.

**Who pays.** The user: 10 bp redeem fee from the CET user leg,
the stability payable when hooks price one (plain-router plans
record None, not a fake zero), 10 bp mint fee and user-side
collateral from proceeds, and network fees on top -- a required
explicit emulation estimate per operation, no invented default.
The hedge provider receives the old CET HP leg and must post the
matching side of each new vault; HP consent per pre-opened output
vault is a precondition. No spread; CET grid quantisation stays
visible. Conservation is checked in code: CET user + HP == vault
total; user leg == fees + stability + collateral + leftover;
filled + remainder == order.

**Limits, named at closing.** Fractions are exact at the ladder
unit, not arbitrary; partial redemption of one bilateral vault
remains impossible in Tier 1, and a holding opened as one large
vault gains nothing until re-laddered at a roll -- re-laddering
inside the roll driver is not wired yet. Output vaults must be
pre-opened with a matched hedge provider; this layer finds no
counterparties. Composed insurance hooks are inherited per slice
when the router has them, but no dedicated fractional composed
test exists yet. Network fees are a caller estimate in emulation,
charged in the ledger, not deducted from collateral. Reopening
gate for a buffer pool: the Tier-2 gates of section 23.

## 27. Class-B pause, staleness fee and wide genesis (SOL-04, C4/G4/M3)

Decided 2026-12-17 (hard mode, slice B11), implemented in
`prototype/amm.py` (8/8 tests, `prototype/tests/test_class_b_pause.py`),
measurement reproducible in `scripts/class_b_weekend_study.py`,
emulation labelled. Classification: class A has a live leg (EUR/USD:
live spot median anchored by a daily reference, cross halt at 50 bps);
class B is daily-fixing only. No bound class-B pool can open today --
`bound_amm` prices EUR/USD only -- so this is the listing mechanism a
class-B pair must be born under, not a live pool.

**Numbers** (4,000,000-cent pool, 50/50 genesis, one informed trader
against a stale fixing, scenario deltas, no empirical vol claim). At a
5% true move the free option leaks 66,386c (1.660% of pool) at the
plain 5 bp fee, 58,525c (1.463%) with the maximum +50 bp weekend
surcharge, and 51,444c (1.286%) if the CL band is also widened
50 -> 200 bps for the weekend: temporal widening (M3 as written) cuts
the tail leak by only about an eighth, changes live LP terms mid-life,
and still quotes a price nobody knows. It is rejected. A surcharge
alone deters moves under ~0.5% and nothing above. Stableswap-only A=10
(SOL-04 as written) leaks least of the open shapes (18,505c, 0.463%)
but charges an honest 100,000c trade ~49 bps of slippage against
9.9 bps for the wide hybrid; with the weekend paused and no real
volume data, that trade is not decided here -- reopening trigger:
measured class-B volume versus gap frequency.

**Mechanism.** A class-B pool (1) is born wide or refused: CL range
>= 200 bps, A <= 10, no weekend surcharge, genesis fixing time named;
(2) pauses swaps and deposits -- deposits are shares priced at the
stale fixing, a synthetic swap -- in the weekend window
[Fri 21:30, Sun 22:30) UTC and whenever the centre fixing is over
30 h old, so Monday stays paused until a fresh fixing recentres it
and holidays pause by age alone; a missing or backwards clock refuses
fail-closed; (3) recentres only on a strictly newer fixing, so
replaying an old fixing never reopens it; (4) weekdays charges
5 + ceil(50 * sqrt(centre age / 1 day)) bps (30 bps at 6 h, 55 at
24 h, 61 at the 30 h cap). Withdrawals and claims never pause: they
price nothing, and LP exit is never trapped. Journal/replay carry the
class, fixing times, clock and fee; legacy and class-A pools are
unchanged. SOL-04's KKT routing is not adopted here: the cross-leg
genesis that made sequential routing arbitrageable is already refused
(G6), and B11's findings were C4/G4/M3.

**Who pays.** The trader pays the staleness fee, split 80% LP / 20%
insurance / 0% protocol as every swap fee; the LP bears the residual
weekday adverse selection beyond the fee (measured above, never
subsidised by the fund, which covers the holder's peg); the user bears
the pause -- 49 h a week (29.2%) plus the wait for the next fixing --
and wider slippage, in exchange for never being quoted a stale fixing
as if it were a live rate. The pool earns 0 while paused. No network
fee arises in emulation; a real recentring keeper is paid as section
14 already decides.

**Limits, named at closing.** Unbound emulation with a caller-supplied
clock: no signed class-B round, bound pool, or fixing feed exists yet,
so the fixing time is an assertion until a class-B pair is wired
through the oracle, and that wiring must derive it from the signed
round, never the caller. The 50 bps/sqrt-day and 30 h constants are
scenario-chosen, not calibrated on real fixing gaps. Vault
mint/redeem and DLC settlement are untouched by this pause. "24/7 with
the same rate at 3 a.m. on Sunday" remains false for class B and must
never be claimed for it.

## 28. SOL-03 global R factor rejected for Tier 1; candidate stays disabled

Decided 2026-12-17 (hard mode, slice B12) by internal council,
numbers from `scripts/council_r_factor.py` through the real
lifecycle CET, `insurance.gap_obligation_sats` and the disabled
candidate `cap_ladder.corrected_redemption_factor`, conservation
asserted, emulation labelled; evidence pinned in
`prototype/tests/test_r_factor_decision.py`. Declared scenario:
100 vaults x US$ 1,000 (the tier-0 cap), 2x, fund 5% of supply in
BTC at US$ 100,000, so the fund falls with BTC.

**The corrected algebra is right; its carrier does not exist in
Tier 1.** SOL-03's anti-bank-run proof rests on one atomic O(1)
update of a global redemption scale over fungible supply.
Section 23 settled v1.0 as bilateral and non-fungible: no
transaction spans independent 2-of-2 CETs, a gap settlement
burns that vault and pays its holder all collateral plus what
the fund covers (sections 18-19), and the uncovered residual is
a realised loss, not a remaining protocol liability. Three
measured consequences:

1. **Correlated gap: R has no base.** All vaults at the same P0,
   r = 0.40: collateral US$ 80,000, deductible 500, fund pays
   2,000, uncovered 17,500 -- and remaining supply is 0, which
   the candidate refuses. Applied pre-burn it re-cuts a liability
   the burn already extinguished (double count). At r = 0.485 the
   5% fund is already just over US$ 75 short, reproducing the
   ruler's "about -51.5%"; at r = 0.25 uncovered is 48,250.
2. **Mixed cohorts: R taxes the safe, pays the wrong person, and
   manufactures the run.** 25 vaults gap (P0 100k, P1 40k), 75 are
   safe (P0 70k, 0.571x, CET user leg US$ 1,002.51 at peg).
   Who pays today: gap hedge providers lose their side inside the
   US$ 20,000 collateral, gap holders pay the 125 deductible and
   the 2,875 uncovered, the fund pays 2,000 out of past fees,
   safe holders pay nothing. R = 0.961667 would cut US$ 38.33
   (3.833% of face) from each safe vault -- but a CET total is
   fixed, so cutting the user leg pays that vault's hedge
   provider, not the gap holder; paying the gap holder needs a
   third output no pre-signed CET has, and keeper-side collection
   is bypassed by broadcasting the CET on L1. The incentive is
   not marginal: US$ 38.33 against a ~US$ 1.00 redeem fee, so
   leaving pays until the network fee alone reaches 93,327 sats
   per vault. The agent cascade (declared exit costs up to
   US$ 6.00, 25 holders able to act per round, no atomic carrier)
   re-spreads the same bill 38.33 -> 57.50 -> 115.00 per holder
   and empties the base: the loss concentrates on whoever is
   slowest, exactly what section 18 rejected for snapshots.
   Incentive arithmetic, not a behavioural prediction.
3. **Permanence breaks par.** R never restores, so a new
   US$ 1,000 vault after the event carries a US$ 961.67 claim at
   par cost -- nobody mints -- or new vaults are exempt and R is
   not global, with two classes of the same currency.

**Modified forms considered, with numbers.** Ex-ante
mutualisation is the honest version of the same bill and it is
already the insurance fund: paying the mixed-cohort shortfall up
front needs a 12.19% fund pre-crash against the 5% target (1.86/yr
income in the section 22 scenario), and the homogeneous r = 0.40
bill needs 48.75% -- a fund-size and disclosure question for B8's
quantified-haircut item, not a reason to change safe vaults'
terms after the fact. R as a reporting-only index adds nothing
to section 18's exact per-holder allocation. An opt-in
mutualised class is a Tier-2 pool shape, gated by section 23.

**Decision.** The global R factor is **rejected for v1.0 Tier 1**;
the corrected candidate stays built, tested and disabled (a test
pins that no live module calls it), because its algebra is the
right starting point if a fungible ledger ever exists. The
uncovered residual stays where sections 18-19 put it -- the gap
holder, after collateral and fund, allocated reporting-only,
never socialised ex post onto vaults that kept their terms.
Adversary point recorded: this leaves a P0-timing lottery (the
old cohort loses 11.5% of face uncovered in the mixed case, the
new cohort nothing); the council's answer is that each vault's
floor and fund coverage are disclosed terms chosen at open/roll,
and the fix for the lottery is fund size and disclosure (B8), not
retroactive terms. **Reopening gate:** the section 23 Tier-2
gates -- a mature verifiable bridge or demonstrated fungibility
demand, a single ledger where the update is genuinely atomic
with settlement, a recipient for the cut inside the settlement
transaction, and a par-mint rule after R < 1 -- all four, with
numbers, before any wiring.

## 29. Fee-market survival: plain CPFP, mandatory cap, the roll is the child (A12)

Decided 2026-12-17 (hard mode, slice A12), implemented in
`prototype/fee_market.py` (21/21 tests), rehearsed on regtest in
`prototype/regtest/rehearse_fee_market.py`, full record in
`docs/fee-market-survival.md`. Every vault transaction carries its
miner fee inside pre-signed or co-signed signatures, so RBF is not a
unilateral escape: a replacement needs signatures the losing party
has no reason to give. The escape production Bitcoin actually
offers is plain CPFP, and that is the mechanism adopted. TRUC v3
and Pay-to-Anchor exist in production and were measured on this
machine's regtest, then rejected as the CET default: an unspent
ephemeral anchor is dust, so a CET is either package-only or
self-relaying, never both. Nothing depends on v3, package relay,
or any unactivated proposal.

**Mechanism and who pays.** A settling CET or a refund is bumped by
either party spending its own payout, at the bumper's cost alone;
the counterparty's output never moves. A rolling CET gets no
standalone child -- the roll spends both payouts, so the roll
itself is the CPFP child, priced by `roll_cpfp_fee_sats`, and the
HP pays in both roll shapes (larger top-up or smaller withdrawal;
the user pays 0); a standalone CET bump while a roll is planned is
refused. Funding can be bumped only through a party's own change
output; a roll only through the HP withdrawal output when one
exists. Limits stated plainly, not papered over: exact-input
funding with no change, and a top-up roll, have **no unilateral
bump path** -- keep a change output, or co-sign a replacement
while both parties still cooperate. In a fee spike the HP may
rationally refuse to roll at market, since the roll fee is HP's;
the fallback is settle plus the user's own CPFP bump, not a forced
roll.

**Numbers.** A two-output CET is 154 vB (1.30 sat/vB at the 200-sat
agreed fee); a one-input, one-output P2TR child is 111 vB, so
lifting the package to 50 sat/vB costs the bumper 13,050 sats, and
to 100 sat/vB on the single-output floor CET 22,000 sats -- 9.9%
of a 222,222-sat vault. A CPFP bump is therefore a peg leak for
the bumper alone, which is why the fee cap is a mandatory caller
argument with no default, and a bump past the cap is refused with
the reachable feerate named, never silently shrunk. The deadline
that makes this survival is the refund locktime: a CET still
unconfirmed then races a refund the party who profits from
unwinding at par can bump at will; `assess_deadline` answers on
caller-observed market and clock and says `cap_insufficient`, with
the shortfall, when the cap does not reach the market in time.
The module fetches no feerate and invents none. The child is v2
and signals RBF, so the bumper can replace its own child if the
market moves again -- unlike the pre-signed parent.

**Evidence and limits.** The regtest rehearsal uses real mempool
acceptance, RBF replacement and miner block assembly with the
block shrunk so twenty competitors are a spike: real selection,
emulated scale. Neither it nor the snapshot emulation claims
anything about mainnet mempool depths or future feerates. No
driver yet watches a live mempool and fires a bump automatically;
the builder returns an unsigned transaction on caller-observed
state, market and clock, is not wired into Rust/CLI, and works in
integer sat/vB. Wiring a live driver is post-slice work, not a
claim made here.

## 30. Churn fixed one-way, haircut quantified, small-vault mining fees (B8)

Decided 2026-12-17 (hard mode, slice B8), measured in
`scripts/who_pays_abm.py` (12 tests, conservation asserts on every
path), full ledger in `docs/b8-who-pays-ledger-2026-12-17.md`.
Emulation only: declared scenarios, no real funds. This closes
the churn / time-to-target-fund / quantified-haircut items the
ruler left to the internal council, and section 28's fund-size and
disclosure question gets its numbers here.

**Definitions fixed.** Churn c is **one-way** -- notional minted
per year over average supply; steady supply redeems the same c, so
fee-bearing volume is 2c. The base ABM's "10x" was the two-way
total (c = 5); reading it one-way doubles mint/redeem income.
Second correction: the fund gets **60%** of mint/redeem fees (50%
direct plus 20% of the other half), not the 50% the base ABM
credited. Time from empty to the 5% fund, chained paths with
draws, 300 paths: base c=1 median 3.86 years (92% within 10);
c=5, 2.33 years (99%); bear c=1 median 4.97 years and only 62%
within 10 -- a BTC-held fund in a bear market may simply never
arrive, and supply growth (not modelled) would move the target
away.

**Haircut beyond the fund.** A 5% fund covers a 2x gap only to
**-51.46%** (bisection, not a quote); 10% buys only -52.62%. At
-60% the haircut is 17.50 per 100 supply (82.00% recovery; a
48.8% fund would be needed), at -70% 38.00 (61.50%), at -80%
58.50 (41.00%). The 1.5x class holds to -67.38%. Decision: the
fund is disclosed as deductible-plus-a-little, never as gap
insurance; the roll trigger and the collateral class are the real
protection, and any claim beyond that is false. No fund target in
reach of fee income changes this, so the 5% target stands as a
disclosure number, not a solvency promise.

**The hard finding, and the open item it creates.** L1 mining
fees from the actual transaction shapes (CET 154 vB, rolls
212-226 vB) are paid by the HP. In a flat-price weekly-roll year
at 20 sat/vB and 3% funding, miners take 403 bp of a 10,000
vault's notional against the HP's 240 bp funding share -- **the
HP loses 161 bp on a flat price before any BTC risk**. Mining-fee
breakeven notional: 16,701 at 20 sat/vB / 3% funding, 83,506 at
100 sat/vB, 250,519 at 300 sat/vB. Weekly L1 rolls are a
large-vault product; at small sizes a rational HP would not show
up. Which answer v1.0 adopts -- a minimum vault notional, a
mining-fee pass-through to the holder, or a longer roll cycle
(with its wider gap exposure priced) -- is an open internal
council item inside slice B10, to be decided with numbers before
the decided economics are wired; batching/omnibus remains gated
by section 23. It is not decided silently here, and it does not
wait on the owner: it is a technical/economic decision with the
numbers now in the tree.

**Limits.** 2x class in the ledger (1.5x in the base ABM and the
haircut table), daily steps, constant funding and supply, no
demand elasticity, no HP hedging or capital cost, no tax;
out-of-range settlements are clamped to the boundary split plus a
fund draw and counted -- an economic model of the intended
outcome, not settlement proof, since no CET exists there on
chain. Nothing here proves demand, liquidity, or that an HP shows
up at these terms.

## 31. Oracle transport: leaderless signed-evidence flood, no leader, no board in the critical path (A14)

Recorded 2026-12-17 at hard-mode integration 6, from the measured
harness (`prototype/oracle/liveness.py`,
`scripts/oracle_liveness_harness.py`, 11 tests), because slice A14's
criterion required the transport decision recorded, not only coded.

**Decision.** Price-round dissemination is a fixed schedule of
synchronous flood phases (6 report phases, one local vote, 6 vote
phases) over the carrier: every live operator broadcasts every valid
signed report it knows, then every ballot it knows. No leader
election, no view change, no bulletin board in the critical path, and
the carrier still never retries silently -- relaying is an explicit
signed-evidence phase, and per-phase silence/drop/late reports are
preserved, so absence stays evidence. Six and six because any
reachable pair of seven operators has a simple path of at most six
links. Equivocation is excluded with the signed pair as evidence,
never obeyed; a forged ballot is rejected on arrival; recovery is
the next sequence, never a retry of a stuck one (vote-once makes a
split sequence permanently unfinalizable, measured).

**Stated bound, measured (emulation).** A normal 5-of-7 round
finalizes whenever at least five honest live relaying operators are
mutually reachable through live honest operators over non-dropped
links whose delay fits the phase window, reports present at
dissemination start (six for stress): crash boundaries exhaustive
(normal 21/21 with two dead, 0/35 with three; stress 7/7 with one,
0/21 with two), all 63 normal bipartitions (majority finalizes iff
it holds the threshold, 4/3 finalizes nothing, wrong side never),
drop/delay/partition cases fail-closed outside the bound, never two
prices.

**Limits, not hidden.** Crash/partition/drop/delay liveness plus
start-of-round equivocation, NOT full Byzantine liveness: an
adaptive operator injecting a conflicting signed report to a subset
late can cost that round (measured fail-closed, never a wrong
price); signed-chain broadcast or view change would be the reopening
trigger if that cost is ever judged unacceptable. One process, one
virtual clock, caller-chosen fault parameters: clock skew, real
sockets, bandwidth, peer discovery, spam/DoS limits and a
confidential channel stay deployment limits. Threshold signing after
agreement is the separate A10 session; its liveness under the same
faults is not proven by this harness and is not claimed here.

## 32. Small-vault mining fees: capped pass-through, no hard minimum, weekly cycle stands; bonded capacity registry built (B10)

Decided 2026-12-17 (hard mode, slice B10) by internal council,
closing the item section 30 left open. Numbers measured by running
the B8 integer-satoshi who-pays ledger through
`scripts/council_small_vault_fees.py` (conservation asserted on
every path, scenario price 100,000, 3% funding, 400 paths per
stochastic cell); full record in
`docs/b10-bonded-capacity-and-small-vault-fees-2026-12-17.md`
(EN/PT-BR). Emulation only; nothing here authorises mainnet.

**Decision.** The holder reimburses the HP's CET and roll mining
fees at each roll, capped at the fee rate in the HP's signed
capacity commitment and agreed at inception
(`prototype/mining_fee_pass_through.py`). Flat price, 10,000 vault,
20 sat/vB: HP -161 -> +237 bp/yr, holder 375 -> 773 bp/yr all-in;
the surcharge is 40 bp at 100,000 and 3,983 bp at 1,000, quoted in
bp of notional before minting. Above the cap every satoshi is the
HP's own, because the HP co-signs the roll and influences the fee
paid; the funding fee stays explicit inception terms; a holder who
will not pay settles and supply shrinks (section 25); no L1 shape
changes. A hard minimum notional is rejected: breakeven 16,701 at
20 sat/vB but 83,506 at 100, a vault breakeven at 20 loses its HP
960 bp/yr at 100 with grandfathering, and exclusion protects
nobody in a spike -- section 22(4) is amended accordingly, the
inception minimum becoming a quoted cost disclosure, dust floors
unchanged. A longer cycle is rejected for v1.0: 28-day rolls cut
miners 403 -> 107 bp flat at 20 sat/vB but the HP still loses
282 bp at 100, bear out-of-range probability rises 0.5% -> 2.5% a
year on a stale strike (mean haircut 2.7 -> 8.4 bp, ~481 bp when
it happens, daily trigger checks flattering long cycles most), and
cycle length fragments oracle maturity, funding settlement and
keeper cadence. Reopening gate: measured trigger liveness and fee
percentiles from a live testnet. Limits stated: total system cost
unchanged, retail sizes still belong to section 23 batching,
protection is only as good as the offered cap, the cap bounds the
rate never the count of early rolls, and no demand elasticity is
modelled -- an HP can rationally offer the vault, nothing proves a
holder pays.

**Registry.** `prototype/hp_capacity.py` (20 tests with the
pass-through) builds section 25 prerequisite 1: BIP340-signed
commitments with exact field sets, bond UTXO checked through an
injected chain view at registration and again at reservation
(unspent, signer's, confirmed, at least the implied lock; no chain
view, no registry), one outpoint one live commitment, sequenced
revocation grandfathering vaults, utilisation per currency and
class where no capacity is a paused mint, post-reservation rate on
the decided capped kink, pause beyond capacity. Honest limit: a
bond UTXO is proof of funds at check time, not a slashable lock on
today's Bitcoin; the funded 2-of-2 output remains the only holder
collateral, the bond covers the lock not top-ups, and the price
argument must come from the authenticated round in the wired
motor. B10 stays partial: journaled accrual wiring, the signed v2
spot field plus M8, and the 1.5x class across fronts remain,
exactly as listed in the record.

## 33. Vault-id leak (C6/M4): cohort buckets, not digit decomposition; daily schedule; threshold and Rust grid wired (A15)

Decided 2026-12-17 (hard mode, slice A15), measured in
`scripts/a15_digit_vs_cohort.py`, built in
`prototype/oracle/cohort_attestation.py` (15 tests),
`prototype/oracle/threshold_cohort.py` (7 tests) and
`prototype/sfd-vault/src/cohort.rs` (3 tests), full record in
`docs/a15-vault-agnostic-attestation-2026-12-17.md` (EN/PT-BR).
Prototype only: no real funds, no mainnet, no live oracle.

**Decision.** The audit's M4 remedy is rejected in its literal form
and adopted in its purpose. Digit decomposition of the absolute
price costs 2,932 CETs per tier in whole dollars (3,373 in reais,
4,349 in cents) against 301 today, because every constant-payout
step interval needs a dyadic prefix cover; its advantage, serving
arbitrary third-party payout curves, is generality a fixed grid
never uses. Decomposing a bucket index keeps the CET count but pays
13 nonce DKGs and 13 one-shot burns per tier for the identical
settlement. Built instead: one announcement per (currency,
maturity) cohort with no vault id (the verifier refuses the field),
attesting which global 50 bp geometric bucket the settlement price
fell into; about 278 CETs per tier per vault, 2 nonce DKGs per
cohort at any size (200 per-vault at 100 vaults), attested price
within about 0.25% of true everywhere (arithmetic grid: 0.5% floor,
0.125% cap), no CET outside [0.5x, 2.0x] exactly as today. One
reveal settles the cohort; refusal censors everyone visibly or no
one. Both threshold tiers are wired over the bucket message
(5-of-7/6-of-7, FROST-signed announcements, per-share verification,
one burn per signer, below threshold nothing aggregates or burns),
and the Rust grid pins the representative table (buckets 0..=5500)
with cross-language message/point/plan vectors.

**Schedule.** One cohort per currency per UTC day, maturity 00:00
UTC, announced at least 8 days ahead, rolling 14-day agenda, event
id derived from (currency, maturity). Daily because the vault cycle
is weekly (section 32): a vault funded any day keeps a 7-day cycle,
where a weekly cohort would stretch or shrink vaults by calendar
accident; cost 2 nonce DKGs per currency per day at any vault count.
Standardized maturity is the price of the privacy.

**Limits, not claims.** A15 stays partial; exact remaining:
variable-length cohort pre-signing in the Rust transaction layer
(301-step shapes, encodings and verifiers), a regtest cohort CET
spend from threshold shares, driver cohort choice pinning
`cohort_set_id`, per-operator transport of the cohort event.
Privacy precisely: the tiers learn no vault id, entry, notional or
party and cannot single one out; funding amounts and timing stay
public, a one-vault cohort hides nothing from a chain observer, and
the bucket is a public price fact -- not anonymity. Digit
decomposition reopens only if the oracle must serve curves other
than the fixed grid, or clamped tail settlement is decided (its own
decision -- no tail CETs were invented here).

## 34. Economics wiring: journaled funding, capped pass-through, signed spot, M8 (B10)

Decided and built 2026-12-17 (hard mode, slice B10), full record in
`docs/b10-journal-wiring-signed-spot-m8-2026-12-17.md` (EN/PT-BR),
15 tests. Emulation in one process, offline: no real funds, no
mainnet, no token, no transaction built or broadcast.

**Decision.** Funding accrues in the insurance journal's own
`funding_accrual` shape at the capped kink on registry utilisation,
so the governance 800 bp forgery bound is never widened (985 bp
still refuses on the governance path, tested). Mint reserves bonded
capacity first, priced off the round being booked and filtered to
the vault's own HP key; no capacity is a paused mint. Replay
rebuilds the registry from signed commitments and requires every
journaled reserved/capacity pair to equal registry state at that
point, so forged capacity that insurance arithmetic alone would
accept fails the load. If every offer expired or was revoked under
a grandfathered vault, effective capacity is the reserved cents:
100% utilisation, the 12% cap, never a free vault and never a
blocked exit. At a roll the holder settles the funding payable in
full (floor-20% fund, remainder HP claimable); at redeem the keeper
settles it from proceeds; in a gap it stays unpaid per section 19.
CET/roll mining surcharges are journal entries crediting the HP
bucket, cap read from the signed commitment behind the reservation
and re-checked on replay, conservation asserted per transaction,
no surcharge in a gap settlement. The v2 round can sign the median
spot pair it already computed (both or neither, same tier
signature; spotless legacy rounds still validate, the wired motor
refuses them); mint pauses beyond 10% signed divergence before
booking; M8 reads spot from the booked round, 100 bp free band,
100% slope, 2,000 bp cap, proceeds to the fund. Numbers run, not
asserted, are in the record (e.g. 9,523 bp utilisation, 985 bp
funding, 20,989 sats a week on 11,111,111 sats; a roll at 100
sat/vB against a 20 cap bills the holder 7,320 sats, the HP bears
29,280 above the cap, miners receive 36,600).

**Limits.** The actual mining fee rate is a keeper chain
observation: the cap bounds what a lying rate can bill the holder,
it does not authenticate the rate. Holder payments are ledger
lines; nobody is proven to have paid, and refusal is the section 25
shrink case, not enforced here. Spot signing authenticates what
the oracle set attested, not venue truth. USD/EUR 2x only. B10
stays partial on one bit: the 1.5x class across L1 terms/CET grid
and the engine journal, plus its wiring regressions.

## 35. Co-sign refusal settles the CET, and is not fee-free in v1.0 (A13)

Decided 2026-12-17 (hard mode, slice A13), rehearsed in regtest,
record in `prototype/regtest/KEEPER.md` (EN/PT-BR). Test oracle,
caller-supplied co-sign status, regtest coins; no mainnet, no real
funds.

**Decision.** A co-sign refusal or timeout is never answered with
the pre-signed refund. At -30% the attested CET pays the user
158,730 sats and the refund would pay 111,011, so refunding a
refusal would pay the refusing party 47,719 sats for refusing and
unwind the vault at par. The table: attested and co-signed in
time, roll; attested and refused, silent past the deadline, or
signed too late, the CET settles alone (section 25); no attestation
at all, the timelocked refund, the only exit a 2-of-2 then has;
attested outside the grid, blocked, nothing broadcast. The co-sign
deadline is the earliest of the 240-second timeout, the signed
round's booking freshness minus a margin, and the refund locktime
minus a one-hour safety margin, so a CET never races the refund.

HP-refusal settlement is **not fee-free in v1.0**, the question
section 25 left to this slice: a timeout proves nothing about who
was silent, and an unsigned refusal and a manufactured timeout are
indistinguishable, so waiving the 0.10% redeem fee on either would
pay whoever learns to fake one. **Reopening trigger:** a signed
refusal over an authenticated co-sign transport, where refusal is
attributable evidence rather than an absence. Protocol fees remain
ledger numbers; no CET output collects one on chain.

## 36. Cohort buckets closed in emulation: variable pre-signing, regtest shares, pinned driver, per-operator event, 1.5x band (A15)

Decided and built 2026-12-17 (hard mode, slice A15), closing the
five remainders named in section 33 and the v1.0 ruler. Prototype
only: no real funds, no mainnet, no live oracle. Emulation is
labelled emulation throughout.

**Variable-length pre-signing (Rust).** `cohort_tx.rs` is the real
two-party MuSig2 exchange over the cohort plan, not a secret-holding
shortcut: a `CohortSet` in which no vault is representable,
`cohort_set_id` byte-identical to the Python canonical hash (pinned
cross-language vector), nonces domain-separated by cohort/tier/
bucket, conservation asserted per CET line and per transaction,
secret-free gates that re-derive plan, adaptor points, transactions
and fees from the terms and the pinned set, and an own `SFDC` v1
encoding whose header binds vault id, set id and an explicit count.
Payouts are not stored, so a tampered payout is unrepresentable in
the blob. The fixed 301-step per-vault path and its `SFD1` encoding
are untouched. Measured counts: USD 278 CETs per tier at 2x
(buckets 3072-3349), 360 at 1.5x (2990-3349); EUR 278/359; BRL
277/359.

**1.5x cohort band [P0/3, 2.0x].** Exact integers in both
languages (`total_multiple * representative >= P0`), identical
pinned vectors, no tail CETs, representative semantics declared.
USD 1.5x signs 82 cushion CETs the 2x band never signed. A real
defect was found and fixed with a regression: the Python plan had
no class parameter and silently applied the 2x band to any total,
leaving the cushion uncovered while looking covered; the Rust side
had refused 1.5x by name, correctly.

**Regtest from threshold shares.** `rehearse_cohort_cet.py`, 26/26
checks on a throwaway Bitcoin Core regtest node (mocktime is an
emulated clock, labelled): the USD 1.5x cushion bucket 3000
(~0.351x P0, absent from the 2x plan) settled by the 6-of-7 stress
tier and a EUR 2x bucket by the 5-of-7 normal tier, outputs checked
on chain against a plan re-derived in the script without importing
the code under test, conservation exact. Consensus negatives:
normal CETs `non-final` inside the stress window, a raw-adapted
CET with the real neighbouring-bucket secret rejected as an invalid
Schnorr signature. Gate and share-layer refusals are named as such,
never dressed as consensus.

**Driver pinning and setup.** Maturity is derived from the mint
(first 00:00 UTC at least 7 days out; a defect was fixed here: the
announcement agenda can never contain a fundable 7-day maturity,
and its docstring claimed otherwise). Tier keys are pinned by the
caller, never read from the material judged -- a self-signed cohort
with valid FROST signatures under attacker keys was accepted before,
and is refused by name now, with regression. The pin lives in a
hash-chained journal re-judged on reopen; WP5 setup consumes it,
creates no vault-id announcement, and judges every Rust figure
against an independent Python plan. Standardized cohort terms make
the vault id reproducible, which turned the legacy deterministic
MuSig2 nonce seed into a key-leak shape on a rebuilt setup; cohort
setup now draws fresh operating-system seeds per party per
invocation, proved by test (identical inputs, identical header,
different signatures).

**Per-operator event.** Announcements and reveals ride the section
31 leaderless flood; the cohort DKG, FROST announcement shares and
attestation shares are per operator over the existing authenticated
envelopes. The DKG is dealerless Joint-Feldman (not full GJKR: a
rushing dealer can abort selectively, group-key uniformity is not
claimed); no operator object holds another's share, proved by deep
object scan with a positive control. A real share for another
bucket is equivocation with cryptographic evidence, not a routing
error, because the catastrophic cohort case is the double reveal.

**Limits, not claims.** Logical operators in one physical process;
the cohort operator is in memory (no durable burn-before-reveal,
board or reshare -- folding cohorts into the durable tier operator
is the named remainder of that layer). WP5 cohort complete and roll
refuse by name: settlement is proved in regtest and the recorded
WP5 exit is the signed refund, but reveal-to-broadcast wiring and
roll from a cohort CET do not exist yet. The driver stays 2x only.
Vault id is not unique per cohort/terms/parties; fresh seeds close
the key leak, lifecycle confusion deserves its own decision. No
live oracle, liquidity, peg or operator independence is proved.
Privacy precisely: non-singling-out by the oracle, not anonymity --
funding amounts and timing stay public.

## 37. Per-vault tail CETs: the refund cliff is closed, cohort tails are not (C8 adversarial)

Decided and built 2026-12-17 (hard mode, from the C8 final
adversarial pass). Prototype only: no real funds, no mainnet, no
live oracle. Sections 30 and 33 recorded the clamped tail split as
"the model of the intended outcome, not settlement proof" and
"its own decision"; this is that decision, for the per-vault path.
The defect it closes was measured, not hypothetical: on the
US$ 10,000 / P0 US$ 90,000 example (C = 11,111,111 sats), the 2x
grid paid the whole vault at -50.0% and had no CET at -50.1%, so
the only L1 exit was the refund -- each side's own collateral,
49.9% of face to the user, a ~50-point cliff for a 0.1% print and
a direct bribe incentive at the floor. Above the cap the refund
mirrored it: at +100.1% the user kept BTC worth 200.1% of face and
the HP lost the upside it had bought.

**Design, and why it is attestable.** The per-vault oracle event
in this code is an enumerated-outcome DLC, not digit
decomposition: the outcome message binds (vault id, step,
price_bps, user sats, HP sats), the adaptor point is
`T_m = R + e_m*P` under the announced nonce, and the oracle
reveals exactly one `s_m`. Tails therefore need no new
cryptography and no mechanism Bitcoin does not have today: two
more announced outcomes. Step 301, price strictly below the
step-0 price: the whole vault to the user, HP 0, stated directly
as total/0 (never re-settled at the rounded boundary cent, which
on an odd or rounded P0 could leave the HP a few sats).
Step 302, price strictly above the step-300 price: exactly the
cap split. `price_bps` carries sentinels (0 and 4,294,967,295 --
unbounded below/above, never a price and never a roll trigger);
`price_cents` is the boundary, labelled as such. Boundary prices
themselves still settle steps 0/300; one cent outside settles
the tail, cent-for-cent in both classes, judged against the
grid's own rounded end prices. The announcement descriptor now
commits `"tail_outcomes": 2` (steps stays 301) in Rust and both
Python oracle modules, byte-identical; a pre-tail announcement
is a different event with a different set id and fails closed,
never silently upgraded. Pre-tail SFD1 encodings likewise fail
closed by length. 303 CETs per tier are pre-signed in the
single-oracle and both threshold-tier paths; fees follow the
existing rule (301 single output, fee off the user because the
HP share is 0; 302 fee off the HP share). Conservation
user + HP = total holds for all 303 outcomes, both classes.
Tail transactions are byte-identical to the floor/cap CETs; what
differs is the outcome message, the adaptor point and the
per-step nonce seed, so a step-0 reveal does not complete 301
(proved in library tests and by consensus refusal on regtest).

**Numbers after** (same example, % of face at that price, before
fees): 2x -50.1% 22,222,222 sats to the user (99.80%, was
49.90% by refund); -60% 80.00% (was 40.00%); +100.1% the cap
split 5,555,556 / 16,666,666 (100.05%, was 200.10%); 1.5x -70%
33,333,333 (90.00%, was 30.00%); 1.5x +100.1% 5,555,556 /
27,777,777. Continuous at both boundaries, no cliff, and the
refund is again what it was meant to be: the exit for oracle
silence only.

**Ledger consistency.** `cet_for_price` stays grid-only in
Python (roll guards and the insurance gap path key on "no grid
CET"); `outcome_for_price` never returns None. The engine gap
settlement below the floor already paid the whole vault in the
ledger and is now backed by tail 301 on L1; redeem above the cap
settles tail 302 with the normal fee, journaled and replayable.
A roll from a tail is refused by name everywhere (Rust builders,
engine, lifecycle, auto-roll): the actual price is unknown, only
the boundary, so no successor can be priced from it -- settle
the tail and reopen on fresh terms. The keeper broadcasts tails
as settlement-only. Old journals replay unchanged (the auto-roll
blocked message accepts its exact legacy string on replay only).

**Honest limits, not claims.** A tail is a capped split, not the
peg: below the floor the vault is worth less than face (the
insurance obligation is real and its L1 bearer is still the
named post-v1.0 limit), above the cap the user gains past face
(125% at +150%) and the HP's gain is capped -- an HP prices that
in funding. **Cohort tails do not exist yet**: cohort buckets
still end at the band and fall to refund outside it; that is a
separate front with its own design (aggregated tail buckets in
the event, or another form), and no per-vault number above
applies to a cohort vault. *(Dated amendment, 2026-12-17, same
day: that separate front then decided and implemented cohort
tails in emulation -- section 38 below supersedes the preceding
sentence. The original text stands as the record of this
section's scope; no per-vault regtest number above becomes a
cohort number, because no cohort tail CET has been spent in
regtest.)* WP5 driver completion is not wired to
tails (it burns the oracle nonce before the Rust cross-check;
wiring needs that order reversed), the router backstop still
refuses out-of-band quotes (journal-pinned; admitting 302 needs
a versioned quote decision), and lifecycle `settle()` records
the redeem-fee line on 301 where the engine gap path charges
none. Regtest evidence is the single-oracle 2x USD path
(`prototype/regtest/rehearse_tail_cets.py`, both tails confirmed,
wrong-outcome reveals refused by consensus); threshold-tier
tails are library-tested, not yet rehearsed on chain. Early
(unilateral, pre-maturity) settlement in the threshold path is
unchanged by this section.

## 38. Cohort tails: full-table enumeration, 5,501 buckets a tier (C8 adversarial)

Decided by the internal council and implemented in emulation
2026-12-17, the cohort half of the C8 finding section 37 closed
per vault. Full record, criteria fixed before counting, measured
unit costs, every option counted and the reasons each was
rejected: `docs/cohort-tail-council.md` (Portuguese pair
alongside). This section is the numbered summary, not a second
derivation. Offline and labelled emulation only; no real funds,
mainnet, token or live oracle.

**Defect.** A cohort vault pre-signed only its band (USD
prototypes, US$ 100 at 90,000: 2x buckets 3072..3349, 1.5x
2990..3349). One bucket under the 2x floor completed nothing, so
the refund paid the user 111,111 of 222,222 sats where the floor
bucket paid 221,194; an edge print was worth a bribe of the whole
counterparty share, 50.0% of the 2x vault and 66.7% at 1.5x.

**Decision.** Every cohort vault signs all 5,501 buckets a tier
(0..5500): the band at its representatives exactly as before,
below the floor the whole total to the user, above the cap the
cap split (55,556/166,666 sats on the 2x prototype, 55,556/277,777
at 1.5x) -- the same clamp as section 37, so one crash never
settles two ways. The attested bucket is clamped to the pinned
table and the message layer refuses a bucket past it. It was the
only complete shape with no new trust, liveness or reconciliation
surface: one nonce, one reveal, announcement format untouched, no
reference price a cohort can refuse in a volatile week; privacy
improves, because every vault of every class and entry signs,
stores and sends the same count and byte sizes. Extended band was
rejected outright (the same cliff in sats, moved); window plus
aggregated tails refuses entry exactly when volatile; digit
decomposition multiplies nonce ceremonies and liveness by 13;
the coarse second event is the pre-designed successor, at the
pre-registered reopening trigger in the council record.

**Price, measured, not hidden.** About 38.5 CPU-seconds of
pre-signing a vault in release, both parties and aggregation
included (roughly half a party), 759,340 bytes stored, about
1.08 MB a party on the wire -- roughly 8-19 times the
alternatives; a provider with 10,000 cohort vaults signs about 53
CPU-hours a week and stores 7.6 GB. A cheap phone was not
measured: no physical hardware exists in this project, so phone
time is an unmeasured limit. Debug setups cost about 293
CPU-seconds each against 38.5 in release, so cohort-heavy suites
belong in release. Exactly one CET ever confirms, so network fees
do not differ by shape; each party pays its own CPU, storage and
wire.

**Implemented and proved in emulation.** Python and Rust
whole-table plans with the band pinned at its indices, clamped
attestation, a verifier that refuses a band-only plan by name,
gates and messages whole-table, a transaction-layer test
completing a below-floor bucket (single output, total minus fee)
and a cap-tail bucket from the reveal alone while a neighbouring
reveal still refuses, and a regression that failed on the old
code: every bucket settles and conserves, clamps exact, no
one-bucket jump reaches 1% of the total.

**Honest limits.** No cohort tail CET was spent in regtest: the
rehearsal derives the whole-table plan independently and still
spends band and cushion rows, so a cohort tail spend is a named
open C8 item (`GATES_C7_C8.md`), not evidence claimed here. Early
roll at +/-30% stays cooperative only on the cohort (and
threshold) path; what closed is that refusal plus a crash now
settles at the clamp at maturity instead of the refund. The
insurance fund, protocol fees and the cap still have no L1
carrier between bilateral strangers; adoption, live liquidity and
real peg stability remain post-v1.0 limits.

## 39. Grid deviation is not the deductible's job: geometric grid v2 adopted, 50 bp gap first loss stands (C8 remainder 4)

Decided by the internal council 2026-12-17, criteria fixed before
counting and every option counted with who pays per line:
`docs/grid-deductible-council.md` (Portuguese pair alongside),
`scripts/council_grid_deductible.py`, regression
`tests/test_grid_deductible_council.py`. Offline, labelled emulation
and declared scenarios; no real funds, mainnet or token.

**Category error corrected.** The 50 bp deductible acts only below
the floor, where tail 301 pays the whole vault and no grid CET is
chosen; the grid deviation (wired, every US$ 1: worst -50.4 bp at
2x, +83.0 bp at 1.5x, signed means -0.43/-0.00 bp) occurs only in
band, a bilateral holder/provider transfer the fund never sees.
Section 19's "absorbs grid noise" is superseded; its 50 bp
first-loss rule stands unchanged.

**Decision.** Per-class or measured-plus-cap deductibles rejected
(the holder pays more in the crash, the in-band worst unchanged);
finer linear rejected (501 CETs at 1.5x, +66% weekly pre-signing,
worst still at the floor); holder-favourable rounding rejected
(about 1,342/1,492 bp/year systematic against a 240 bp/year provider
funding share); fund reimbursement rejected (one-way option, about
333/370 bp/year against 60 bp/year of fund share, and no L1 carrier,
section 35). Adopted: **constant-ratio grid v2, same 301 grid CETs
plus tails**, peg and endpoints exact, 150/150 (2x) and 184/116
(1.5x) intervals below/above the peg, prices pinned in ppm of P0
with hashes locked by test, exact-midpoint selection (the wired 2x
50.4 against an exact 50.0 is legacy double rounding). Measured in
emulation: exact worst **23.2 bp (2x) / 30.0 bp (1.5x)**, means
+0.02/+0.04 bp, zero extra CETs, CPU, bytes or trust; mean absolute
deviation honestly unchanged (11.55/14.93 bp). The cohort table was
already geometric (201/200); the per-vault grid was the outlier.

**Open, named.** Decided, not wired, so C8 remainder 4 does not
close: versioned grid terms/id (legacy vaults settle v1), pinned
table and selector in Python lifecycle, oracle announcements, Rust
CET, threshold and WP5, spec amendment, cross-language vectors, a
regtest settlement near the 1.5x floor. Interim declared surface:
in-band tolerance 50.4/83.0 bp, bilateral, the fund does not cover
it. Reopening trigger: a wired v2 worst above 50 bp in any class,
or a fund L1 carrier existing (remainder 3), which would make
reimbursement priceable again.

**Status, cycle-2 integration (2026-12-17).** Wired, versioned:
`grid_version` in terms and vault id (v2 tag byte, v1 bit for bit and
still every default), the pinned ppm table once per language, the
exact-midpoint selector, single-oracle and threshold announcements,
tier-operator sessions, ledger/engine/keeper/router/insurance, Rust
CET/threshold/roll and the WP5 driver; cohort modes refuse the token
(the cohort table is its own geometric grid). Measured on the wired
code, every US$ 1: v2 worst **23.2 bp (2x) / 30.0 bp (1.5x)**,
signed means +0.02/+0.04 bp, mean absolute 11.55/14.93 bp --
unchanged, as the council said. The declared tolerance is therefore
per version (v1 50.4/83.0 bp, v2 23.2/30.0 bp), bilateral either
way, and the fund covers neither. At integration the parallel router
quote v2 (section 42) was threaded through the pinned grid version
and locked by a seam test: a v2 vault quotes its geometric row in
band and tail 302 at the boundary cent both versions share. Exact
remainder: **v2 early settlement is not wired and refuses by name**
(its trigger edge is a council choice, not arithmetic -- at exactly
0.7x P0 the 2x selector names step 73, priced past the trigger line);
the Rust roll trigger shifts fail-closed by about 10 bp of price at
that edge; **no v2 regtest settlement yet**. Remainder 4 is wired,
not self-closed; the closing council judges it. The fund carrier of
section 43 now exists for closed insured cohorts, so the reopening
trigger above is live as a pricing question only -- reimbursement
was not adopted here.

## 40. C8 code remainders: refund grace floor, no redeem fee on 301, WP5 tails pre-checked (2026-12-17)

(Numbered 40 at hard15 integration; the parallel grid/deductible council kept 39.)

**Refund minimum grace (remainder 6).** `refund_tx` now refuses a
locktime inside `REFUND_LOCKTIME_MIN_GRACE_SECONDS` = 86,400 s
after maturity -- the grace every driver already fixed, made the
library floor. Until now maturity + 1 s built on the
single-oracle path, and the threshold/cohort tier-window check
alone passed +3,601 s (checked, not assumed; both setups rebuild
the refund through `refund_tx`, so one floor closes all three
paths, plus signing, receiving and stored-setup decode). Why a
day and not the normal tier's 3,600 s: the window must cover the
attestation, the normal CETs' 3,600 s delay, median-time-past
lag, fee congestion and a keeper offline for hours; why not
more: a silent oracle would lock both collaterals longer for no
named threat (ceiling unchanged, one vault cycle). Declared
cost: silence is detected at maturity, the exit opens a day
later -- exactly the drivers' behaviour, no longer negotiable
away. The Python keeper registration refuses inside the grace
too (a custom +1 s locktime registered there and failed only
later, in Rust). Old stored setups with a shorter grace now fail
decode by name; every driver wrote 86,400 s. Two regtest
rehearsals that built +3,600 s refunds now use the grace day
(not re-run in this front).

**No redeem fee on tail 301 (remainder 5c).** One rule, one
source (`lifecycle.redeem_fee_for_outcome`): grid and 302, the
user pays 10 bp of the gross BTC leg; 301, nobody pays. The
engine gap path -- the authoritative exit the insurance
obligation keys on -- never charged it; lifecycle `settle()`
recorded 222 sats on the prototype vault only because the tails
arrived after the fee code, so one crash settled two ways. The
claim below the floor is already impaired, the HP share is 0,
and the insurance shortfall keys on the gross total, so the fee
would be covered by no one. (Protocol fees have no L1 carrier on
any outcome, section 35; that limit is not the reason.)
Declared cost: a bounded 10 bp step at the floor (user net
222,000 sats at step 0, 222,222 one cent below, prototype
vault), the engine's pre-existing boundary, inside the
50.4/83.0 bp grid deviation. Conservation asserted per line:
user net + HP + fee == total. A lifecycle journal written in the
one-day window with a 301 fee line now re-derives as a mismatch,
loudly, not silently accepted.

**WP5 completion wired to tails, burn last (remainder 5a).** A
secret-free Rust `check-cet` mode decodes the setup (re-deriving
and verifying every outcome and the refund) and prints the row
and actual transaction outputs; the driver compares them with
its independently derived expectation BEFORE `dlc.attest` burns
the oracle nonce, for every outcome. 301, 302 and the grid floor
settle -- the floor was refused as a "zero-fee CET" and never
was one in Rust (one output, user pays the 200-sat relay fee out
of the whole vault, regtest-confirmed on 301 in section 37), and
refusing step 0 while settling the byte-identical 301 would be
incoherent. `confirm-cet` binds the one-output shape too, and a
roll from a tail refuses by name in the driver (302 would
otherwise reopen at the cap price on a sentinel). Proved through
the real binary: tampered setup refuses with no used-nonce
registry, then the honest setup settles 301; 302 at the exact
cap split; floor single output. Offline with fake UTXOs -- no
tail was broadcast by this driver on any network, and the router
backstop (remainder 5, versioned quote) stays open.

## 41. Unilateral early settlement: first-passage event per vault, six-hourly cohort checkpoints (C8 remainder 2)

Decided by the internal council 2026-12-17, criteria fixed before
counting and every shape counted with who pays per line:
`docs/early-settlement-council.md`, `scripts/early_settle_options.py`.
Numbered here at hard15 integration (39 is the grid/deductible
council, 40 the C8 code remainders). Offline, regtest and labelled
emulation; no real funds, mainnet or token.

Bitcoin today has no covenant, no price and no transaction expiry, so
every real shape depends on the threshold oracle attesting: this
removes the *counterparty* from the early exit, never the oracle, and
no stronger claim is made. Per-vault threshold: a first-passage early
event, hourly, 184/196 added CETs at 2x/1.5x, one nonce DKG a vault,
every price past the trigger completing exactly one CET, tails
included, nothing in the band. Cohort: six-hourly stress checkpoints
(00/06/12/18 UTC), the delay asymmetry declared. Built the same day
at the oracle and transaction layers
(`prototype/oracle/early_settlement.py`,
`prototype/sfd-vault/src/early_settle.rs`; 12 Python + 4 Rust tests)
and consensus-proved on the threshold path in regtest, **11/11**
(`prototype/regtest/rehearse_early_settlement.py`: non-final before
locktime, wrong-step reveal refused by consensus, the -40% CET
confirmed about seven days before maturity from six real DKG shares,
refund dead afterwards).

**Not closed by this section:** two-party signing sessions and
encoding for early sets, driver/keeper/autoroll wiring (an early
settlement pays out; reopening a successor stays a cooperative roll
or a fresh vault), a cohort checkpoint spend in regtest, checkpoint
announcement lead time and board publication in the operator
runbooks, padding cohort early sizes. C8 remainder 2 therefore stands
as wiring-plus-cohort-spend in `GATES_C7_C8.md`; operator independence
and transport stay unproved (one process holds shares here).

## 42. Router quote v2 admits tail 302; funding is two named quantities (C8 remainder 5)

Decided and built 2026-12-17, criteria fixed before counting:
`docs/router-tail-quote-v2-and-funding-parameters-2026-12-17.md`
(Portuguese pair alongside). Emulation only; no real funds or mainnet.

**Quote v2.** Version 1 refused every out-of-band backstop price as
"no CET exists" -- false since section 37, and journal-pinned.
New entries carry `quote_version: 2` plus the explicit outcome
(step, `grid` or `tail_above_cap_302`, boundary price); absence is
version 1, replayed byte for byte; a stored version that is not 2,
or v2 fields that do not recompute, fail closed. The version is the
code's, never a caller input, so there is no downgrade to shop for.
Strictly above the step-300 price, 302 pays exactly the cap split
the engine redeems, one fee rule (10 bp), stability and fundability
unchanged; the tail's `cet_price_cents` is the boundary, named as
such, never an attested price. Measured flat: cap cent, cap+1,
1.5x and 5x the cap pay the identical sats, so pushing a print
across the cap gains exactly 0 sats. **Tail 301 is refused by name
before booking** -- `gap_settle` is that exit (whole vault, no
redeem fee, the insurance obligation derived there); the test proves
the same unburned round then gap-settles. Routing a gap settlement
plus its draw into a fresh mint is a new mechanism and is **not
built**; nobody may read this section as 301 routed. The composed
and fractional routers inherit v2; execution and replay bind the
engine redeem's step, boundary and attested price to the quote.
Cycle-2 seam: the quote prices the input vault's pinned grid version
(section 39 status), locked by test.

**Funding, one source of truth.** The capped kinked curve of sections
21-22/34 is the fee in the wired motor: 300 bp a year on notional to
80% utilisation, linear to a 1,200 bp hard cap at 100%, mint pausing
past it, floor-20% fund / remainder HP. There is no 1% floor and 3%
is the base knot, not a choosable default. The [100, 800] bp
governance accrual bound survives only as a different quantity: the
legacy explicit rate (the composed keeper, which has no bonded
registry, still charges it and is not utilisation funding) and its
replay forgery bound, never widened to 1,200. In the wired motor the
legacy accrual after a funding accrual is zero-elapsed, so the two
never double-charge. `spec/params.json`, both whitepapers, RISKS R4
(12% is the holder's worst case) and the docs-sync needle moved
together; the old 1-8% band lives only under `superseded`, and a
test pins params, curve, bound and normative documents to each
other. Dated records keep their dated numbers. No parameter here has
met a real HP.

## 43. The fund's L1 carrier: closed insured cohort epoch fund, and what is impossible (C8 remainder 3)

Decided and built 2026-12-17, criteria fixed before counting, every
option priced: `docs/fund-l1-carrier-council-2026-12-17.md`,
`prototype/fund_l1.py`. Design, motor and simulations, NOT a product.

**Proved impossible in Bitcoin today.** A trustless open mutual fund
(arbitrary inflows, arbitrary claims) needs a covenant; script checks
signatures, hashes and time, never output amounts or "this spend pays
the people the oracle just shorted", and a pre-signed transaction can
only name a known UTXO and an enumerated outcome. Whoever can sign a
not-yet-enumerated fund spend can sign a theft. The same proof one
level up: **a global cap and a compulsory protocol fee are
impossible** -- two strangers can always fund a plain bilateral DLC
under a public announcement, pay no fee, and no consensus rule will
ever know a vault exists. Any document claiming a cap over all SFD
supply is claiming an issuer. Bond slashing likewise needs an
adjudicator committee. Bonded threshold escrow (a third of fund
income guarding the fund, the price operators also holding the money),
embedded bilateral reserve (a higher collateral class with an
insurance label) and the hybrids were rejected for v1.0 with numbers;
underwriter capital is named a post-v1.0 economic question.

**Adopted: insurance as a club good.** One epoch is one cohort
maturity; members may differ in entry price, class and notional.
Custody is the members, n-of-n, one Taproot output with a dead key
path -- no operator, keeper, provider or oracle can move a satoshi,
and no bond, because there is no custodian to bond. Insured terms v2
add a fee output to the vault funding transaction (the ledger's own
numbers: US$ 10,000 at 90,000, one week, 8,500 sats new, 1,833
recurring); a premium below dust refuses by name. One session before
any broadcast fixes the consolidation, the draws and the dissolutions.
Draws are enumerated per short bucket and adaptor-locked to the same
cohort attestation that settles the vaults -- no new oracle event, no
claim, no queue, no race; pro-rata haircut in the signed outputs.
The cap binds insured supply at enrollment, from the actual UTXO, and
uninsured vaults not at all. Rollover is interactive, dissolution
pre-signed: this claims epoch commitment, heterogeneity and churn
subsidy, **never permanent accumulation by mechanism**, and a 5% fund
still covers a 2x gap only to about -51.46%. One epoch of premiums is
0.078% of a -55% shortfall; nobody should read this as the peg made
safe.

Evidence: 36 offline tests and regtest **24/24** (whole 3,071-bucket
draw table pre-signed and secret-free recomputed before broadcast;
consensus refused the non-final draw and dissolution, a 2-of-3 theft,
a reused-signature theft and the neighbouring bucket's genuine
secret; the -70%-class draw paid the pro-rata haircut exact, a double
draw refused, a shallow crash paid whole with the remainder's
dissolution confirmed). Honest edges: one process held the members
and the test oracle, vault collateral outputs were placeholders, the
carryover was minted by the rehearsal miner instead of accumulated
over years, only spent buckets are chain evidence, no fee market
contested the fixed miner fee.

Exact remainder: the Rust vault transaction builder and the drivers do
not yet emit or carry the v2 fee output and the setup session
(specified, built and rehearsed in Python); no transport for the
setup session; the normal tier's draw table is library-shaped, not
chain-spent; the Portuguese pair of the council record. If the closing
council demands a global cap, the honest answer is that the demand is
for an issuer or a covenant, and the slice cannot close in Bitcoin
today. That choice is the council's, with this section as evidence.

## 44. Early settlement wired: cohort checkpoint spent, sessions, keeper, padding (C8 remainder 2)

Built 2026-12-17 on section 41's design:
`docs/early-settlement-wiring-2026-12-17.md`,
`docs/early-settlement-runbook.md`. It removes the counterparty from
the early exit, never the oracle.

The council's named code remainders are built and evidenced. Cohort
checkpoint spent under consensus, **15/15**: an in-band checkpoint
completes no row, checked row by row; about -40% confirmed days before
maturity, the same secret on the neighbouring bucket refused by
consensus; below the floor spent as a 2-digit tail prefix; the refund
dead afterwards. Two-party sessions and the `SFDE` encoding
(`early_wire.rs`): session bound to terms, plan and parameters,
`sign` consumes, aggregation secret-free with every partial verified,
hostile bytes refused by name. The chain-agnostic keeper
(`prototype/early_keeper.py`) checks every reported amount before
journaling, journals an in-band checkpoint as a no-op, and names the
cooperative successor in the same entry -- a priceless fresh vault on
a tail, so no sentinel ever becomes a reopening price. Padding to the
exact length of a 200/288-row cap (size metadata only; timing,
checkpoint count and chain data still show), and the operator runbook.

Exact remainder, not dressed up: **per-operator transport is specified,
not built** (separate processes, persisted burn state, authenticated
DKG/share/board channels, atomic reveal publication; every rehearsal
still holds shares in one process, and the regtest helper pre-signs
with both test secrets at setup, so the sessions are library-proved,
not driven over a wire in regtest); board polling, mempool watching
and CPFP firing take caller-supplied reveals and clock; the autoroll
successor is named, not executed, because Bitcoin today cannot force
CET outputs into a successor; grid v2 early settlement refuses by
name (section 39). Whether C8 closes on the v1.0 ruler depends on
whether the ruler demands transport inside "us and code" or records it
as the operator limit it also is. This section does not close it by
adjective.

## 45. Proposed to the closing council, not decided: translation policy and signed-format v3

**This section decides nothing.** It registers two proposals so the
closing council judges them with their prices attached, and so no
later reader mistakes either for a rule.

Translation (`docs/translation-policy.md`, EN+PT-BR;
`docs/c7-docs2-2026-12-17.md`): `ROADMAP.pt-BR.md` is complete and
`DECISIONS.pt-BR.md` is an index on purpose -- titles and line numbers,
English governing, locked by test so the commit that adds a decision
updates the index. "Translate everything" is priced at about 5,900
lines, and the proposed policy (normative surfaces paired, dated
evidence English, a full decisions translation only with an owner and
mechanical parity) is left to the council. The cycle's dated records
were deliberately not translated ahead of that choice, which would
have pre-judged it.

Signed-format name residue (`docs/signed-format-name-residue.md`): the
rename is **v3, not v2** (v2 is the threshold round), with two legacy
formats. The recommendation is to refuse a cosmetic migration that
either keeps the names in a public registry or destroys public
auditability of rounds; the exact v3 plan is written anyway, in case
the owner decides otherwise. `tx.rs` was likewise not split this cycle,
deliberately: a file move under three active settlement fronts turns
every merge into a conflict in the consensus-facing layer to save no
behaviour at all. Length is still not a measured defect.

## 46. Early settlement per operator: separate processes, durable burn, board-first reveal (C8 remainder 2)

Built 2026-12-17, cycle 3: `docs/early-operator-transport-2026-12-17.md`,
`prototype/oracle/early_transport.py`, `prototype/early_board_keeper.py`
(10 + 6 tests). Local emulation only; no live oracle, board or network.

One stress operator for one early event is now a real separate process,
both paths (cohort checkpoint, per-vault first passage), reusing the
oracle's envelopes, loopback carrier, encrypted locked state and
write-once board, inventing no cryptography. An operator attests only
its own observation -- no control channel commands a bucket; a signer
signs only an outcome it saw, from a set it saw observe it. All nonces
of the event burn in one fsynced save before any share is on a wire,
secrets destroyed in the snapshot; a process killed with SIGKILL after
burning re-sends the exact envelopes and refuses a different outcome by
name. Shares are encrypted pairwise to every signer, never plaintext,
never only to the proposer; aggregation and the board's write-once slot
are one code path, so no function returns an unpublished reveal. The
keeper polls the board with whole-chain re-verification, watches the
mempool and fires CPFP only where it is a party -- a third party cannot
bump an early CET, whose outputs belong to the parties; that limit is
stated, not worked around.

Exact remainder: provisioning is not the DKG ceremony (the split saw
every share); the digit-nonce batches (84 a day) and daily announcement
signing through these processes, and a fallback proposer schedule (one
designated proposer today; its silence is a liveness failure, its
equivocation can waste a nonce with the two proposals as evidence), are
the named next slices. The fund setup session is not transported, at
its stated price (section 48). Noise_XX and the Joint-Feldman
selective-abort key bias stay declared limits; independent operators, a
live network and public board, peer discovery, spam defences and real
price sources are post-v1.0 by nature. Corrected 2026-12-18 (section 50):
once the six shares exist, **any one signer** can aggregate and reveal
privately -- fixed outputs, the signed outcome, a timing head start;
six colluding operators are the larger power, attesting an outcome no
price named. Board-first bounds procedure, not the trust model.

## 47. Grid v2 early edge: the trigger is a price, so the zone is the selector's image (C8 remainder 4)

Decided by the internal council 2026-12-17, criteria fixed before
counting: `docs/early-v2-edge-council.md`, regtest
`prototype/regtest/rehearse_grid_v2.py` (12/12). This closes the edge
section 39 left refusing by name; it closes no gate.

Grid v2 separates "steps at or past the line" from "steps a trigger
price selects" at exactly one edge of four: 2x step 73, priced 700,602
ppm, 6.02 bp of P0 inside the 0.7x line, selected by a close at exactly
the line. Counted and rejected: the representative zone (a 10.13 bp
hole precisely where a refusing counterparty matters), clamping to 72
(+37.7 bp of face systematically to the holder, past the declared 23.2
tolerance, and one price settling two ways by timing), moving the
trigger (the hole renamed, `roll_due` and the early event disagreeing),
a special row (a CET no maturity grid carries, to save 8.6 bp at one
price). Adopted: **the price zone** -- 73/207 (2x, 170 outcomes with
tails), 124/228 (1.5x, 200), no hole, deviation at the line -8.6 bp of
face, worst the grid's own 23.2/30.0, the maturity row itself, no new
shape. Declared cost: one outcome in the whole system is priced inside
the line, honestly attestable only on a trigger close, so a reveal
without one is provably false against the signed rounds; a colluding
threshold gains a split closer to fair, not a larger one.

Wired: one signed `grid` field in the v2 announcement (absence is legacy
v1 byte for byte; hybrid descriptors refuse), `trigger_steps(class,
grid_version)` in Python and `early_trigger_steps(class, grid)` /
`is_trigger_step` in Rust, the roll builders judging the step set, not
the bps label (the roughly 10 bp fail-closed roll shift is gone), cohort
buckets confirmed grid-free. Spent in consensus 12/12: the early CET at
step 73 itself on a close at exactly 0.7x P0, and the 1.5x maturity CET
at step 1 near the floor, a split no v1 row carries. At integration the
parallel transport (section 46) was locked to the signed grid by seam
test: step 73 admits on a v2 announcement, 74 and the v1 twin refuse.

## 48. The fund's v2 fee output in the Rust builder and drivers (C8 remainder 3)

Built 2026-12-17, cycle 3: `docs/fund-fee-output-v2-wiring-2026-12-17.md`,
`prototype/sfd-vault/src/fund_fee.rs`, regtest
`prototype/regtest/rehearse_insured_funding.py` (18/18). Section 43's
builder half; its impossibility proof is untouched.

Insured terms v2 sit beside the legacy terms, never inside them: the
premium is the ledger's arithmetic floor for floor (US$ 10,000 at 90,000
for a week: 8,500 sats new, 1,833 recurring; the 1.5x twin pays the
same, the provider's cushion is not insured notional), a non-P2TR fund
script, an out-of-band rate and a sub-dust premium refuse by name, and
the insured id hashes every insurance field so v1 and v2 fundings are
never each other's transaction. One shared funding builder carries the
exact premium as output 1 on the user side; the v1 PSBT is byte-identical
to a vector captured before the change. Secret-free PSBT and final gates
refuse a dropped, shaved or redirected premium. The WP5 driver prices
the premium from `fund_l1.py` before Rust runs and requires agreement
satoshi for satoshi. Regtest 18/18: two members, consolidation and one
normal-tier draw pre-signed before broadcast, the draw non-final at
maturity + 1,800 and confirmed after maturity + 3,600 paying the
pro-rata haircut exact.

Stated plainly: at the WP5 driver's capped scale the premium is **84
sats of dust**, so every shipped WP5 vault refuses insurance by name;
nobody may read this as "WP5 vaults are insured". Exact remainder: the
whole normal-tier table enumerated, not re-signed (one bucket
chain-spent); **the roll transaction carries no v2 fee output** -- a
successor funded by `roll_tx` pays its next epoch only if the epoch
re-forms around a funding transaction; no fund setup transport, priced
in section 46's record (over 390 KB a member, over 25 MB and over
384,000 adaptor verifications a member at the 64-member cap: a chunked
manifest protocol and fast signing first, no subset demo); the binary
stays 2x. Insurance still cannot be made compulsory, and one epoch of
premiums is 0.078% of a -55% shortfall.

## 49. Routed tail 301: the mint leg is a trap, the exit-only route is built (C8 remainder 5)

Decided by the internal council 2026-12-17, criteria fixed before
counting: `docs/route301-exit-only-council-2026-12-17.md` (Portuguese
pair alongside), `prototype/route301.py`, 11 tests. Emulation only, one
keeper, one process, no L1 transaction.

Section 42 left "gap settlement plus its draw into a fresh mint" unbuilt.
Counted, that shape must not exist, four times: below the floor a
same-face mint cannot fund itself (at -60% the deficit is 5,583,332 sats
on the fixture) and the draw is holder-settlement escrow, not spendable
proceeds; any draw, and any breaker, pauses minting by decision, so an
atomic route refuses whenever it matters or routes around the pause --
and the composed keeper's manual `draw()` recording no ladder pause was
exactly the seam a naive route would mint inside; the ledger draw is
first-come, single-use and final (ten identical obligations against a
target fund pay 5,416,668, then 138,882, then 0, where pro-rata pays
555,555 each), so frictionless re-minting serially re-levers a thin fund;
and the boundary already pays a measured **28,614-sat cliff** for one
cent across the floor (fee waived, payable unpaid; sections 19/37),
unlike 302's flat boundary -- no document may claim 301's is flat.

Built instead: an exit-only route over a keeper that must carry a cap
ladder. Quote first, escrow never inside proceeds; execution atomic by
trial on a clone, the obligation derived by the composed keeper, the
single-use draw and the ladder pause in the same journaled sequence. A
fresh mint is admitted in exactly one case -- zero shortfall, no breaker,
not paused, same currency, fundable from proceeds alone, cap still judged
post-burn; every other mint refuses the whole route before booking, round
unburned, and the same round then exits. The route adds exactly 0 sats to
the manual sequence; replay is versioned and fail-closed against hostile
rechaining.

Exact remainder, for the closing council and the author: the ledger draw
stays first-come outside a cohort; the manual `draw()` still records no
pause of its own; escrow is still not payable per holder; the 28,614-sat
cliff is measured, not removed -- removing it means revisiting the fee
waiver or the unpaid payable, a decision, not a slice. No bonded capacity
composed, so the zero-shortfall mint proves cap, pause and fundability,
not a provider matching a crash mint.

## 50. The board verifies and the clock has a ceiling: H1/M4 of the final adversarial (2026-12-18)

The C8 final adversarial at `d79223f`
(`docs/final-adversarial-2026-12-18.md`) held the grid and tails
everywhere and broke the new seams. This section is H1/M4;
`docs/early-transport-h1-m4-fixes-2026-12-18.md` is the record.
Local emulation only; no live oracle, board or network. It closes
no gate.

H1 was one rogue operator killing an event forever: `publish`
verified nothing, the slot was the bare `event_id`, and one
non-JSON signed entry made `reveals()` raise for all events. The
fix is three layers, because a rogue can append signed entries to
the file directly: announcements **pinned** by whoever constructs
the board (pinning named as the trust act; a rogue-minted event
under the same id cannot re-pin it), publish verifying the reveal
against the pinned announcement before any slot exists, slots
bound to event, author and payload hash -- squatting the slot a
valid reveal will occupy requires already holding that reveal --
and readers verifying per entry, malformed or non-attesting
entries quarantined by name, taking no other event down. A board
refusal is never counted as success; the keeper still verifies
against its registered rows, two verifications trusting neither.

M4: `event_deadline` -- no threshold observation after **maturity
plus one TWAP hour**, no checkpoint observation after the next
checkpoint, and no new burn past the ceiling (late delivery of
shares burned inside the window stays allowed; `observed_at` is
still the signer's own claim, stated). Proposals are persisted
candidates and the standing one is selected only among those this
operator can itself verify, so a poison proposal blocks nothing;
inbox, observations, shares and equivocation evidence persist
across restart. The private reveal is corrected from six to
**one signer** once the shares exist (section 46 and the early
council amended in this commit). Exact remainder: `validate_outcome`
still accepts any user/hp sats for a valid step, because the
announcement carries no P0, mint or total -- binding the rows into
the announcement is a shape change for the closing council; two
viable signer sets at burn time can still waste a nonce, and the
fallback proposer schedule is still not built.

## 51. The epoch fund answers H2-H5 and M1/M2/M3/M6: ghosts bound, dissolution graced, maturity-only printed (2026-12-18)

`docs/fund-final-fixes-2026-12-18.md`; the five fund
`expectedFailure` regressions are ordinary passes and
`prototype/tests/test_fund_final_fixes.py` carries the new proofs.
Design and emulation, not a product; no gate closes here.

**H2 ghosts:** premium zero has no seat, 2..64 members, cumulative
contributions redefined as current fund ownership shares summing
to the fund exactly, and `verify_epoch_package` fails closed
without the epoch record and binds by name each derived premium
(fee slices plus surcharge), the contribution UTXOs, the carryover
identity, the consolidation recomputed and signed by every member,
the cap re-derived from the fund UTXO, and each tier's currency,
maturity and locktime. What it cannot check is stated in the code:
the UTXO will exist, the reference price was honest, the oracle
attests honestly. **H3:** dissolution no earlier than maturity
plus 3,600 plus a **7-day grace**, named in one place; an undrawn
fund locked a week past the normal draw is the honest cost.
**H4:** pre-signed remainder dissolutions for exactly the draws
with a remainder (4 of 3,071 buckets in the fixture), a sub-dust
remainder swept to the largest payout and declared, never an
unspendable UTXO. A short regtest run confirmed the changed shapes
in consensus; the full 3,071-bucket rehearsal was not re-run to
completion and stays evidence ahead.

**H5, the sentence every holder-facing document now prints: the
base epoch is maturity-only, and an early exit forfeits its cover**
(`maturity_only_early_exit_forfeits_cover` in the insured terms).
Indemnity was counted and rejected (claimant subsets: 1,835,008
subset-checkpoints at 16 members before rows, 2^64 at the cap).
Built instead, opt-in: a **parametric early tranche** as a separate
UTXO, pre-signed per checkpoint per 16-bucket digit-prefix band
(5,348 draws for 28 checkpoints in the fixture), adaptor-locked to
the checkpoint's own nonces, paying on the index, not on proof of
exit -- basis risk printed, not smoothed: riding out the crash
also collects, the shallow band is uncovered, the first broadcast
claim spends the tranche. Remainder: tranche funding consolidation
is the caller's, and no driver wires checkpoints into a setup
session yet.

**M1:** sub-dust shares skipped smallest-first and reallocated
pro-rata to members who can be paid, declared per plan; the deepest
crash draws, conservation exact, miner fees under a 1 sat/vB relay
floor refuse at formation. **M2:** premium band [100, 1,200] bp in
Python and Rust, pinned to the same numbers (the legacy 800 bp
journal forgery bound is a different quantity, widened nowhere);
the upfront L1 slice and the ledger funding accrual still have no
linking code, so both motors on one vault double-count -- a wiring
item, named. **M3:** insured terms carry the member keys and derive
the NUMS + n-of-n script, a caller script accepted only
byte-identical; Rust derives and verifies against the Python
vector. The WP5 driver block still carries only the script hex, so
the Python terms are the gate until the member keys are wired
through that CLI. **M6:** the premium has a risk part --
`risk_surcharge_sats` from the member's own gap shortfall at
60/50/40/30/20% of the epoch reference price, 5%/yr of that stress
proxy, +50% with early cover; the audit's subsidy inverts (2x at
P0 12,000,000 pays 21,135 against 18,683 at 9,000,000 and 13,383
for the 1.5x twin, one week, US$ 10,000 face). The level is a
declared council parameter, not calibrated actuarial science: no
loss history exists, and insurance here is a commitment device with
a small mutual cushion, not peg safety.

## 52. M5: the routed mint leg is removed without exception, the cliff is ledger-only and priced (2026-12-18)

`docs/m5-cliff-and-relever-council-2026-12-18.md` (Portuguese pair
alongside), numbers locked in `prototype/tests/test_route301.py`.
This supersedes section 49's one admitted mint case; the rest of
49 stands.

Section 49 admitted a fresh mint at zero shortfall. M5 reproduced
what that is: at floor-1 cent the proceeds fund a fresh face of
999,000 of the old 1,000,000 cents (**99.9%**), a second -60%
presenting a 10,822,523-sat obligation, while one cent lower the
shortfall is exactly 1 sat and minting pauses until a post-mortem.
A 1-satoshi trigger between frictionless fresh insurance and a
currency pause is not a defence. Counted and rejected: charging
fee and payable in the gap (unenforceable on L1, takes from an
impaired holder, rewrites journal shapes), waiving at step 0 (the
cliff moved), pausing the currency on any gap exit (a griefing
lever priced at one small old vault), capping the fresh face
(arbitrary, evaded manually). Chosen: **every mint leg refuses by
name, zero shortfall included**; the exit on the same unburned
round still works, and replay still accepts historical version-1
entries that carry a mint. The route is exit-only without exception.

The cliff, restated where it lives: **ledger-only**. On L1 step 0
and tail 301 both pay the whole vault gross, so the chain boundary
is flat; the 28,614 sats (about 12.9 bp of the fixture vault at a
week, about 160 bp at a year, rolls carrying the payable) exist
only where ledger fees are collected, and waiting below the floor
collects them with no satoshi downside. It steals from no vault;
the fund and the provider never collect the payable. No document
may call 301's ledger boundary flat, and if a fee carrier is ever
built it must be uniform or tapered across the boundary by design.
Honest remainder: this removes the frictionless atomic re-lever,
not re-levering through the normal path; bonded provider capacity
is still uncomposed, and the first-come, single-use, final ledger
draw outside a cohort remains the largest unfairness in the ledger.

## 53. The closing council: C7 and C8 judged on the ruler as written, 37/37 conditional on hosted CI, design 0.11.0 (2026-12-18)

This is C8 remainder 8, the closing council itself. It read the ruler
whole, the gate record with every addendum, the hidden clients
(`docs/hidden-clients-2026-12-18.md`), the final adversarial
(`docs/final-adversarial-2026-12-18.md`), the corrections (sections
50-52) and the evidence merged for it: the complete runs at `d79223f`
and at the final head `8f54a14`, the regtest matrix re-run and the
final-corrections regtest re-runs (`docs/complete-run-*.md`,
`docs/regtest-*.md`, all 2026-12-18).

**Verdict: C8 closes. C7 closes conditionally. 37/37 slices = 100% of
the design/motor/simulations on the closed ruler, conditional on the
first hosted run of the push workflows on the published head being
green; beside it, always, 40.8% of the full Phases 0-5 vision. NOT a
product -- adoption zero, no live liquidity, real stability/peg
unproven, mainnet only on the owner's new express decision.** The
condition is part of the number and may not be quoted away: if
`ci.yml` or `regtest.yml` on push comes back red, timed out or
unrunnable on the published head, C7 reopens automatically, the count
returns to 36/37 (97.3%) in the next commit, and it closes again only
on a green hosted run. The dispatch-only fund rehearsal and property
grids are not part of the condition (the fund was run whole locally,
24/24; a dispatch measures hosted time, it does not gate).

### Criteria, fixed before judging, derived from the ruler

No new ruler was invented to close. The council applied only what
`V1_RULER.md` already said on the day the denominator was closed:

1. **The slice text governs; remainders are an evidence list, not new
   slices.** The denominator is closed at 37. C7 is "hidden rigorous
   clients (manual-only, rigorous technician, hurried user) with
   grades"; C8 is "final adversarial pass + closing council on this
   ruler". A remainder blocks only if it shows the slice, or a slice
   already counted closed, is not true as claimed.
2. **Closed = code and tests/evidence in the tree; emulation counts
   and says it is emulation.** Independence, a live network and real
   prices were never in the denominator.
3. **The ruler's own post-v1.0 limits are never gates** -- its words.
   That list names, among others, seven independent operators, a
   real network, vetted Noise_XX, independent audits, adoption and
   liquidity, and "the insurance fund's L1 custody/carrier,
   protocol-fee collection and cap enforcement between bilateral
   strangers (named C8 remainder, not silently assumed)". Work built
   beyond a named limit does not convert its own unfinished depth
   into a v1.0 gate; otherwise building more would move the ruler
   backwards, and no ruler may punish evidence.
4. **A defect that falsifies a counted claim blocks; named depth does
   not.** Theft, broken conservation, settlement that does not exist
   in scope, a silent wrong number on the surface: blocking, as the
   tails were. Wiring beyond a slice's criterion, hygiene, an
   uncalibrated declared parameter, a refusal that fails closed by
   name: limits, printed, never smoothed.
5. **Calendar and the outside world are neither waited for nor
   faked.** The ruler's own precedent is A8: closed on regtest, the
   2026-12-22 Signet roll a dated observation with a pre-registered
   reopening trigger. Hosted CI is the same shape: it cannot run
   before the push that publishes it, the identical suites were run
   complete locally, so the hosted run is a pre-registered condition
   with automatic reopening -- not a claim that it already passed.
6. **Proved impossible is not a remainder** (global cap, compulsory
   fee, carrier between uninsured strangers, section 43; indemnity
   at the member cap, section 51).
7. **Grades are as delivered.** Client flaws must be fixed or named;
   no re-grade after fixes is invented, and no grade is claimed that
   no client gave.

### C7 remainders 1-4, judged

| # | Remainder as written | Judgement |
|---|---|---|
| 1 | No hosted CI; no complete run on the new head | **Complete run closed; hosted CI the explicit condition.** At `8f54a14`, clean tree: Rust release 165 passed 0 ignored, prototype 1,265 with the WP5 binary gate on, oracle 538, root 113, `simulate.py` exit 0, currency audit 167, docs-sync 133, regtest-offline 6, zero skips, zero `expectedFailure`. Regtest: 15 of 16 green at `d79223f`, then the five code-affected or uncompleted rehearsals green at `8f54a14` (fund whole table 24/24, insured 18/18, early 11/11, cohort early 15/15, cohort CET 26/26 in labelled release), the other eleven shown by import analysis to touch no changed module and not re-claimed on that head. Hosted CI has never run because the workflows are unpublished; criterion 5 applies, condition above. |
| 2 | Whitepaper/architecture rewrite | **Closed.** Both rewritten EN+PT-BR (tails, cohort, fund, per-path trust, evidence boundaries, maturity-only cover); this council updates their version and count, which is a stitch, not a rewrite. |
| 3 | Graded manual-only report; manual cohort/tail coverage; stale prototype README | **Closed.** Three personas graded at `d79223f`: manual-only **7.0/10**, rigorous technician **7.8/10**, hurried user **7.0/10**, before the fixes and quoted as such. Their majors were fixed (simulate citations and IOF, `--short`, manual replay inline and executed, missing ledger refused, glossary, rehearsal count exact) except the version bump, which is this section. Manual and prototype README current EN+PT-BR. No post-fix re-grade is claimed (criterion 7). |
| 4 | Named list: A15 record, company names, docs-sync version, `tx.rs`, English-only documents, toolchain pin, verification cost, acronyms | **Closed as a gate; three named limits remain.** A15 26/26 recorded with output and completed again at the final head; 379 company/venue occurrences genericized, endpoints configurable; docs-sync checks the version string everywhere it is declared; `rust-toolchain.toml` pins 1.100.1; `scripts/verify.py` parallel; glossary extended. Remaining, none a slice criterion (criteria 1 and 4): `tx.rs` unsplit at 14,258 lines (length is not a measured defect; a move in the consensus-facing layer for no behaviour), the signed-format name residue, and large translations -- the last two decided below instead of left undecided. |

**Section 45 is decided here.** The translation policy is adopted as
proposed: English governs; living reader documents get full
Portuguese pairs in the same commit; the decision record gets the
test-locked Portuguese index, not a drifting second source of truth;
dated evidence stays English, because translated verbatim output is
falsified output. A full decisions translation reopens only with an
owner and mechanical parity. The signed-format name residue (about
470 signed-wire venue labels, 47 Brazilian venue labels, 90 explorer
domains as working defaults, 11 code comments, 27 dated fee-schedule
citations, exactly as priced in `docs/signed-format-name-residue.md`)
is a **named limit against the author's convention, not a v1.0
gate**: renaming signed labels is a signed-format v3 that either
keeps the names in a public legacy registry or destroys public
auditability of past rounds. The v3 plan stands written; the owner
may order it at any time, and the next signed-format change for a
behavioural reason must carry the rename with it. No document may
claim the residue is zero.

### C8 remainders 1-8, judged

| # | Remainder as written | Judgement |
|---|---|---|
| 1 | No cohort tail regtest spend; threshold tails not on chain | **Closed.** Cohort tails 47/47, threshold tails 49/49, both re-run green in the matrix at `d79223f`; chosen buckets, one process, mocktime -- the emulation edge the ruler allows. |
| 2 | Unilateral early settlement absent on threshold/cohort | **Closed in emulation.** Mechanism (41), wiring and cohort checkpoint 15/15 (44), per-operator transport in separate processes with durable burn, board keeper and party-only CPFP (46), board and clock hardened (50), early rehearsals re-run at the final head. It removes the counterparty from the exit, never the oracle. Depth below. |
| 3 | Fund, fees and cap have no L1 carrier | **Closed beyond the ruler, and the rest proved impossible.** The ruler listed this carrier as a post-v1.0 limit, never a gate (criterion 3). What was built anyway: closed insured cohort epoch fund, whole 3,071-bucket table pre-signed, secret-free and spent 24/24 at the final head, Rust v2 fee output 18/18, ghosts/dissolution/dust/curve/risk bound (51), base cover maturity-only printed everywhere. Global cap, compulsory fee and any carrier between uninsured strangers are proved impossible in Bitcoin today (43). |
| 4 | Grid deviation past the deductible | **Closed.** Deductible is gap-only first loss; grid v2 wired, worst 23.2/30.0 bp against v1 50.4/83.0, early price-zone edge decided (47), both v2 settlements regtest-spent 12/12. |
| 5 | WP5 tails, 301 fee rule, router out-of-band | **Closed.** WP5 pre-checks secret-free before the nonce burns; nobody pays the redeem fee on 301, one rule one source (40); quote v2 admits 302 flat and refuses 301 by name (42); the routed 301 mint was counted, refused, and its last leg removed (49, 52). The 28,614-sat cliff is ledger-only, flat on L1 gross, priced and printed -- a declared unfairness, not a falsified claim. |
| 6 | Refund builder minimum grace | **Closed.** 86,400 s floor on all three paths, refusals by name (40). |
| 7 | Audit catalogue lag; DKG bias; Noise_XX | **Closed as a gate.** Catalogue re-checked row by row; Joint-Feldman selective-abort bias and vetted Noise_XX are the ruler's own post-v1.0 limits. B8 time-to-fund swap revenue is declared in the ruler. |
| 8 | The closing council not held | **This section.** |

The final adversarial pass was then run again on cycles 2-3 and
found five highs and six mediums; all were fixed or priced in
sections 50-52, every `expectedFailure` marker retired into a
passing test, and the complete suites and affected rehearsals re-run
green on the corrected head. A gate that demanded an adversarial pass
find nothing would be a gate designed never to be run honestly; the
criterion is that what it finds in scope is answered with code,
numbers or a printed limit. It was.

### The new us-and-code items, judged one by one

Rigorously, against criteria 1, 3 and 4 -- if the ruler demanded any
of these, the council would not close. It does not, and each stays
printed as a limit with its trigger, in the gate record:

- **DKG digit-nonce batches (84 a day) and fallback proposer.**
  Provisioning depth under A7/A10/A15, all closed in loopback
  emulation with independence explicitly not proved. Two viable
  signer sets at burn time can waste a nonce: liveness of an early
  event, with maturity settlement intact, not theft and not a
  counted claim. Trigger: real operators.
- **Rows not bound into the early announcement.** A misconfigured
  cohort can burn a nonce on a reveal no CET spends. Same shape:
  the early event dies, no vault pays the wrong split, maturity
  stands. A signed-shape change, to ride the next behavioural
  format change beside the v3 rename.
- **Chunked fund-setup protocol; roll transaction v2 fee output;
  parametric tranche driver; member keys through the WP5 CLI;
  ledger/L1 double counting.** All five are depth inside the fund
  carrier the ruler named post-v1.0 (criterion 3). Each fails
  closed or is fenced by name today: rollover and insurance are
  mutually exclusive in the driver, the Python terms are the CLI
  gate, base cover is maturity-only in print, and **both motors must
  not be run on one vault** until the linking code exists -- that
  sentence is the limit, and no surface may drop it.
- **Autoroll successor named, not executed.** A13 closed on the
  keeper's regtest roll; the early-exit successor is cooperative
  reopening depth, named by the keeper, never claimed as driven.
- **Binary 2x only.** A limit printed inside the closed A15/B10 rows
  themselves; the 1.5x class exists in terms, grid, cohort band and
  a regtest bucket.
- **First-come, single-use, final ledger draw; manual `draw()` pause;
  escrow not payable per holder; bonded capacity uncomposed; the
  M6 surcharge level.** The ledger's largest unfairness, said so in
  those words. Inside an insured epoch the draw is pro-rata and
  pre-signed; outside one there is no carrier to be fair with
  (section 43). B5/B8 closed as emulation with the haircut
  quantified; an uncalibrated declared parameter with no loss
  history is not a defect a council can calibrate away.
- **`tx.rs`, translation policy, signed-format v3.** Hygiene and the
  two decisions taken above.

None of this is relabelling to reach a number: every item was already
outside the 37 slice texts or inside a limit the ruler printed
before the work was built, and the two defects that did falsify
counted claims -- the missing tails and the final adversarial's
highs -- were built and fixed, not renamed.

### Full vision, re-scored on the same table: 40.8%, unmoved

Every partial was re-asked whether its roadmap criterion is now met.
None is. Manual roll on Signet 0.5 (the WP6 roll is 2026-12-22, a
dated observation); every row on Signet 0.5; threshold 0.5 (no
independent operators, real network or commercial feed); auto-roll
0.5 (regtest, not the threshold/rollup testnet); AMM pool 0.5
(emulation, Tier 1 has no pool); SATBRL 0.5 (regtest, test oracle);
formal verification 0.5 (property grids, not a proof); cap 0.5
(enrollment cap inside an insured epoch and code elsewhere, a global
cap proved impossible, nothing immutable); draw pause/post-mortem
0.5; forwards 0.5; later-currency designs 0.5. Rollup, public
testnet/bounty, audits, mainnet, scale caps, launches and second
audit stay 0. Arithmetic unchanged: 10.00 + 11.25 + 8.33 + 5.00 +
5.00 + 1.25 = 40.83, printed **40.8%**. Closing the laboratory ruler
moved the vision by exactly nothing, and that is the honest reading
of both numbers.

### Version: 0.11.0, not 1.0.0

A minor, by the recorded rule: decided design changes (39-52) and
two slices closed, one of them conditional. The changelog's own rule
reserves v1.0.0 for every slice closed through its gates, and C7's
gate has a hosted run still ahead of it; printing 1.0.0 before that
run would spend the condition this section exists to register, and
1.0.0 also reads to a stranger as a stable product, which this is
not at any percentage. If the hosted run is green, a later dated
entry may take the design to 1.0.0 under the mandatory label, or
keep 0.11.x on purpose; either is a decision, neither is owed.

**100% of the design/motor/simulations on the closed ruler,
conditional on green hosted CI as registered above, NOT a product --
adoption zero, no live liquidity, real stability/peg unproven,
mainnet only on the owner's new express decision.** Beside it,
40.8% of the full vision. The WP6 Signet roll on 2026-12-22 stays a
dated observation: if it fails, A8 reopens and the count falls.
