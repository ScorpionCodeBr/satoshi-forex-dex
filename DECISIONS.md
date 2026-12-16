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
