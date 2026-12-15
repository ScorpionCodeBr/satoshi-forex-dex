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
