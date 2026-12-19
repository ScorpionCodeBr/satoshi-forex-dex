# Phase 1 Implementation Plan — DLC Prototype on Signet (SFD)

## 0. Purpose

Build the first SFD vaults that actually run: one SATUSD vault and one
SATEUR vault on Bitcoin Signet, attested by a single oracle, rolled by
hand. Phase 0 proved the arithmetic on paper and in simulation
(`simulate.py`, 149 asserts, exit 0). Phase 1 proves the same
arithmetic on Bitcoin testnet, with real DLC transactions, a real
oracle signature, and a real manual roll — still with no real value
anywhere.

This plan is a working document. It makes no claim the prototype has
run. Every number in it is either quoted from `WHITEPAPER.md` /
`simulate.py` (both verified) or marked as a target to be measured.

## 1. What Phase 1 proves

1. **The payout math (§3.3) reproduces on Signet.** Every row of the
   SATEUR worked example — and the same rows for SATUSD — settles on
   chain with the payouts `simulate.py` predicts, within 1 satoshi.
2. **The cross rate is arithmetic, not a market (§3.4).** The
   SATEUR/SATUSD rate implied by the two vaults equals the oracle's
   EUR/USD within the 0.5% outlier threshold of §5. No pool is needed
   to make the cross true.
3. **The manual roll works, including the HP top-up.** At the −30%
   early-roll trigger (or at 7 days, whichever comes first) the old
   vault closes, a new vault opens at the new price, and the HP funds
   the difference out of pocket: 0.00102857 BTC on the prototype
   SATEUR vault.
4. **A single oracle can attest both legs.** One oracle publishes
   BTC/USD and EUR/USD; the DLC settles on the attestation. This is
   the prototype simplification of the 5-of-7 FROST oracle of Phase 2
   — it is not the production design, and the plan says so wherever
   it matters.
5. **The funding path is real.** The prototype is funded from a
   public Signet faucet, which bounds how big it can be and forces
   the scale decision in WP2.

## 2. Scope

**In scope:**

- 1 SATUSD vault + 1 SATEUR vault, single-oracle DLC, manual roll.
- Prototype scale: mint US$ 100 SATUSD and €100 SATEUR at the design
  rates (BTC/USD 90,000, EUR/USD 1.08, BTC/EUR 83,333.33). All
  prototype numbers are verified in `simulate.py` (prototype section,
  PHASE1_PLAN.md WP2).
- Oracle: one operator key, publishing BTC/USD and EUR/USD on a
  1-hour TWAP for settlement/roll.
- CLI driver + local JSON ledger recording every vault state.
- Runbook covering the whole lifecycle, so a second operator can
  repeat the run.

**Out of scope (later phases or the project owner's gates — not decided here):**

- AMM pool (Phase 2, first pool SATEUR/SATUSD, hybrid design already
  decided by the project owner 2026-12-07).
- Threshold oracle / FROST 5-of-7 (Phase 2).
- Auto-roll (Phase 2).
- SATBRL or any further currency (Phase 2 for SATBRL; width is frozen
  by the 2026-12-09 bottleneck plan — no new currency design in this
  loop).
- Rollup choice, BULL2 (tradable vs internal accounting), launch
  order of currencies — the project owner's decisions, untouched by this plan.
- Forwards (§4.4, Phase 4), audits, mainnet (Phase 3).

## 3. Prerequisites and tooling

The Signet environment is shared with the SATD and Satoshi Mirror
prototypes. Status at the time of writing (2026-12-10, recorded in
`prototype/WP1_ENVIRONMENT.md`):

| Item | State |
|---|---|
| `python3` 3.12.3, `bitcoind`/`bitcoin-cli` v32.1.0, `cargo`/`rustc` 1.100.1 | Present (check: `python3 scripts/check_signet_env.py` — green, including with a clean `PATH`) |
| Local node (`bitcoind -daemon`, Signet) | Running, stuck at block 0 — P2P egress (port 38333) is blocked on this VM. The node works as a wallet and offline signer; chain view comes from a public API. |
| Public APIs | `explorer A` and `explorer B` Signet APIs both answer (tip 334559 at the check); explorer B timed out twice the same morning — treat it as flaky, keep both endpoints. |
| Wallets `sfd-user`, `sfd-hp` | Created, loaded, unfunded (0.00000000 BTC). Addresses in `prototype/WP1_ENVIRONMENT.md`. |
| Faucet coins | **Not yet received — the immediate blocker.** Needs a browser (Turnstile captcha). See WP1. |
| DLC library | Evaluated 2026-12-10 (shared with the SATD run — same toolchain, same Taproot spec shape): `rust-dlc` 0.8 does not build end to end here (`dlc-manager` fails on rustc 1.100.1 via `lightning` 0.0.125) and its CET machinery is ECDSA, not the spec's Schnorr. No library choice made; the Schnorr adaptor prototype is done 2026-12-10 (`sfd-vault/src/adaptor.rs`, 7 tests — see WP2). See `~/workspace/satoshi-dollar/prototype/RUST_DLC_EVALUATION.md`. |

Install record and P2P-egress evidence:
`~/workspace/satoshi-dollar/prototype/SIGNET_ENV_SETUP.md`.

## 4. Repository layout

```
satoshi-forex/
  WHITEPAPER.md / WHITEPAPER.pt-BR.md   # spec (Phase 0, done)
  ROADMAP.md                             # Phases 0–5 (Phase 1 = this plan)
  PHASE1_PLAN.md / PHASE1_PLAN.pt-BR.md  # this plan
  simulate.py                            # all numbers, incl. prototype section
  scripts/
    audit_currency_math.py               # independent Decimal cross-check (§§3.5–3.14)
    check_signet_env.py                  # WP1 environment check (+ --self-test)
  prototype/
    WP1_ENVIRONMENT.md                   # WP1 state record
    Cargo.toml                           # Rust workspace (WP2)
    sfd-vault/                           # WP2/WP5: vault terms, CET grid, MuSig2 keys, adaptor signatures, CET builder, funding PSBT, refund tx, whole-grid CET pre-signing, received-set verification, CET completion, roll builder/signer + received-roll verification, received funding-PSBT verification (built, 67 tests)
      src/terms.rs cet.rs keys.rs adaptor.rs tx.rs lib.rs
    README.md                            # prototype status + numbers
    oracle/                              # WP3: attestation service + DLC announcement/reveal (built 2026-12-11/13, 38 tests)
    cli.py lifecycle.py tests/           # WP4: lifecycle driver + ledger (built 2026-12-11/12, 26 tests, dry-run only)
    runbook.md preflight.py              # WP7: operator runbook + WP5 preflight (drafted 2026-12-12, 10 tests)
```

## 5. Work packages

### WP1 — Signet environment

**Status: tools green, node up, wallets created, faucet pending.**

1. Run `bitcoind` in Signet mode (done — running, block 0, 0 peers)
   or connect to a public Signet RPC (fallback in use for chain view).
2. Generate fresh user and hedge-provider testnet keys, locally
   (done — wallets `sfd-user` / `sfd-hp`, addresses in
   `prototype/WP1_ENVIRONMENT.md`). Fresh testnet keys, never reused
   on mainnet, never holding real value. Record only public keys and
   addresses — never a private key, seed phrase, or wallet file.
3. Fund both wallets from the Signet faucet (OPEN — needs a browser).
   `faucet A` gives 1,000–10,000 sats per request (web form +
   Turnstile captcha, no usable CLI API); alternatives
   `faucet A`, `faucet B`, and the
   a staking-protocol candidate a chat platform faucet (0.00102 sBTC per address). Funding need
   per wallet: **0.00241111 BTC** (0.00231111 BTC collateral + 0.0001
   BTC fee budget) — about 25 requests per wallet at 10,000 sats, or
   3 a staking-protocol candidate requests per wallet (verified in `simulate.py`).
   Accumulate over several days if the per-request cap binds.
4. Send a test transaction between the two wallets and confirm it
   (OPEN — needs coins first; broadcast via the public API if the
   local node is still unsynced).

**Fallback scale:** if funding stalls, drop the prototype to US$ 10 /
€10 (0.00023111 BTC collateral per wallet — 4 requests at 10,000
sats). The payout math is scale-invariant (verified in
`simulate.py`); only the amounts change.

- Phase 2 mint/redeem backstop wired to the bound AMM
  (2026-12-15): the handoff is taken (new
  `prototype/router.py`), while WP6 on-chain rolls wait for
  the 2026-12-22 maturity. The router owns one bound pool
  plus one engine and quotes both routes for a EUR/USD swap:
  the AMM at its last booked centre, and the section 4.1
  backstop composed from two pre-opened vaults -- redeem the
  input vault whole (engine vaults have fixed mint sizes; no
  partial redeem exists) and mint a pre-opened unminted
  output vault whose fixed mint size is the route's net
  output, fundable only if the redeem proceeds (nearest-CET
  user leg minus the 0.10% redeem fee) cover the output
  collateral per side plus the 0.10% mint fee, leftover sats
  recorded as the user's BTC and not counted in the net. The
  better net wins (tie to the AMM); when the AMM cannot fill
  or nets below the caller's minimum -- or there is no pool
  at all -- the backstop executes instead of the swap
  failing. No caller-supplied price exists: backstop amounts
  are quoted from the two presented signed rounds (distinct,
  one per leg) and apply iff both book. Atomicity is by
  pre-checks plus a whole-route trial on an engine clone: a
  rejected leg (mint pause, normal tier during a breaker,
  replay) is recorded alone as evidence, the other leg is
  never presented, nothing else changes and no round is
  burned; pre-check failures (wrong vault state, amount not
  the vault's mint size, CET out of range, proceeds cannot
  fund the output, net below minimum on every route) book
  nothing. A backstop booking rejection does not silently
  fall back to the worse AMM route -- that policy choice is
  not made. The journal records both rounds, both quotes or
  exact refusals, the route and every amount; `from_dict`
  re-judges both subsystems, reconstructs their state at
  quote time from journal prefixes, and recomputes both
  quotes and the choice, so a forged amount, quote, refusal
  or route fails to load even with hash chains recomputed.
  Honest limits: one-process emulation, no rollup/token/real
  funds, no user wallet balances modelled, whole-vault
  denominations only, output vault pre-opened and pre-sized
  by the caller, booking is keeper policy not an L1 lock;
  fee split, A/range, LP shares and swap-pause-in-breaker
  remain open and none is decided here. Remaining: forwards
  and the fee-split/A/range decisions. 14 new tests.
- Phase 2 auto-roll keeper over the emulated engine
  (2026-12-15): the roadmap's auto-roll, while WP6 on-chain
  rolls wait for the 2026-12-22 maturity (new
  `prototype/autoroll.py`). The keeper owns one engine handed
  in already set up (the router's ownership shape: open/mint
  through `keeper.engine`), watches an existing open vault at
  generation 0, and advances one signed round per step. Not
  flagged due, the round books as a roll_check; a booked
  check that attests the +-30% trigger or maturity flags the
  lineage due with the price/maturity evidence recorded and
  awaits a fresh settlement round -- the check round booked
  once ledger-wide and cannot also settle. Flagged due, the
  next round rolls via the engine into the deterministic
  successor `f"{root}#r{generation+1}"`, which automatically
  becomes the watched vault (same lineage, generation+1, due
  flag cleared, top-ups/excesses surfaced exactly as the
  engine computed them, supply unchanged). Pre-checks refuse
  before booking so no round is burned, each journaled:
  successor-id collision with a foreign vault or booking pin
  (roll_refused, still due, no silent rename), price outside
  the CET range [0.5x, 2.0x] of P0 (blocked_out_of_range,
  due but unsettleable, still due), price reverted inside
  +-30% before maturity (due_lapsed, flag cleared, the same
  round presentable again as a check; a matured vault cannot
  lapse and rolls inside the band), and zero reopening
  collateral. Booking refusals (normal tier during a
  breaker, replay of the check round, malformed round) are
  recorded as evidence with the flag unchanged and the round
  unburned. No policy is invented: no roll fee charged (the
  open decision), no keeper reward, no cadence imposed --
  the caller presents rounds, and liveness is the caller's.
  The hash-chained journal stores each presented round, the
  booking/engine seqs consumed, flags and generation
  before/after, successor and every amount; `from_dict`
  re-judges the engine, rebuilds its state at each step from
  journal prefixes, and recomputes action, flags, successor
  and amounts, so a forged flag, action, amount or successor
  fails to load even with hash chains recomputed. Honest
  limits: one-process emulation, booking is keeper policy
  not an L1 lock, the WP6 on-chain roll is still Phase 1,
  top-ups are ledger numbers not proven payments, successor
  naming is keeper-local, no unwatch in this slice, and
  bypassing the keeper for a watched vault strands the
  watch. Remaining: forwards and the fee-split/A/range
  decisions. 15 new tests.
- Phase 2 emulated insurance fund + stability fee
  (2026-12-15): whitepaper sections 7/8 wired over the
  emulated engine (new `prototype/insurance.py`). The keeper
  owns one engine handed in already set up (the router/
  auto-roll ownership shape: open vaults through
  `keeper.engine`, mint/redeem/roll through the keeper).
  The fund is per currency, never pooled: target floor 5%
  of that currency's supply, funded by floor 50% of its
  mint/redeem fees (the other 50% recorded unallocated --
  the recipient split is still the open Phase 2 decision)
  plus floor 20% of its stability fee; AMM swap fees and
  roll fees are not routed (the whitepaper does not say
  so). Stability accrues per vault on the user-side
  collateral at P0, floor(collateral * rate_bps * elapsed /
  (10000 * 365 days)), matching the section 7 example
  (EUR 10,000 over 30 days at 3% accrues EUR 24.66 of
  value at P0); the rate is a caller/governance input
  validated to [100, 800] bps, default 300 -- the
  "algorithmic by HP liquidity" algorithm is unspecified,
  so none is invented and no HP-liquidity metric is
  modelled. Accrual only grows the vault's payable: fund
  and HP are credited only when stability is actually
  paid, at redeem, settled from the redeem entry's
  user_net (paid = min(payable, user_net), floor 20% fund /
  remainder HP-claimable, unpaid recorded as a shortfall,
  user_net_after_stability reported). A roll accrues the
  old vault and carries the payable to the successor
  (continuation, no settlement from the excess). Draws pay
  covered = min(fund, shortfall) from that currency's fund
  only, uncovered recorded as the pro-rata haircut amount,
  draw count per currency exposed (Phase 4 pauses scaling
  after any draw). Reporting: per-currency fund/
  unallocated/HP-claimable, target_cents and coverage_bps
  at an explicit reporting-only price that moves no funds.
  Pre-checks (tracked-open vault, rate bounds, checkpoint
  order, CET range, roll-due/successor freshness) raise
  before accruing or booking, leaving keeper state
  unchanged; a booking rejection leaves the accrual
  checkpoint standing (time passed) but routes, settles
  and carries nothing. The hash-chained journal stores
  every routing/accrual/settlement/carry/draw with amounts,
  balances after and consumed engine seqs; `from_dict`
  re-judges the engine, replays the journal recomputing
  every split/accrual/settlement/draw, and requires every
  applied engine mint/redeem/roll consumed exactly once,
  so a bypass transition or a forged amount/rate/balance
  fails to load even with hash chains recomputed. Honest
  limits: one-process emulation, the fund is ledger
  numbers not section 7's separate DLC vault (that custody
  is Phase 2 deployment), booking is keeper policy not an
  L1 lock, stability settles only at redeem and carries at
  roll, draw authorization and holder-level haircut
  allocation are not modelled, and there is no composition
  with router/auto-roll yet (each owns an engine).
  Remaining: forwards and the fee-split/A/range decisions.
  16 new tests.
- Phase 2 keeper composition, insurance + auto-roll
  (2026-12-15): the two keepers above now share one engine
  (new `prototype/composed.py`), while WP6 on-chain rolls
  wait for the 2026-12-22 maturity. Before this slice an
  auto-roll rolled through `engine.roll` directly, so the
  stability payable never accrued to the roll time or
  carried to the successor, and the insurance journal --
  which requires every applied engine mint/redeem/roll
  consumed exactly once -- no longer loaded. Now mint,
  redeem, manual roll, accrue and draw go through the
  insurance keeper, watch and step go through the auto-roll
  keeper, and a due step reaching booking rolls through
  `InsuranceKeeper.roll` via a new optional `roll_fn` hook
  on the auto-roll keeper (default unchanged: plain
  auto-roll still rolls through the engine alone), so the
  payable accrues to the step's `now` at its explicit
  `rate_bps` (the decided [100, 800] input, default 300)
  and carries to the successor the auto-roll keeper then
  watches. The full lifecycle -- mint, watch, check steps
  flagging due, auto-roll, redeem of the successor settling
  carried plus new payable -- runs end to end. A manual
  roll of a watched vault is refused (watched vaults roll
  through step); redeeming a watched vault stays allowed,
  with the watch stranded afterwards (still no unwatch).
  Composition starts clean (opened vaults only; adopting
  mid-life state is not approximated), pre-checks raise
  before accruing, booking or journaling in any journal,
  and a booking refusal is recorded with the accrual
  standing, the due flag still set and nothing carried,
  retryable on a fresh round. The hash-chained composed
  journal records each operation's inputs, consumed
  booking/engine seqs, outcome, carried/paid amount and
  sub-journal length ranges; `from_dict` requires the two
  embedded engines identical, re-judges both sub-keepers,
  rebinds them to the one engine and the roll hook, and
  replays the journal requiring the ranges to tile both
  sub-journals exactly, every booking referenced exactly
  once, every engine roll_check consumed by a check step,
  and each amount/rate/flag to recompute from the slice it
  claims, so a forged carry, a consistently re-rated
  accrual, a swapped sub-journal or a bypass transition
  fails to load even with every hash chain recomputed.
  Honest limits: one-process emulation, ledger numbers not
  DLC custody, booking is keeper policy not an L1 lock, no
  router composition yet (its mint/redeem legs would bypass
  insurance the same way), no unwatch, no mid-life adoption.
  Remaining: router composition and the fee-split/A/range
  decisions. 10 new tests.
- Phase 2 keeper composition, router backstop legs through
  insurance (2026-12-15): the composed keeper above now
  also composes the swap router when a bound pool is handed
  in (unopened; opened and re-centred through the composed
  keeper with explicit terms, no A/range defaults), while
  WP6 on-chain rolls wait for the 2026-12-22 maturity.
  Before this slice a router backstop swap redeemed and
  minted through the engine directly, so neither fee routed
  to the insurance fund, the input vault's stability
  payable never settled, the output vault was never tracked
  open, and the insurance journal no longer loaded. Now
  the router takes optional `stability_payable_fn`/`leg_fn`
  hooks (default unchanged: a plain router's quotes,
  entries and verdicts are exactly as before), quoting
  prices the payable after accruing to the swap's `now` at
  its explicit `rate_bps` -- fundable only if collateral
  plus mint fee fits the redeem proceeds after settling
  that payable (paid = min(payable, user net)), leftover
  computed from user net after stability, a quote itself
  accruing, booking and journaling nothing -- and execution
  keeps the trial-clone atomicity with the trial legs run
  on a trial insurance keeper over the cloned engine: a
  refused mint leg (breaker pause) is presented alone, so
  the input vault stays open and unburned and nothing
  accrues or routes; a refused redeem leg is presented
  alone, so its accrual stands and nothing settles; the
  other leg is never presented, no round is burned, and
  there is no silent reverse fallback to the AMM. An
  applied backstop routes both fees floor-50%, settles the
  payable floor-20% fund / remainder HP-claimable, and
  tracks the output vault open so it can be watched,
  stepped or redeemed through the composed keeper; a
  watched input vault may exit through the backstop,
  stranding its watch. The AMM route is unchanged and its
  swap fee stays in the pool, not routed to insurance (the
  whitepaper does not say so); stability making the
  backstop unfundable is a backstop refusal the AMM can
  still beat, and no route at all raises changing nothing.
  Caller errors (bad rate, now before the accrual
  checkpoint, untracked input vault -- required tracked
  open even when the AMM wins, since quoting always prices
  the backstop against its payable) raise before booking,
  accruing or journaling anything. Without a pool there is
  no router and the composed state and journal entries are
  exactly the insurance + auto-roll composition's. The
  composed journal records each swap's inputs (rounds,
  now, rate), both quotes or refusals, route, stability
  amounts, leftover, consumed booking seqs and
  insurance/auto-roll/router/bound length ranges;
  `from_dict` requires every embedded engine identical,
  re-judges every sub-keeper, rebinds them to the one
  engine and the hooks, and replays requiring the ranges
  to tile every sub-journal exactly, every engine and
  bound booking referenced exactly once, each swap's
  payable recomputed from the tracked collateral,
  checkpoint and payable at its explicit now and rate,
  each swap re-quoted from the subsystem state at quote
  time, and a refused leg re-trialled as the first refusal
  -- a forged amount, route, rate or linkage, or a
  transition bypassing the composition (pool opened,
  re-centred or swapped through a retained reference,
  output minted through the engine), fails to load even
  with every hash chain recomputed. Honest limits:
  one-process emulation, ledger numbers not DLC custody,
  booking is keeper policy not an L1 lock, whole-vault
  denominations only, output vault pre-opened and pre-sized
  by the caller, no user wallet balances modelled, pool
  opens only through the composed keeper, no unwatch, no
  mid-life adoption, no composition with forwards yet.
  Remaining: the fee-split/A/range decisions. 12 new
  tests.

- Phase 4 emulated EUR/USD forwards, early (2026-12-15):
  whitepaper section 4.4 as a one-process book (new
  `prototype/forwards.py`); launch stays Phase 4, after
  spot is proven -- this proves contract math and keeper
  discipline only. EUR/USD only (width frozen; the paper's
  EUR/BRL example is illustrative, no BRL added). The
  hedger is the section 4.4 exporter shape, selling an EUR
  notional at an agreed strike for the roadmap tenors
  7/30/90 days; settlement cash-settles the difference
  from a booked signed round (attested EUR/USD leg for
  spot, BTC/USD TWAP to convert the profit to sats, exact
  integer arithmetic), so spot proceeds plus forward
  profit equal the locked strike amount for every spot
  inside the DLC range. Premium and strike are required
  explicit inputs with no defaults -- premium is set by HP
  competition per maturity and no forward-points model
  exists in the paper, so neither is invented or modelled;
  inception terms are recorded agreements, not booked from
  a round (booking proves oracle facts, and the contract
  never uses inception spot), so no new booking purpose is
  added: check/roll/settle use the existing roll_check /
  settlement purposes with their breaker tier rules and
  single-use settlement. Collateral is derived from the
  engine CET range [0.5x, 2.0x] applied to both legs that
  move the payout (spot vs strike, conversion price vs
  inception BTC/USD): each side posts at least its bounded
  worst case -- hedger 2x and HP 1x the locked amount in
  sats at inception, asymmetric because the hedger is
  short EUR -- explicit excess is validated and paid back,
  and there are no margin calls. Outside the range the
  payout is bounded at the boundary with the capped leg
  and direction flagged, never silently approximated. The
  +-30% roll is an actual re-anchoring roll: check books a
  roll_check and records the due flag/evidence, roll books
  settlement against the old forward and opens the
  deterministic successor `f"{root}#f{generation+1}"` at
  the attested spot with the same notional, parties and
  maturity (the hedge date does not move), collateral
  re-derived with exact top-ups/excesses and a fresh
  explicit premium; no roll fee is invented. Pre-checks
  (early settlement, roll inside the band or at/after
  maturity, successor collision) raise before booking so
  no round is burned; booking rejections (normal tier
  during a breaker, replay) are journaled with state
  unchanged and retryable. The hash-chained journal stores
  terms, consumed booking seqs/round hashes, flags and
  every amount; `from_dict` re-judges the booking ledger,
  replays the journal recomputing collateral, flags,
  payouts and top-ups from the consumed booked rounds, and
  requires every ledger entry consumed exactly once in
  order, so a forged payout/required-collateral/flag fails
  to load even with hash chains recomputed. Honest
  limits: one-process emulation, collateral/premium/
  payouts are ledger numbers not DLC custody, booking is
  keeper policy not an L1 lock, no premium or
  forward-points pricing model, no importer direction,
  inception inputs are recorded agreements not
  oracle-proven; composition with router/auto-roll/
  insurance follows in the next slice. Remaining: the
  fee-split/A/range decisions. 15 new tests.

- Phase 4 forwards composed into the composed keeper
  (2026-12-15): `ComposedKeeper(eng, bound_pool=None,
  forward_book=None)` now also composes the forwards book
  above when one is handed in clean-start (empty journal,
  no forwards, empty booking ledger; a non-empty book is
  refused rather than adopted mid-life), while WP6
  on-chain rolls wait for the 2026-12-22 maturity.
  `open_forward`/`check_forward`/`settle_forward`/
  `roll_forward` delegate through the composed keeper
  with every term explicit exactly as `forwards.py`
  requires -- strike and premium are required agreed
  inputs with no default, the successor premium on a roll
  likewise, collateral derived there (explicit excess
  validated) -- and no premium model, forward-points
  model, fee or other policy is invented; read accessors
  (`forward`, `forward_is_due`, `forwards_journal`) mirror
  the pool accessors. Without a book the forward
  operations refuse and every other operation, journal
  entry and serialized shape is exactly as before this
  slice. Caller errors and pre-check refusals (bad terms,
  early settlement, a roll inside the +-30% band or
  at/after maturity) raise before anything is pinned,
  booked or journaled anywhere; a forwards booking
  rejection is journaled by the book and recorded in the
  composed journal faithfully as the refused outcome,
  state unchanged and retryable. The composed journal
  gains `forward_open`/`forward_check`/`forward_settle`/
  `forward_roll` entries recording the explicit terms,
  outcome, due flag/reason, payout/top-up amounts, cap
  flags, consumed pin/booking seqs and forwards length
  ranges alongside the insurance/auto-roll (and, with a
  pool, router/bound) ranges; `from_dict` strict-loads
  the book via `ForwardBook.from_dict` and replays
  requiring the ranges to tile every sub-journal exactly,
  every forwards booking-ledger entry (pins and bookings)
  referenced exactly once, and each entry's amounts,
  flags and linkage recomputed from the forwards slice it
  claims -- a forged amount, flag or linkage, or a
  transition made by operating a retained book reference
  directly, fails to load even with every hash chain
  recomputed. Honest limits: one-process emulation,
  ledger numbers not DLC custody, booking is keeper
  policy not an L1 lock, the forwards booking ledger
  remains separate from the engine/bound ledgers (the
  same signed round is a public attestation reusable
  across contracts; single-use is enforced per
  ledger/purpose as today), no unwatch, no mid-life
  adoption, and forwards launch stays Phase 4, after spot
  is proven. Remaining: the fee-split/A/range decisions.
  12 new tests.
- Phase 2 proactive share resharing over authenticated
  transport (2026-12-16): DECISIONS.md section 6 named the
  resharing protocol itself as the next oracle slice, over
  the transport kinds reserved for it, while WP6 on-chain
  rolls wait for the 2026-12-22 maturity. New
  `prototype/oracle/reshare_transport.py` refreshes a FROST
  tier's shares with the same threshold, participants and
  group public key: each dealer deals a zero-constant
  polynomial, broadcasting Feldman commitments whose C0 must
  be the identity (a non-identity C0 is a public attempt to
  move the group key and disqualifies the dealer, as do a
  wrong count, invalid point, context mismatch or all-zero
  polynomial), sending one confidential `reshare_share`
  subshare per recipient (no plaintext or broadcast subshare
  path exists), and the complaint round mirrors the DKG --
  a provably false complaint disqualifies the complainer as
  dealer, an invalid or absent `reshare_response` broadcast
  disqualifies the dealer and excludes its whole delta.
  One bound is deliberately tighter than the DKG: a delta
  polynomial's constant term is known zero, so threshold-1
  revealed subshares reconstruct it; if false-complaint
  carries plus repaired broadcasts would make that many
  distinct subshares of one dealer public, its contribution
  is excluded even if it repaired honestly. The qualified
  set must hold at least `threshold` dealers or the refresh
  aborts with the old sharing in force (a smaller set could
  be all-corrupt and know the whole delta, defeating the
  refresh; stress 6-of-7 tolerates at most one
  disqualification, normal 5-of-7 at most two). New shares
  are old share plus qualified subshares, verification
  shares update in public from the broadcasts, finalize
  asserts the pinned group key is unchanged, and the
  session binds roster, tier, oracle set, epoch, group key,
  threshold and the pinned old verification shares, so
  envelopes replayed across epochs/tiers/sets fail. A new
  broadcast kind `reshare_complaint` joins the transport
  contract symmetrically with `dkg_complaint`. Honest
  limits: old-share deletion cannot be proven (finalize
  drops the operator object's references only; callers must
  delete old shares and switch epochs together, and mixed
  old/new threshold sets fail to sign rather than signing
  under a wrong key), a threshold-1 coalition pooling
  subshares can reconstruct each delta, suspected
  compromise still needs emergency re-DKG/tier-key rotation
  rather than routine resharing, identity-key rotation is
  still undefined, broadcast is addressed-to-all not
  Byzantine agreement, in-process/emulated carrier only,
  and integration into the tier operator/operator state is
  the next slice. Remaining: that integration and the
  fee-split/A/range decisions. 19 new tests.
- Phase 2 resharing integrated into the tier operator
  (2026-12-16): `TierOperator` now runs the resharing above
  on its finalized tier key -- `begin_reshare(epoch=...,
  oracle_set_id=...)` with both inputs explicit (one tier
  operator cannot derive the oracle set id, which commits
  both tiers' announcements, and no refresh cadence or other
  policy is invented), `reshare_*` phase methods mirroring
  the `key_*`/`event_*` naming, `receive` routing by session
  so envelopes from a prior epoch replay into nothing, and
  `finalize_reshare` atomically swapping the stored share,
  verification shares, transcript and sharing epoch in one
  durable snapshot (group pubkey asserted unchanged, old
  share reference dropped; a failed save rolls back to the
  old sharing with the run still open). Resharing is
  between events only -- refused while any event is active,
  and beginning an event is refused while a resharing is
  open -- because an event captures the key sharing it began
  under (its participant, verification shares and
  attestation share all use it), so a mid-event swap would
  strand it in a mixed sharing. Epochs must exceed every
  epoch ever begun here and are durable before any resharing
  envelope can leave: an abort (fewer than threshold
  qualified dealers, or no valid subshare held) or a restart
  mid-resharing leaves the old sharing in force, consumes
  the epoch, and never resumes the dead run; a restart after
  finalize restores exactly the new sharing, and a snapshot
  whose sharing epoch, used epochs and transcript disagree
  fails to load (pre-resharing snapshots restore as the
  original DKG sharing, epoch 0). Honest limits: old-share
  deletion still cannot be proven (backups and snapshot
  rollback copies are outside the operator's reach),
  operators must switch epochs together -- a mixed old/new
  signer set fails to aggregate, and no routine resharing
  reunifies a partial switch (the two sharings pin different
  verification shares, so their sessions cross-reject);
  recovery is an emergency re-DKG / tier-key rotation, as
  for suspected compromise -- broadcast remains
  addressed-to-all, not Byzantine agreement, and the carrier
  is still in-process/emulated only. Remaining: the
  fee-split/A/range decisions. 10 new tests.
- Phase 2 oracle identity-key rotation (2026-12-16):
  DECISIONS.md section 6 recorded identity-key rotation as a
  separate limit -- resharing refreshes shares but never
  fixes a retired identity key, and a roster change needs an
  authenticated update with old and new key signing -- while
  WP6 on-chain rolls wait for the 2026-12-22 maturity. New
  `prototype/oracle/roster_rotation.py` is that update as a
  standalone certificate verified against a pinned roster,
  deliberately not a transport kind, because a rotation
  changes `roster_id` and no envelope under either roster
  could carry it without one side rejecting it as foreign.
  The certificate names the predecessor roster_id, a strictly
  increasing epoch, the one operator rotated, its old and
  new identity pubkeys and the full successor roster; both
  keys sign domain-separated canonical bytes binding every
  field (separate role tags), the old key authorizing the
  handover and the new key proving possession. Verification
  is fail-closed against the pinned predecessor: the
  successor differs in exactly that one operator's key, same
  operator set (adding/removing operators is a membership
  change, refused), new key distinct from the old and
  aliasing no other operator, old pubkey matching the
  predecessor entry, successor roster_id recomputed and both
  signatures re-verified on load, never trusted from storage.
  A chain verifier applies certificates to a pinned genesis
  roster with epochs exactly +1 per step and each predecessor
  link matching the previous successor, so gaps, replays and
  reordering fail and a certificate replayed against a later
  roster is refused; any failure raises with nothing
  partially applied. Honest limits: a compromised old key
  can rotate onto an attacker key (old-plus-new signing
  proves continuity, not legitimacy; suspected compromise
  stays an emergency re-pin/re-DKG out of band), a lost old
  key cannot rotate (no revocation path defined), peers must
  adopt the same chain head together -- sessions bind
  roster_id, so mixed rosters cross-reject rather than
  silently interoperate -- rotation takes effect between
  sessions/events, never mid-event (tier-operator integration
  is the next slice), delivering the certificate to all is
  addressed-to-all, not Byzantine agreement, and everything
  is in-process/emulated only. Remaining: that integration
  and the fee-split/A/range decisions. 17 new tests.
- Phase 2 identity rotation integrated into the tier
  operator (2026-12-16): `TierOperator.apply_roster_rotation`
  adopts one certificate above against the roster pinned
  here, at exactly the next roster epoch -- a gap, a replay
  of an applied certificate, a tampered certificate or one
  for a foreign roster is refused with nothing changed.
  Between events only: refused before the tier key is
  finalized (before the ceremony the roster is a genesis pin
  to choose, not a chain to extend), while an event is
  active and while a resharing is open, because every live
  session binds the roster it began under. Rotating this
  operator requires its new identity secret, checked
  against the certificate's new key; rotating another
  operator refuses any supplied secret, so no operator ever
  holds another's. The swap is one durable snapshot --
  genesis roster, full certificate chain and roster epoch
  persist together and are re-verified against each other
  on load (a dropped certificate, a substituted genesis or
  an epoch/chain disagreement fails to load; pre-rotation
  snapshots restore with their roster as genesis) -- the
  state-file header rebinds to the successor roster_id, a
  self-rotation re-encrypts the state under the new identity
  secret so the retired key no longer opens it, and a
  failed save rolls the whole swap back, state-file binding
  included. The tier key never moves: after rotation the
  successor roster signs and attests a full event, envelopes
  signed under the predecessor roster replay into nothing,
  and partial adoption cross-rejects at the next session
  instead of silently interoperating. Honest limits
  inherited: a compromised old key rotates onto an attacker
  key (continuity, not legitimacy), a lost old key cannot
  rotate, no revocation or membership change, certificate
  delivery is addressed-to-all not agreement on the chain
  head, snapshot rollback revives a pre-rotation state, and
  the carrier is still in-process/emulated only. Remaining:
  the fee-split/A/range decisions. 6 new tests.
- Phase 2 socket carrier (2026-12-16): the carrier stopped
  being only an in-process emulation. New
  `prototype/oracle/socket_carrier.py` carries the same signed
  envelopes over real TCP bytes on loopback: one length-prefixed
  canonical-JSON frame per envelope, capped well above
  transport.MAX_PAYLOAD (an oversize announcement closes the
  connection before the body is read), strict decode (duplicate
  keys, NaN/Infinity, non-object top levels and trailing
  garbage refused, never repaired), one monotonic deadline per
  whole frame so a slow-drip peer cannot hold a connection
  open byte by byte, and a per-node connection cap with excess
  connections closed on accept. The carrier authenticates
  nothing itself: the receiving operator verifies the
  envelope's signature/session binding exactly as in-process,
  and the ack reports only what receive() returned or that it
  refused, naming the error type only. `deliver()` mirrors
  EmulatedCarrier.submit routing (broadcast to every peer
  except the sender, directed to its one recipient); an
  unreachable, timing-out or garbage-answering peer is reported
  per recipient and never blocks the others, and nothing is
  retransmitted -- absence at the phase deadline stays the
  protocol's disqualification evidence. A full tier DKG
  commitment round runs over sockets with nobody silent, and a
  tampered envelope is refused by the operator's own
  verification over the wire. Honest limits: loopback only,
  refused in code for any non-loopback bind (seven independent
  operators on a real network stay a post-v1.0 deployment
  limit), no TLS/Noise -- confidential kinds stay encrypted to
  one recipient by the envelope layer, but metadata is visible
  on the wire and production substitutes an audited secure
  channel under the same envelope binding -- no peer discovery,
  no clock synchronisation, one envelope per client connection.
  Remaining: the fee-split/A/range decisions. 11 new tests.
- Phase 2 authenticated bulletin board (2026-12-16):
  transport broadcast meant "addressed to all", not Byzantine
  agreement -- a dealer could show different commitments to
  different subsets, and equivocation evidence existed only
  for an operator who received both versions, the common-view
  assumption the DKG/resharing inherited. New
  `prototype/oracle/bulletin_board.py` removes it for posted
  rounds: an append-only hash-chained board bound to the
  pinned roster and a caller context (the DKG session), each
  entry signed by the author's roster identity key over
  domain-separated canonical JSON binding roster, context,
  sequence, author, write-once slot, payload and the previous
  entry hash, the first entry chaining to the board id.
  Identical re-post is idempotent; a conflicting post to the
  same slot is refused and yields both signed entries as
  equivocation evidence verifiable from the pinned roster
  alone (a different author's conflict is slot squatting,
  refused the same way, not equivocation). Snapshots are
  portable JSON re-verified entry by entry on import --
  forged, tampered, reordered or dropped-entry snapshots
  fail -- and `check_common_view` compares two snapshots,
  naming the first divergent sequence of a fork while
  prefix-compatible views pass. Wired into the DKG commitment
  round behind an optional caller-supplied board (no board,
  byte-for-byte the old behaviour): the dealer posts before
  the envelope is sent, a recipient accepts a commitment
  envelope only when it matches the board entry for that
  dealer's slot, a conflicting pre-posted entry aborts the
  broadcast and disqualifies on the signed evidence, an
  unposted commitment is not recorded and is missing at the
  phase deadline, and a split-view dealer is caught by every
  board holder, not only by one who received both envelopes;
  an honest board round finalizes the DKG. Extended the same
  day to the complaint and response rounds: the complainer
  posts slot `dkg_complaint:<complainer>:<dealer>` and the
  dealer `dkg_response:<dealer>:<complainer>` (integer roster
  ids only, so slot names cannot collide) before the envelope
  is sent, a recipient accepts only a board-matching
  envelope, a divergent envelope is equivocation with the
  board payload standing as first-seen, an unposted complaint
  owes no repair and an unposted response leaves the
  complaint unrepaired at the deadline, a conflicting
  pre-post aborts only that broadcast (own signature is
  equivocation, another author's is squatting; the rest of a
  complaint/response batch still goes out), and late
  complaints and responses keep their deadline meaning --
  split-view complaint and response tests show the board
  catching what addressed-to-all accepted, and a full
  complaint-plus-repair round finalizes over the board.
  Resharing broadcasts were board-posted in the next slice
  below. Honest limits: in-process emulation, no consensus,
  board operator, availability, replication or deadlines
  invented -- the
  caller syncs the board before delivering envelopes
  (post-before-delivery), withholding stays possible as
  absence, forking stays possible and is detectable only by
  comparing snapshots between operators, payloads are public
  by design (never a private share), and a real replicated
  board run by mutually distrusting operators is a post-v1.0
  deployment limit. Remaining: the fee-split/A/range
  decisions. 13 board tests plus 13 complaint/response
  board tests.
- Phase 2 bulletin board for resharing (2026-12-16): the
  resharing broadcast rounds now post to the same board
  behind an optional caller-supplied board on
  `ReshareOperator` (no board, byte-for-byte the old
  behavior; a supplied board must bind this roster with
  context equal to the resharing session id, which already
  binds tier, oracle set, epoch, group key and the pinned
  old verification shares, or construction refuses). The
  dealer posts slot `reshare_commitment:<dealer>`, the
  complainer `reshare_complaint:<complainer>:<dealer>` and
  the dealer `reshare_response:<dealer>:<complainer>`
  (integer roster ids only, and the `reshare_` prefix cannot
  collide with the DKG slots even on a reused board) before
  the envelope is sent; the private `reshare_share` round is
  never posted. Acceptance mirrors the DKG: a recipient
  accepts only a board-matching envelope, a missing entry
  is unposted and not recorded (an unposted complaint owes
  no repair, an unposted response leaves the complaint
  unrepaired and the dealer disqualified at finalize),
  another author's entry disqualifies the squatter, and a
  divergent envelope is equivocation with the sender
  disqualified and the board payload recorded as first-seen
  through the unchanged record path -- so a board-posted
  non-identity C0 still disqualifies as a group-key-move
  attempt, a false complaint still disqualifies its
  complainer, and revealed subshares still count toward the
  threshold-1 reveal bound. A conflicting pre-post aborts
  only that broadcast (own signature is equivocation
  evidence verifiable from the roster alone, another
  author's is squatting; the rest of a complaint/response
  batch still goes out, and complaints owed are judged at
  the deadline snapshot so posting cannot cancel a pending
  complaint in the same batch), an identical re-post is
  idempotent, and late complaints and responses keep their
  deadline meaning. A full honest resharing over the board
  finalizes with the group key unmoved, and a split-view
  dealer is caught by every board holder. Honest limits:
  one-process emulation, no consensus, board operator,
  availability, replication or deadlines invented -- the
  caller syncs the board before delivering envelopes
  (post-before-delivery), withholding stays possible as
  absence at the phase deadline, forking stays possible and
  is detectable only by comparing snapshots between
  operators, payloads are public by design (never a private
  subshare), `TierOperator` does not wire a board for either
  the DKG or resharing yet, and a real replicated board run
  by mutually distrusting operators is a post-v1.0
  deployment limit. Remaining: the fee-split/A/range
  decisions. 14 new resharing bulletin tests.
- Phase 2 bulletin board wired into `TierOperator`
  (2026-12-16): closing the limit recorded above,
  `TierOperator` now takes an optional `board_factory` -- a
  caller callable `(roster, session_id) -> BulletinBoard |
  None` -- and asks it exactly once per live ceremony it
  runs: the tier-key DKG in `__init__`, the event-nonce DKG
  in `begin_event` and the resharing in `begin_reshare`,
  with the roster pinned at that moment and the ceremony's
  session id as the board context. Returning None runs that
  ceremony boardless, and the default `board_factory=None`
  is byte-for-byte the old behavior. The caller must give
  every operator the same board view (one shared board, or
  views kept synced) and sync it before delivering
  envelopes (post-before-delivery); mixed board/boardless
  operators are a liveness failure, since board holders
  reject the boardless operator's unposted broadcasts. A
  factory that raises, returns a non-board, or returns a
  board bound to the wrong roster/context is refused as
  `TierOperatorError` (the factory's own exception chained,
  not masked) before anything is consumed -- a failed
  `begin_event` does not consume the event_id, a failed
  `begin_reshare` does not consume the epoch, and a failed
  `__init__` creates no state file -- so a retry with a
  fixed factory succeeds; a non-callable factory is refused
  outright. Dead and inert reconstructions never ask the
  factory: the key DKG rebuilt on the restore path, a
  restored event's dead nonce DKG, and the inert key-DKG
  rebuild inside `apply_roster_rotation` run no ceremony,
  `TierOperator.restore(..., board_factory=...)` only
  stores the factory for the next live ceremony, and the
  first ceremony after a rotation is asked with the
  successor roster. A full key ceremony, event-nonce DKG
  and resharing over one shared board per session finalize
  with one group pubkey, identical announcements and the
  group key unmoved through the refresh; at tier level an
  unposted commitment is not recorded and is missing at the
  phase deadline, and a divergent commitment envelope is
  equivocation with the board payload standing first-seen.
  Honest limits: one-process emulation, the caller syncs
  the board before delivery, withholding stays possible as
  absence, forking is detectable only by comparing
  snapshots between operators, announcement-signing and
  attestation broadcasts are still addressed-to-all, not
  board-posted, and a real replicated board is a post-v1.0
  deployment limit. Remaining: the fee-split/A/range
  decisions. 6 new tier-operator board tests.
- Phase 2 bulletin board for announcement signing and
  attestation (2026-12-16): closing the limit recorded
  above, the `board_factory` is now also asked exactly once
  per announcement-signing attempt (`open_announcement_signing`,
  signer or observer) and once for the attestation session
  (`open_attestation`), with that session's id as the board
  context -- binding announcement hash, signer set and
  attempt, or announcement hash, outcome and signer set --
  so slots cannot collide across attempts, events, outcomes
  or signer sets. A signer posts slot
  `sign_commitment:<signer>`, then
  `announcement_share:<signer>`, and the attestation reveal
  posts `attest_share:<signer>` (integer signer ids only,
  so slot names cannot be separator-injected), each before
  its envelope is delivered; only material already
  broadcast in plaintext to all operators is posted -- the
  public signing nonce commitments, the FROST announcement
  signature share and the attestation share z, whose reveal
  to all is the protocol step itself -- so posting is the
  same disclosure as the envelope, and private shares are
  never posted. Acceptance mirrors the DKG: a missing entry
  is unposted and not recorded (missing at aggregation),
  another author's entry poisons the squatter and the
  envelope is ignored, and a divergent envelope is
  equivocation with the sender poisoned and the board
  payload recorded as first-seen through the unchanged
  record path, so aggregation refuses instead of picking a
  winner. A conflicting pre-post aborts only that broadcast
  (own signature is equivocation evidence, another
  author's is squatting; the rest of the round still goes
  out) with the signing attempt/share or the attestation
  binding staying consumed or burned, as in the DKG
  commitment broadcast, and an identical re-post is
  idempotent, including the attestation re-issue of the
  identical envelope. A factory that raises or returns a
  wrong board is refused before anything is consumed -- no
  attempt number used, no attestation binding recorded, no
  nonce share burned -- and returning None (or the default
  no factory) keeps the addressed-to-all behavior
  byte-for-byte. Restore never asks the factory; the
  attestation board is not persisted, so a restored session
  judges boardless until the caller re-opens the same
  binding, which asks the factory once to reattach a board
  and re-posts the identical reveal before re-issuing. A
  full announcement signing and attestation over shared
  boards sign and aggregate with verification. Honest
  limits: one-process emulation, the caller syncs the
  board before delivery, withholding stays possible as
  absence (missing at aggregation; signing/attestation have
  no phase deadlines here), forking is detectable only by
  comparing snapshots between operators, a squatted signing
  slot kills that attempt (retry under a new attempt) and a
  squatted attestation slot kills that event's reveal for
  the squatted signer, mixed board/boardless operators are
  a liveness failure, and a real replicated board is a
  post-v1.0 deployment limit. Remaining: the
  fee-split/A/range decisions. 7 new signing/attestation
  board tests.
- Phase 2 bulletin board view synchronization by snapshot
  exchange (2026-12-16): every board round above assumed
  the caller keeps each operator's board view in sync
  before delivery, with no safe way to do it;
  `BulletinBoard.sync_from` is that step. The caller hands
  a lagging board a peer snapshot (plain JSON data, as it
  would cross between operators) and every incoming entry
  is re-verified from the pinned roster -- the full
  snapshot-import check: roster/context binding, author
  membership, write-once slot uniqueness, contiguous
  sequence, hash chain and every signature -- before
  anything changes, so a snapshot for the wrong roster or
  context, or with a forged, tampered or dropped entry, is
  refused whole and never partially applied. The board
  then fast-forwards only when its entries are an exact
  prefix of the peer's, appending the verified suffix; an
  identical snapshot is an idempotent no-op
  (`already_current`) and a shorter prefix snapshot is a
  no-op that never rolls the local board back
  (`peer_behind`), with the report naming the status,
  entries added and the resulting head so a caller syncing
  before delivery knows the state it is judging envelopes
  against. A forked snapshot is refused with the local
  board unchanged and signed evidence attached
  (`ForkError`: the divergent sequence and both signed
  entries claiming it after the same predecessor, also
  carried by `check_common_view`), verifiable from the
  pinned roster alone by `verify_fork`; divergent
  histories are never merged and no winner is picked, and
  an honest extension still syncs after a refused fork. A
  suffix slot cannot collide with a local slot -- the peer
  snapshot passed slot uniqueness over its whole history
  and the local entries are an exact prefix of it -- and
  the suffix is still checked before applying, so a
  crafted collision would be refused whole. Honest limits:
  one-process emulation, sync is caller-driven snapshot
  exchange, not replication, consensus or availability --
  a peer can still withhold entries or withhold its fork
  entirely, withholding stays possible as absence, and a
  fork is detectable only when snapshots are actually
  compared (a sync attempt against a forked snapshot
  surfaces it as evidence); a real replicated board is a
  post-v1.0 deployment limit. Remaining: the
  fee-split/A/range decisions. 9 new board sync tests.
- Phase 2 board snapshot fetch over the socket carrier
  (2026-12-16): view synchronization above still left the
  snapshot exchange itself to the caller carrying snapshots
  by hand; `prototype/oracle/board_socket.py` is that fetch
  over real TCP bytes. `BoardSnapshotNode` serves one
  `BulletinBoard` read-only on a loopback port, reusing the
  socket carrier's framing, whole-frame deadlines,
  loopback-only bind and connection cap; the only request
  answered is exactly `{"v": 1, "request":
  "board_snapshot"}` (strict field set), anything else --
  a write-shaped request included -- gets a refusal frame
  and malformed framing closes its connection, so no request
  can post to, alter or roll back the served board. The
  response carries `board.snapshot()` in one capped frame;
  a snapshot that would exceed `MAX_FRAME` is answered
  `snapshot_too_large` naming the entry count and head
  instead of truncating (a partial snapshot would fail
  verification, a served prefix would look like a shorter
  honest view), with chunked/paginated sync the named limit
  that would lift it, not implemented. `fetch_snapshot`
  validates the response strictly (field set, version,
  status) and raises on too-large, refusal, garbage,
  timeout or an unreachable peer; `sync_board_from` is
  fetch plus `sync_from`, so every guarantee above carries
  over unchanged -- wrong roster/context refused whole,
  fast-forward only on an exact prefix, identical and
  peer-behind views no-op without rollback, a forked peer
  raises `ForkError` with verifiable evidence and the local
  board unchanged, and an honest extension still syncs
  after a refused fork. Honest limits: loopback only, no
  TLS (board payloads are public by design, but who fetched
  which board when is visible on the wire), the one-frame
  size cap with no pagination, and a peer can still
  withhold its snapshot (absence keeps its existing
  meaning), serve a stale view or serve a fork -- the fork
  surfaces as evidence on sync, withholding stays absence;
  this is not replication, consensus or availability, and a
  real replicated board is a post-v1.0 deployment limit.
  Remaining: the fee-split/A/range decisions. 11 new board
  socket tests.
- Phase 2 paginated board snapshot fetch (2026-12-16): the
  one-frame cap above meant a board whose snapshot outgrew
  `MAX_FRAME` could not sync over the socket at all, with
  chunked/paginated sync the named limit;
  `board_socket.py` now pages it. The `snapshot_too_large`
  announcement (entry count and head) is the binding: the
  client asks for pages with exactly `{"v": 1, "request":
  "board_snapshot_page", "head": ..., "entries": ...,
  "start": ...}` (strict field set, bool/float refused,
  write-shaped shapes refused as before, so still no
  request can post, alter or roll back the served board),
  and each answer carries as many whole entries as fit one
  frame, packed by their actual serialized sizes and never
  splitting an entry; a single entry that cannot fit one
  frame is refused by name (`entry_too_large`, unreachable
  under the production payload/frame caps) instead of
  truncating or looping. Pages are pinned to the announced
  head and total: the node serves only while the first
  `entries` entries still end at that head and never past
  that prefix, so entries appended honestly mid-fetch do
  not change the result -- the fetch returns the announced
  snapshot and the next fetch sees the newer head -- while
  a head/total naming no prefix of the served board is
  refused `board_changed` and the whole fetch fails for
  the caller to retry, never returning a mix of two
  states. `fetch_snapshot` binds the pages together before
  returning anything: head/total matching the announcement
  on every page, roster/context unchanging, each page
  starting exactly where the previous ended (duplicate,
  overlapping, missing, out-of-range and no-progress pages
  refused), contiguous sequence numbers, each entry
  chaining to its predecessor, and the final entry hashing
  to the announced head; pages mixed from a fork, a
  withheld or refused page, or a peer closing mid-fetch
  fail the whole fetch with the local board unchanged, and
  reassembly is bounded (`MAX_SNAPSHOT_BYTES`, checked
  against the announced total before the first page) under
  the caller's whole-fetch timeout. The reassembled dict
  is exactly what the one-frame path returns, so
  `sync_from` re-verifies it whole before applying
  anything -- no page is ever applied on its own, and
  small boards keep the original one-frame exchange
  byte-for-byte. Honest limits: loopback only, no TLS
  (payloads public by design, fetch metadata and board
  size visible), a peer can still withhold a page (the
  fetch fails whole, absence keeps its meaning), serve a
  stale pinned prefix or a fork (surfacing as evidence on
  sync), and a peer too old to answer page requests still
  cannot sync an oversized snapshot; this is not
  replication, consensus or availability, and a real
  replicated board is a post-v1.0 deployment limit.
  Remaining: the fee-split/A/range decisions. 9 new board
  socket pagination tests.
- Phase 2 decision material for the open pool parameters
  (2026-12-16): the only named remaining Phase 2 items are
  the owner's fee-split/A/range decisions (plus the LP
  share inside the split and swap-pause-in-breaker), and
  this round quantifies them instead of deciding them,
  while WP6 on-chain rolls wait for the 2026-12-22
  maturity. `simulate.py` gains a decision-grid section
  after the AMM shoot-out, every number computed and the
  monotonicity asserted (higher A: lower normal slippage,
  higher toxic extraction, less USD left; wider CL range:
  higher slippage, marginally larger max fill; splits
  conserve 100%). On the same $1M pool at oracle 1.08,
  standalone per design: stableswap A in {25, 50, 100,
  250, 500, 1000} prices EUR 10k/100k/250k slippage and a
  toxic EUR 400,000 sell (A=100 extracts $425,499 of the
  $432,000 oracle value and leaves $74,501; A=1000
  extracts $431,274 and leaves $68,726); CL range in
  {5, 10, 25, 50, 100} bps prices EUR 10k/100k slippage,
  max absorbable one-sided flow (463,079 to 465,272 EUR
  -- capacity barely moves, concentration buys price not
  size) and oracle-error tolerance against the 0.5%
  (50 bp) cross-divergence halt (a range equal to the
  error exhausts at the edge; 25 bp is half the halt
  band, 100 bp lets the halt fire inside the range); and
  fee splits 100/0/0, 70/20/10, 50/30/20, 50/50/0
  (LP/insurance/protocol) at annual swap volume 10x/50x/
  200x the $1M TVL give LP APR and years for the
  swap-fee insurance share alone to reach the
  5%-of-supply target at supply $1M (at 50x, 70/20/10:
  1.75% LP APR, $5,000/yr to insurance, 10.00 years
  isolated; 100/0/0 never), plus the unallocated
  mint/redeem half (5 bp of each mint and each redeem;
  $10,000/yr at $10,000,000 of mints plus $10,000,000 of
  redeems). New `DECISIONS_PENDING.md` +
  `DECISIONS_PENDING.pt-BR.md` present what is already
  decided (hybrid AMM, 5 bp swap fee, 50% of mint/redeem
  fees to insurance, 1 bp roll fee split), the three open
  decisions with tables copied from the grid output, the
  the stableswap design reference points (high A 500-10,000 tight near
  peg with sharp drop-off, low A 10-100 gradual;
  Stableswap-NG admin share hardcoded at 50% of trading
  fees), a labelled recommendation for each (A=100,
  25 bp range, 70/20/10 split, and pause swaps until a
  stress-tier re-centring during a breaker) and what
  happens if none is decided: pool genesis stays
  caller-supplied parameters with no defaults in code,
  nothing blocks until Phase 2 pool launch, WP6
  unaffected. No default was added anywhere and no
  decision was taken. Honest limits: standalone designs,
  not the hybrid reserve split; one oracle rate and one
  toxic-flow shape; volume scenarios, not forecasts; LP
  APR gross of toxic losses and re-centring costs.
  Remaining: the fee-split/A/range decisions, now with
  quantified material in front of the owner.
  `simulate.py` exits 0; amm/bound_amm/composed suites
  pass (18 + 15 + 10 tests).

- Phase 2 LP shares for the hybrid AMM (2026-12-16): the
  named limit "LP shares and deposit/withdraw do not exist
  yet" closes in `prototype/amm.py`, while WP6 on-chain
  rolls wait for the 2026-12-22 maturity and the
  fee-split/A/range decisions stay quantified and undecided
  in `DECISIONS_PENDING.md`. Genesis reserves mint genesis
  shares -- floor(total genesis pool value in quote cents
  at the oracle rate, exact rational) -- to the optional
  `genesis_lp_holder`, or locked/unowned but counted in
  `total_shares` when none is named, so later deposits are
  priced fairly and no one can withdraw them (the bound
  layer names no holder, so a bound pool's genesis shares
  stay locked; deposit/withdraw are not exposed through
  bound/router yet). `deposit(holder, base, quote)`
  allocates each currency between the CL and stableswap
  sub-pools in proportion to each sub-pool's current share
  of total pool value at the oracle rate (CL leg floored,
  rounding dust to stableswap, legs summing to the deposit
  exactly) and mints shares proportional to value added
  over pool value before the deposit, floored; a
  zero-share dust deposit refuses whole, as does any
  deposit whose enlarged CL position would leave its range
  or a stableswap side non-positive, mutating nothing.
  `withdraw(holder, shares)` burns the shares and pays the
  proportional slice of each sub-pool's reserves, floored
  per sub-pool per currency; unknown holder, overdraw and
  dust payouts refuse whole. Deposit/withdraw are
  hash-chained journal entries with exact field sets, the
  genesis entry records `genesis_lp_holder` (null when
  locked) and `genesis_shares`, and `from_dict` replay
  recomputes every allocation, mint and payout, so forged
  amounts fail to load even with hashes recomputed; a
  pre-LP journal without the genesis field no longer loads
  (strict writer shape). Honest limits: one-process
  emulation, no rollup/token/real funds; fee balances stay
  unallocated in the pool and withdraw never pays fees,
  because the fee-recipient split is the owner's open
  decision; no pool closure or last-LP full exit (a
  withdrawal draining a stableswap side or emptying the CL
  pool refuses whole); locked genesis shares when no
  holder is named; the deposit allocation rule is emulation
  policy, not a whitepaper rule. Remaining: the
  fee-split/A/range decisions, and exposing deposit/withdraw
  through the bound/router layers. 19 new LP tests;
  amm/amm_lp/bound_amm/composed/router suites pass
  (18 + 19 + 15 + 10 + 12 + 12 + 14 = 100 tests) and
  `simulate.py` exits 0.
- Phase 2 LP deposit/withdraw through the bound AMM
  (2026-12-16): the named limit "deposit/withdraw not yet
  exposed through bound/router layers" closes in the bound
  layer, while WP6 on-chain rolls wait for the 2026-12-22
  maturity and the fee-split/A/range decisions stay with
  the owner. The bound layer is where LP transitions
  coherently live: it owns the pool and already journals
  every pool transition (genesis, recentre, swap), the same
  place pool opening and re-centring live. `open()` takes
  an optional `genesis_lp_holder` (default none: genesis
  shares stay locked/unowned exactly as before, so existing
  callers -- router, composed -- change nothing; a bad
  holder refuses in the pre-check before booking, so no
  round is burned), the bound genesis entry now records
  the holder (null when locked) and `genesis_shares`, and
  `deposit(holder, base, quote)` / `withdraw(holder,
  shares)` delegate to the pool unchanged, mirror the pool
  entry into the bound journal (the two journals stay 1:1,
  `pool_journal_seq` naming the consumed pool entry) and
  return a result naming that entry; refusals raise
  `BoundAmmError`, mutate nothing and book nothing, because
  no round is presented. Deposit pricing uses the last
  booked centre, the only rate the layer has; withdraw pays
  the proportional reserve slice and never fees, which stay
  unallocated pending the fee-split decision; pool closure
  / last-LP full exit stays undesigned and refuses whole.
  Breaker behaviour is decided explicitly, not silently:
  whether swaps pause during a breaker is still the
  owner's undecided question and swaps continue at the
  last booked centre, so no LP pause is invented either --
  this layer holds no breaker state, refusing withdraw
  would trap LP reserves behind exactly the event that
  makes exit matter, and a deposit only adds reserves
  priced at the same centre swaps trade at; if the owner
  later pauses swaps, whether LP transitions pause with
  them is part of that decision. The router deliberately
  does not expose deposit/withdraw: it routes swaps
  between the pool and the mint/redeem backstop, and an LP
  transition has no route to choose, no vault legs and no
  rounds to book, so a router entry would be a second
  evidence record of the same transition; LP transitions
  on the bound pool between routed swaps are already
  accounted for by the router's journal-prefix replay,
  which rebuilds the pool at each swap's quote time (now
  covered by a test). `from_dict` replay recomputes every
  allocation, mint and payout from the recorded inputs, so
  forged LP amounts, a forged genesis holder/shares or a
  forged `pool_journal_seq` fail to load even with hashes
  recomputed; a bound journal from before this exposure,
  whose genesis entry has no holder/shares fields, no
  longer loads (strict writer shape). Honest limits:
  one-process emulation, no rollup/token/real funds; fees
  unallocated, no pool closure, locked genesis when no
  holder is named; the composed keeper does not expose LP
  transitions yet -- it journals every subsystem transition
  by slice, so a bound deposit/withdraw inside a composed
  system would fail its replay, making composed LP
  exposure its own later slice, not a bypass. Remaining:
  the fee-split/A/range decisions, and composed LP
  exposure. 21 new bound-LP tests; amm/amm_lp/bound_amm/
  bound_amm_lp suites pass (18 + 19 + 15 + 21 = 73 tests),
  router/composed/composed_router/engine suites pass
  (54 tests), and `simulate.py` exits 0.
- Phase 2 pool parameters decided by the council
  (2026-12-16): the owner delegated the fee-split/A/range
  decisions to the council (risk, economics, user cost,
  adversarial) on the DECISIONS_PENDING.md grid, reviewing
  only the result; the record is DECISIONS.md section 7.
  Outcomes: stableswap **A = 50** (grid recommendation
  A = 100 overturned 3-1 -- the fallback leg only trades
  in stressed, unbalanced states, where A = 100 pays a
  toxic EUR 400k seller US$ 5,305 more; user-cost dissent
  recorded), CL range **25 bps** (unanimous; the grid's
  halt-margin justification retired as comparing unlike
  quantities), fee split **70/30/0 LP/insurance/protocol
  until the insurance fund reaches its 5% target or a
  named protocol budget exists** (synthesis of 70/20/10,
  70/30/0 and risk-matched votes; dissents recorded).
  Implemented with the decision: genesis defaults in
  `amm.py` / `bound_amm.py` / `composed.py` (explicit
  terms still override, journals record the values used),
  `fee_split_balances` allocating cumulative swap fees
  exact-sum (recentre dust excluded), and
  `insurance.py` `unallocated_split_sats` allocating the
  unallocated mint/redeem half on the same split via
  `amm.split_fee_amount`, evidence formats unchanged.
  Allocation is accounting claims only: no claim payout
  is designed, withdraw never pays fees, and the pool's
  insurance claim is not routed to the insurance keeper.
  The breaker swap-pause question was not delegated and
  stays open; the sub-pool reserve split stays
  caller-supplied and reopens A/range with composed-path
  evidence. Remaining: composed LP exposure, the breaker
  rule, and the reserve split. 8 new pool-parameter
  tests; amm/amm_lp/bound_amm/bound_amm_lp/router/
  composed/composed_router/insurance/pool_params suites
  pass (134 tests) and `simulate.py` exits 0.
- Phase 2 LP deposit/withdraw through the composed
  keeper (2026-12-16): the named limit "composed LP
  exposure" closes, while WP6 on-chain rolls wait for
  the 2026-12-22 maturity. `open_pool` takes the
  optional `genesis_lp_holder` pass-through (default
  none: genesis shares stay locked/unowned exactly as
  before; a bad holder refuses before booking or
  journaling, so no round is burned) and the composed
  `pool_open` entry now records the holder and
  `genesis_shares`; `deposit_pool(holder, base, quote)`
  / `withdraw_pool(holder, shares)` delegate to the
  bound layer unchanged, return its result, and are
  journaled here by slice (`pool_deposit` /
  `pool_withdraw` entries naming `bound_journal_seq`,
  inputs and headline amounts, every other sub-journal
  slice empty), with LP accessors mirrored
  (`pool_genesis_lp_holder`, `pool_total_shares`,
  `pool_locked_shares`, `pool_lp_holders`,
  `pool_lp_shares`). Refusals -- no pool composed,
  unopened pool, bad holder/amounts, unknown or
  overdrawn holder -- raise `ComposedError` and mutate
  and record nothing. Withdraw pays the proportional
  reserve slice and never fees: the decided 70/30/0
  split allocates fee balances as claims, but no claim
  payout is designed and none is invented here; no LP
  breaker gate is invented either, for the bound
  layer's stated reasons, and the breaker swap-pause
  question stays the owner's, not delegated. The router
  still deliberately does not expose LP transitions (no
  route to choose; a router entry would duplicate the
  evidence record). `from_dict` replay requires the LP
  slices to tile the bound journal exactly and every
  recorded input/amount to recompute from the bound
  slice it claims (whose loader recomputes allocation,
  mint and payout), so forged LP amounts or a forged
  genesis holder/shares fail to load even with hashes
  recomputed, and an LP transition made through a
  retained pool reference, bypassing the composition,
  fails to load; a composed journal from before this
  exposure, whose `pool_open` entry has no
  holder/shares fields, no longer loads (strict writer
  shape). Honest limits: one-process emulation, no
  rollup/token/real funds; fee claims allocated, never
  paid; no pool closure / last-LP full exit; locked
  genesis when no holder is named. Remaining: the
  breaker swap-pause decision (owner, not delegated),
  the sub-pool reserve split, and WP6 on-chain rolls at
  the 2026-12-22 maturity. 9 new composed-LP tests;
  amm/amm_lp/bound_amm/bound_amm_lp/router/composed/
  composed_router/insurance/pool_params/composed_lp
  suites pass (18 + 19 + 15 + 21 + 14 + 10 + 12 + 17 +
  8 + 9 = 143 tests) and `simulate.py` exits 0.

- Phase 2 pool parameters revised (2026-12-16, same day):
  at the owner's order to rethink the council's numbers
  from zero, a second council (risk, LP/insurance
  economics, user cost, adversarial) re-examined them on
  composed-pool evidence with a stale centre
  (`simulate.py` "Pool re-examination"; record DECISIONS.md
  section 8, superseding section 7). The range is the
  adverse-selection dial -- expected toxic profit roughly
  halves per doubling, A barely moves composed flow --
  and 25 bps bled more in the annualised LVR upper bound
  (3.13% of TVL/yr at a 15-minute centre lag, EUR/USD
  vol 8%) than the whole gross fee pool at 50x volume
  (2.50%). Revised major-pair genesis defaults: **A = 25**,
  CL range **50 bps scaled by pair volatility at genesis**
  (clamp(25, 50*(vol/8%)^2, 200) bps, A = 10 above 11%
  vol; `amm.genesis_params_for_volatility`, journaled as
  a genesis term, never migrating in a live pool), fee
  split **80/20/0 LP/insurance/protocol until the fund
  target** (the fund is already financed by decided
  income; 80/20 delays the target ~3.4 months in the base
  scenario and raises LP APR 2.45% -> 2.80%). Dissents
  and the LVR bound's known exaggerations (attacker fees,
  zero spread, free re-centring, unmeasured centre lag)
  are recorded in section 8. Remaining: the breaker
  swap-pause decision (owner, not delegated), the
  sub-pool reserve split, the amm_rate cadence/latency
  specification, claim payout design, and WP6 on-chain
  rolls at the 2026-12-22 maturity.
- Phase 2 auto-roll unwatch (2026-12-16): the named
  honest limit "there is no unwatch" closes, while WP6
  on-chain rolls wait for the 2026-12-22 maturity.
  `AutoRollKeeper.unwatch(vault_id)` removes a currently
  watched lineage and journals the removal hash-chained
  like watch/step (root, generation, the discarded due
  flag as `due_before`, currency/mint/P0/maturity, the
  vault's engine status, and the engine/booking journal
  lengths); unknown, unwatched or non-string vaults
  refuse and journal and mutate nothing. It works
  whether the vault is still open or no longer open
  (redeemed/settled, or rolled by bypassing the keeper),
  so a stranded watch is cleanable; engine vault records
  persist with status and terms, so unwatch requires the
  record to exist and records that status. Unwatching a
  due vault discards the flag -- it will not auto-roll,
  the caller's responsibility, no cadence or policy
  invented -- and after unwatch `step`/`is_due` refuse
  the vault as unwatched while re-watching the same
  still-open vault starts a fresh lineage at generation
  0 with root = vault_id (the successor-collision
  pre-check still refuses a derived successor name a
  previous lineage or a foreign vault already took,
  before booking, round unburned). `from_dict` replay
  recomputes the unwatch entry from the lineage state
  and the engine prefix at its recorded lengths, so
  forged root/generation/due/status/terms fail even with
  hashes recomputed, a stored unwatch of an unwatched
  vault fails, lengths stay monotonic via the existing
  floor checks, and pre-unwatch journals (watch/step
  only) load unchanged. The composed keeper exposes
  `unwatch(vault_id)` delegating to the auto-roll keeper
  and journaling by slice like watch (root, generation,
  `due_before`, `vault_status` recorded and recomputed
  from the auto-roll slice; refusals raise
  `ComposedError` mutating and recording nothing):
  after unwatch a composed manual roll of the vault is
  allowed again, redeem-watched-then-unwatch cleanup
  works, and a forged composed unwatch entry or an
  unwatch made through a retained auto-roll reference
  fails to load. Honest limits: one-process emulation,
  no rollup/token/real funds; bypassing the keeper
  still strands the watch until it is unwatched, and a
  discarded due flag means no auto-roll until re-watch
  plus a fresh check. Remaining: the breaker swap-pause
  decision (owner, not delegated), the sub-pool reserve
  split, and WP6 on-chain rolls at the 2026-12-22
  maturity. 14 new tests (9 autoroll + 5 composed);
  autoroll/composed/composed_router/composed_forwards/
  composed_lp/insurance/engine suites pass (24 + 15 +
  12 + 12 + 9 + 17 + 18 = 107 tests) and `simulate.py`
  exits 0.

- Phase 2 genesis reserve split decided (2026-12-16):
  reopening gate 1 of DECISIONS.md section 8 closes --
  the sub-pool reserve split, until now a caller-supplied
  genesis term with no default, while WP6 on-chain rolls
  wait for the 2026-12-22 maturity. Quantified first
  (`simulate.py` "Reserve-split sweep", criteria fixed
  before the vote: normal user cost vs the 20 bp
  backstop, LP LVR, EUR 400k tail with minting paused,
  CL capacity, simplicity): at the decided terms
  (A = 25, range 50 bp, US$ 1M TVL, oracle 1.08, fee
  5 bp), sweeping CL share 10-80% moves EUR 100k cost
  30.24 -> 11.72 bp, the annualised LVR upper bound
  (vol 8%, 15-minute centre lag) 0.308% -> 2.495% of
  TVL/yr, the legitimate EUR 400k exit 396.5 -> 32.9 bp
  and attacker profit at a 500 bp centre error
  US$ 4,470 -> US$ 20,180, every column monotone. 40%
  is the first swept share beating the backstop at
  EUR 100k (18.42 bp; 30% already loses at 22.89 bp);
  80% breaks LP fee cover in the bound (2.495% against
  the LP's 2.00% fee share at 50x volume). The council
  (risk, LP/insurance economics, user cost, adversarial)
  decided **CL 50% / stableswap 50%** of genesis
  reserves per currency, 2-1-1 (economics and
  adversarial for 50% -- the knee of both curves, EUR
  100k at 15.74 bp and LVR bound 1.561%, and the split
  section 8's evidence was priced at; risk dissenting
  for 40%, user cost for 60%, both recorded with their
  retest conditions in DECISIONS.md section 9).
  Implemented in `amm.py` only:
  `GENESIS_CL_RESERVE_SHARE_PERCENT = 50` and
  `genesis_reserves(total_base, total_quote,
  cl_share_percent=50)` returning the four sub-pool
  amounts (CL leg floored per currency, exact remainder
  to stableswap, sums exact; strict validation --
  positive integer totals, integer share in [1, 99]
  with 0/100 refused because each would zero a
  sub-pool, flooring that zeroes a leg refused whole).
  Constructor, journal format and existing pools are
  untouched, and an explicit caller split still
  overrides and replays as itself (the journal records
  the four amounts, not the share). `bound_amm.py`,
  `composed.py` and `router.py` deliberately not
  touched: bound/composed open already take the four
  amounts as explicit journaled terms, so callers
  compute them with the helper -- a pass-through would
  duplicate it and change the evidence shape for no new
  information; the router has no genesis. The stale
  `amm.py` header line claiming the composed keeper
  does not yet expose LP is corrected in the same
  change. Honest limits: the section 8 model limits
  stand (zero external spread, unlimited attacker
  capital, free re-centring, unmeasured centre lag,
  volume fixed while price worsens); one pool size, one
  rate, one tail shape, drift/deposit/re-centring
  interaction not simulated; a robustness choice at a
  knee, not a measured optimum. Remaining: the breaker
  swap-pause decision (owner, not delegated -- not
  touched here), claim payout design, the amm_rate
  cadence/latency specification, and WP6 on-chain rolls
  at the 2026-12-22 maturity. 9 new pool-parameter
  tests; amm/amm_lp/bound_amm/bound_amm_lp/router/
  composed/composed_router/composed_lp/pool_params/
  insurance suites pass (18 + 19 + 15 + 21 + 14 + 15 +
  12 + 9 + 18 + 17 = 158 tests) and `simulate.py`
  exits 0.


- Phase 2 amm_rate 5-minute TWAP (2026-12-16): the pool
  centre now attests the window whitepaper section 5
  already specified -- "Settlement and roll prices use
  the 1-hour TWAP; the AMM re-centring uses a 5-minute
  TWAP" -- instead of borrowing the settlement window.
  `attestation_v2.py` gains `AMM_RATE_WINDOW_SECONDS =
  300` and the window rule is per purpose: purpose
  `amm_rate` requires exactly 300s, calm or stress-fired
  (a 3600s or 900s amm_rate round refuses with a failure
  naming the 5-minute rule), while settlement /
  roll_check / mint keep the 3600s calm / 900s stress
  rule unchanged; the breaker still requires the stress
  (6-of-7) tier for amm_rate. `build_round_v2` accepts a
  300s selection (price and window still taken together
  from the selection, so no label/price mismatch), and
  `stress_twap.select_amm_rate` produces one from the
  per-minute samples -- latest fully covered 5-minute
  window, every minute present, malformed or gapped
  series refuse instead of shortening. At booking the
  600s freshness bound plus half the window bounds the
  centre midpoint age at 750s. Strict-shape change for
  amm_rate only: a booking journaled under the old
  3600/900 rule would now fail replay re-judging; no
  persisted bound-AMM journal exists in the repo.
  Honest limits: how often recentre is called (cadence)
  and who pays the keeper remain unspecified -- no
  cadence SLA invented -- and the breaker swap-pause
  decision (owner, not delegated) is untouched. 9 new
  tests (4 attestation window, 3 producer, 2 bound-AMM
  booking); suites attestation_v2/booking/stress_twap/
  bound_amm/bound_amm_lp/router/composed/
  composed_router/composed_lp/composed_forwards/engine/
  insurance/autoroll/pool_params pass (23 + 13 + 23 +
  17 + 21 + 14 + 15 + 12 + 9 + 12 + 18 + 17 + 24 + 18
  = 236 tests) and `simulate.py` exits 0.
- Phase 2 LP fee-claim payout at pool level (2026-12-16):
  the named limit "claim payout design" closes for the LP
  slice, while WP6 on-chain rolls wait for the 2026-12-22
  maturity. Accounting mechanism only, no new economics:
  the 80/20/0 split stays DECISIONS.md section 8, and the
  amount accrued per swap is the increment of the
  cumulative LP allocation, so the exact cumulative
  allocation is preserved. In `amm.py` only, the LP slice
  accrues pro-rata to the shares outstanding at each swap
  through a per-currency fee-per-share accumulator
  (10^18 scaled cents per share; denominator
  total_shares, so the locked-genesis portion accrues to
  nobody and stays stranded in the fee balance, mirroring
  the locked shares). Deposit and withdraw first settle
  pending accrual into a per-holder settled balance, then
  adjust the reward debt for the share change (the
  sub-cent remainder carries in the debt), so a late
  depositor earns nothing from past fees and a holder who
  withdraws every share keeps the accrued claim.
  `claim_lp_fees(holder)` pays settled-plus-pending in
  kind per currency, zeroes the claim, drops the fee
  balances by exactly the payout (insurance/protocol
  slices and recentre dust untouched), and journals a
  `claim_lp_fees` entry (holder, payouts, holder/total
  shares, post fee balances); unknown holder or zero
  total claimable refuses whole, mutating and journaling
  nothing, as does a second claim after payout.
  `lp_claimable(holder)` and `fee_claim_balances`
  (lp_paid / lp_outstanding / insurance and protocol
  outstanding) are the read views; `fee_split_balances`
  keeps its cumulative-allocation semantics. Conservation
  per currency at all times: fee balance = unallocated
  dust + insurance + protocol + LP allocation - LP paid.
  `from_dict` replay re-executes each claim and compares
  the recomputed entry exactly, so a forged payout fails
  even with hashes recomputed; journals without claim
  entries load unchanged. Honest limits: pool level only
  -- bound_amm/composed/router exposure is a named later
  slice, so a composed pool's LP fees cannot be claimed
  through the keeper yet; insurance/protocol payout is
  still not designed and those slices stay outstanding;
  the locked portion and accumulator dust stay in LP
  outstanding; one-process emulation, no
  rollup/token/real funds. Remaining: the breaker
  swap-pause decision (owner, not delegated -- not
  touched here), the amm_rate re-centring cadence and
  keeper pay, insurance/protocol payout plus
  bound/composed claim exposure, and WP6 on-chain rolls
  at the 2026-12-22 maturity. 14 new claim tests;
  amm/amm_lp/amm_claims/bound_amm/bound_amm_lp/router/
  composed/composed_lp/composed_router/composed_forwards/
  insurance/pool_params suites pass (18 + 19 + 14 + 17 +
  21 + 14 + 15 + 9 + 12 + 12 + 17 + 18 = 186 tests) and
  `simulate.py` exits 0.
- Phase 2 LP fee-claim exposure through bound/composed
  (2026-12-16): the named next slice closes -- a claim
  inside a bound or composed system is no longer a bypass
  that fails replay. `bound_amm.py` gains
  `claim_lp_fees(holder)`, delegating to the pool
  unchanged exactly as deposit/withdraw do: the pool entry
  mirrors into the bound journal as a `claim_lp_fees`
  entry (pool fields plus `pool_journal_seq`, journals
  stay 1:1), refusals (unknown holder, zero claimable,
  second claim, unopened pool) raise `BoundAmmError`
  mutating and journaling nothing, and `lp_claimable` /
  `fee_claim_balances` are the read views; replay
  re-executes each claim, so a forged payout fails even
  with hashes recomputed. `composed.py` gains
  `claim_pool_lp_fees(holder)` (named with
  deposit_pool/withdraw_pool), journaled by slice as a
  `pool_claim_lp_fees` entry whose holder, payouts and
  share counts must recompute from the bound slice, with
  `pool_lp_claimable` / `pool_fee_claim_balances`
  accessors; a claim made by bypassing the keeper through
  a retained pool reference fails composed load, as
  deposit/withdraw bypasses already did. The router
  deliberately still exposes no LP transition or claim
  (no route to choose, no vault legs, no rounds to book;
  a router entry would duplicate the evidence), and a
  claim on the bound pool between routed swaps is
  accounted for by its journal-prefix replay, now proven
  by test. No breaker gate is invented for the claim,
  for the withdraw reasoning: it only pays fees already
  accrued, so refusing it would trap earned fees; whether
  claims pause with swaps stays part of the owner's
  undecided swap-pause decision. Honest limits:
  insurance/protocol payout is still not designed and
  those slices stay outstanding; the locked-genesis
  portion and accumulator dust stay in LP outstanding;
  one-process emulation, no rollup/token/real funds.
  Remaining: the breaker swap-pause decision (owner, not
  delegated -- not touched here), the amm_rate
  re-centring cadence and keeper pay, insurance/protocol
  payout, and WP6 on-chain rolls at the 2026-12-22
  maturity. 14 new claim tests (8 bound, 6 composed);
  amm/amm_claims/amm_lp/bound_amm/bound_amm_lp/router/
  composed/composed_lp/composed_router/composed_forwards/
  insurance/pool_params suites pass (18 + 14 + 19 + 17 +
  29 + 14 + 15 + 15 + 12 + 12 + 17 + 18 = 200 tests) and
  `simulate.py` exits 0.
- Phase 2 insurance fee-claim payout (2026-12-16): the
  insurance slice of the decided 80/20/0 split
  (DECISIONS.md section 8) now pays out, mirroring the LP
  claim, while WP6 on-chain rolls wait for the 2026-12-22
  maturity. No new economics: `amm.py`
  `claim_insurance_fees()` pays the outstanding insurance
  allocation -- cumulative split insurance minus insurance
  already paid, per currency -- in kind (cents of each
  SAT currency), dropping the fee balances by exactly the
  payout (LP slice, protocol slice and recentre dust
  untouched), journaled as a `claim_insurance_fees` entry
  recording the payouts, the cumulative insurance
  allocation they were computed from and the post fee
  balances, which replay recomputes exactly, so a forged
  payout fails even with hashes recomputed. Zero
  outstanding refuses whole, mutating and journaling
  nothing, as does a second claim until new swap fees
  accrue (split rounding gives insurance the remainder,
  so even a 1-cent cumulative fee yields a positive
  insurance allocation). The caller receives nothing --
  the payout is to the insurance fund, so no caller
  authorization is invented or needed. `fee_claim_balances`
  gains `insurance_paid`, and `insurance_outstanding`
  becomes allocation minus paid (a deliberate shape change;
  the one exact-shape test was updated); conservation per
  currency: fee balance = dust + insurance allocation -
  insurance paid + protocol allocation + LP allocation -
  LP paid. Journals without the entry load unchanged.
  `bound_amm.py` exposes `claim_insurance_fees()`
  delegating unchanged and mirroring the pool entry 1:1
  (`pool_journal_seq`), with `insurance_claimable` as the
  read view; zero/unopened refusals raise `BoundAmmError`
  mutating and journaling nothing. `composed.py` exposes
  `claim_pool_insurance_fees()` journaled by slice as a
  `pool_claim_insurance_fees` entry naming
  `bound_journal_seq`, payouts and allocations recomputed
  from the bound slice, with `pool_insurance_claimable`;
  a bypass claim through a retained pool reference fails
  composed load. The router deliberately does not expose
  it (no route to choose, same reasoning as the LP claim),
  and no breaker gate is invented (refusing would trap
  fund fees; swap-pause stays the owner's undecided
  decision 4). Honest limits: the payout leaves the pool
  in kind to insurance-fund custody -- converting it into
  or crediting the sats-denominated per-currency fund in
  `insurance.py` is not designed (units differ, no price
  invented) and remains a named later slice; the protocol
  slice is 0% decided, so no protocol claim mechanism
  exists (it would always refuse) and a nonzero protocol
  budget's payout is a later slice; who triggers the
  claim in production (keeper cadence and pay) is
  unspecified, like the recentre keeper; one-process
  emulation, no rollup/token/real funds. Remaining: the
  breaker swap-pause decision (owner, not delegated),
  the amm_rate re-centring cadence and keeper pay,
  sats-fund crediting/conversion of the insurance payout,
  protocol payout if a nonzero budget is decided,
  insurance-claim keeper cadence/pay, and WP6 on-chain
  rolls at the 2026-12-22 maturity. 20 new claim tests
  (9 pool, 5 bound, 6 composed); amm/amm_claims/amm_lp/
  bound_amm/bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/pool_params
  suites pass (18 + 23 + 19 + 17 + 34 + 14 + 15 + 21 +
  12 + 12 + 17 + 18 = 220 tests) and `simulate.py`
  exits 0. README checked: it mentions the fee split only
  via the DECISIONS.md row, not stale.

- Phase 2 insurance in-kind crediting (2026-12-16): the
  crediting half of the insurance payout is now designed
  without inventing any price or conversion, while WP6
  on-chain rolls wait for the 2026-12-22 maturity.
  `insurance.py` gains a per-currency in-kind cents ledger
  segregated from the sats fund (`credit_in_kind`,
  `in_kind_cents` / `in_kind_credited_cents`): a credit
  raises balance and cumulative credited by exactly the
  amount, no sats balance moves, and the in-kind balance
  never counts toward `fund_sats`, coverage or the 5%
  target and cannot be drawn (credit-only until a
  conversion/spend policy is decided). Zero, negative,
  malformed (bool included) and unknown-currency credits
  refuse whole, mutating and journaling nothing; credits
  journal as `in_kind_credit` entries replay recomputes,
  so a forged amount/balance fails even with hashes
  recomputed, and journals without the entry load
  unchanged. `composed.py` `claim_pool_insurance_fees()`
  now credits each positive per-currency payout to that
  currency's ledger atomically in the same composed
  journal slice (pool currencies pre-validated against
  the fund so the credit cannot fail after the payout; a
  zero side credits and journals nothing), recording
  `base/quote_in_kind_credited_cents` equal to the
  payouts; replay requires the insurance slice credits
  to equal the payouts per currency in base/quote order,
  so a forged or bypass credit fails composed load even
  with every hash recomputed, while the exact legacy
  pre-crediting entry shape (no credited fields, empty
  insurance slice) still loads unchanged. A standalone
  `credit_in_kind` records the act like `draw()` and
  invents no authorization or source proof; only the
  composed path ties a credit to its pool payout. Honest
  limits: converting in-kind cents into sats, spending
  or drawing against them, and counting them toward
  coverage/target are still not designed (each needs a
  price or a policy nobody has decided); the protocol
  slice stays 0% decided with no claim mechanism; who
  triggers the claim in production (keeper cadence and
  pay) is unspecified; one-process emulation, no
  rollup/token/real funds. Remaining: the breaker
  swap-pause decision (owner, not delegated), the
  amm_rate re-centring cadence and keeper pay, in-kind
  conversion/spend policy, protocol payout if a nonzero
  budget is decided, insurance-claim keeper cadence/pay,
  and WP6 on-chain rolls at the 2026-12-22 maturity.
  8 new tests (5 insurance, 3 composed; 1 existing
  composed claim test updated for the credit slice);
  amm/amm_claims/amm_lp/bound_amm/bound_amm_lp/router/
  composed/composed_lp/composed_router/composed_forwards/
  insurance/pool_params suites pass (18 + 23 + 19 + 17 +
  34 + 14 + 15 + 24 + 12 + 12 + 22 + 18 = 228 tests) and
  `simulate.py` exits 0.

- Phase 2 insurance in-kind drawing (2026-12-16): the
  spending half of the in-kind ledger is now designed
  for the one case that needs no price -- a shortfall
  denominated in the same currency's cents -- while WP6
  on-chain rolls wait for the 2026-12-22 maturity.
  `insurance.py` `draw_in_kind(currency, amount_cents)`
  is `draw()`'s in-kind mirror: it debits exactly the
  amount from that currency's in-kind balance
  (`in_kind_drawn_cents` cumulative drawn; credited ==
  balance + drawn per currency), no sats balance,
  coverage or the 5% target moves, and unlike `draw()`
  it never pays partially -- zero, negative, malformed
  (bool included), unknown-currency and over-balance
  draws refuse whole, mutating and journaling nothing
  (no uncovered/haircut recording in kind is invented).
  Draws journal as `in_kind_draw` entries replay
  recomputes, so a forged amount/balance -- including
  an over-balance draw with consistent balances -- fails
  even with hashes recomputed, and journals without the
  entry load unchanged. `composed.py` exposes
  `draw_in_kind` journaled by slice naming the insurance
  entry, exactly like `draw`; replay requires the slice
  to match, so a bypass draw directly on the insurance
  object fails composed load. Like `draw()`, it records
  the act and invents no authorization or shortfall
  proof. Honest limits: converting in-kind cents into
  sats and counting them toward coverage/target are
  still not designed (each needs a price or a policy
  nobody has decided); the protocol slice stays 0%
  decided with no claim mechanism; who triggers the
  claim in production (keeper cadence and pay) is
  unspecified; one-process emulation, no
  rollup/token/real funds. Remaining: the breaker
  swap-pause decision (owner, not delegated), the
  amm_rate re-centring cadence and keeper pay, in-kind
  conversion/coverage-counting policy, protocol payout
  if a nonzero budget is decided, insurance-claim
  keeper cadence/pay, and WP6 on-chain rolls at the
  2026-12-22 maturity. 7 new tests (4 insurance,
  3 composed); amm/amm_claims/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params suites pass (18 + 23 + 19 + 17 + 34 + 14 +
  15 + 27 + 12 + 12 + 26 + 18 = 235 tests) and
  `simulate.py` exits 0.

- Phase 2 unallocated-insurance claim (2026-12-16): the
  insurance slice of the unallocated half of mint/redeem
  fees -- decided 80/20/0 (DECISIONS.md section 8) but
  until now only accounting -- is now claimable into the
  fund itself, while WP6 on-chain rolls wait for the
  2026-12-22 maturity. Its recipient is the fund and
  sats are the unit on both sides, so no price, policy
  or caller authorization is invented (the caller
  receives nothing, like the pool's
  `claim_insurance_fees`). `insurance.py`
  `claim_unallocated_insurance(currency)` moves exactly
  the outstanding slice: the decided split
  (`amm.split_fee_amount`, 20% plus rounding remainder)
  of the cumulative unallocated half ever credited
  (`unallocated_credited_sats`, derived by replay from
  the mint/redeem routings, so old journals load
  unchanged) minus the cumulative already claimed
  (`unallocated_insurance_claimed_sats`); a claim after
  more fees pays only the increment, unallocated falls
  and the fund rises by the same sats, and
  `unallocated_split_sats` now reports the outstanding
  allocation summing exactly to the unallocated balance
  (identical to before while nothing is claimed).
  Unknown-currency and zero-claimable claims (no fees
  yet, or a second claim with no new fees) refuse
  whole, mutating and journaling nothing. Claims
  journal as `unallocated_insurance_claim` entries
  replay recomputes, so a forged amount/balance -- and
  a stored claim when nothing is claimable -- fails
  even with hashes recomputed. `composed.py` exposes
  `claim_unallocated_insurance` journaled by slice like
  `draw`/`draw_in_kind` (plus the
  `unallocated_insurance_claimable_sats` and
  `keeper_claimable_sats` accessors), so a bypass claim
  directly on the insurance object fails composed load.
  The claim does not gate on the 5% target: it only
  moves a slice already allocated, and reopening the
  split at the target (section 8) is governance.
  Honest limits: the LP slice of the unallocated half
  is still not paid out -- the recipient for flow that
  never used the pool remains the open objection; the
  protocol slice stays 0% decided with no mechanism;
  who triggers the claim in production (keeper cadence
  and pay) is unspecified; one-process emulation, no
  rollup/token/real funds. Remaining: the breaker
  swap-pause decision (owner, not delegated), the
  amm_rate re-centring cadence and keeper pay, the LP
  slice of the unallocated half, in-kind
  conversion/coverage-counting policy, protocol payout
  if a nonzero budget is decided, insurance-claim
  keeper cadence/pay, and WP6 on-chain rolls at the
  2026-12-22 maturity. 11 new tests (7 insurance,
  4 composed); amm/amm_claims/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params suites pass (18 + 23 + 19 + 17 + 34 + 14 +
  19 + 27 + 12 + 12 + 33 + 18 = 246 tests) and
  `simulate.py` exits 0.

- Phase 2 keeper roll-fee claim (2026-12-16): the keeper
  remainder of the decided 1 bp protocol roll fee
  (DECISIONS.md section 5, floor-50% fund / remainder
  executing keeper) -- until now accrual only
  (`keeper_claimable_sats` grew and never moved) -- is
  now claimable out of accrual, while WP6 on-chain rolls
  wait for the 2026-12-22 maturity. No new economics and
  no invented identity, authorization, cadence or pay
  policy: `insurance.py` `claim_keeper_fees(currency)`
  moves exactly the whole accrued remainder for that
  currency into the cumulative `keeper_paid_sats`
  ledger (claimable falls to zero, credited ==
  claimable + paid per currency, exact conservation;
  `keeper_credited_sats` is derived by replay from the
  `roll_carry` routings, so old journals load
  unchanged), the caller receives nothing and no amount
  argument exists, so no partial claim is designed --
  like `claim_unallocated_insurance`, the claim only
  moves sats already allocated by the decided split.
  Unknown-currency and zero-claimable claims (no charged
  roll yet, or a second claim with no new roll fee)
  refuse whole, mutating and journaling nothing; a claim
  after more charged rolls pays only the new increment.
  Claims journal as `keeper_fee_claim` entries replay
  recomputes, so a forged amount/balance -- and a stored
  claim when nothing is claimable -- fails even with
  hashes recomputed. `composed.py` exposes
  `claim_keeper_fees` journaled by slice like `draw`
  (plus the `keeper_paid_sats` accessor), so a bypass
  claim directly on the insurance object fails composed
  load. Honest limits: the accrual is pooled per
  currency and the executing keeper's identity is not
  recorded per roll, so the paid ledger is collective --
  attributing it to individual keepers, who may trigger
  the claim and on what cadence remain unspecified and
  nothing here invents them; the LP slice of the
  unallocated half still has no payout (open objection)
  and the protocol slice stays 0% decided with no
  mechanism; one-process emulation, no rollup/token/
  real funds. Remaining: the breaker swap-pause
  decision (owner, not delegated), the amm_rate
  re-centring cadence and keeper pay, individual-keeper
  attribution/authorization/cadence for this claim, the
  LP slice of the unallocated half, in-kind
  conversion/coverage-counting policy, protocol payout
  if a nonzero budget is decided, insurance-claim
  keeper cadence/pay, and WP6 on-chain rolls at the
  2026-12-22 maturity. 9 new tests (6 insurance,
  3 composed); amm/amm_claims/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params suites pass (18 + 23 + 19 + 17 + 34 + 14 +
  22 + 27 + 12 + 12 + 39 + 18 = 255 tests) and
  `simulate.py` exits 0.

- Phase 2 hedge-provider stability-fee claim
  (2026-12-16): the hedge-provider remainder of the
  paid stability fee (floor 20% to that currency's
  insurance fund / remainder hedge provider) -- until
  now accrual only (`hp_claimable_sats` grew at redeem
  settlement and never moved) -- is now claimable out
  of accrual, while WP6 on-chain rolls wait for the
  2026-12-22 maturity. No new economics and no invented
  identity, authorization, cadence or pay policy:
  `insurance.py` `claim_hp_fees(currency)` moves exactly
  the whole accrued remainder for that currency into
  the cumulative `hp_paid_sats` ledger (claimable falls
  to zero, credited == claimable + paid per currency,
  exact conservation; `hp_credited_sats` is derived by
  replay from the redeem routings, so old journals load
  unchanged), the caller receives nothing and no amount
  argument exists, so no partial claim is designed --
  like `claim_keeper_fees`, the claim only moves sats
  already allocated by the decided split.
  Unknown-currency and zero-claimable claims (no
  stability settlement yet, or a second claim with no
  new settlement) refuse whole, mutating and journaling
  nothing; a claim after more stability settlements
  pays only the new increment. Claims journal as
  `hp_fee_claim` entries replay recomputes, so a forged
  amount/balance -- and a stored claim when nothing is
  claimable -- fails even with hashes recomputed.
  `composed.py` exposes `claim_hp_fees` journaled by
  slice like `draw` (plus the `hp_paid_sats` accessor),
  so a bypass claim directly on the insurance object
  fails composed load. Honest limits: the accrual is
  pooled per currency and no individual hedge-provider
  identity is recorded per vault or redeem, so the paid
  ledger is collective -- attributing it to individual
  hedge providers, who may trigger the claim and on
  what cadence remain unspecified and nothing here
  invents them; the LP slice of the unallocated half
  still has no payout (open objection) and the protocol
  slice stays 0% decided with no mechanism; one-process
  emulation, no rollup/token/real funds. Remaining: the
  breaker swap-pause decision (owner, not delegated),
  the amm_rate re-centring cadence and keeper pay,
  individual-keeper attribution/authorization/cadence
  for the roll-fee claim, individual hedge-provider
  attribution/authorization/cadence for this claim, the
  LP slice of the unallocated half, in-kind
  conversion/coverage-counting policy, protocol payout
  if a nonzero budget is decided, insurance-claim
  keeper cadence/pay, and WP6 on-chain rolls at the
  2026-12-22 maturity. 9 new tests (6 insurance,
  3 composed); amm/amm_claims/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params suites pass (18 + 23 + 19 + 17 + 34 + 14 +
  25 + 27 + 12 + 12 + 45 + 18 = 264 tests) and
  `simulate.py` exits 0.

- Phase 2 LP slice of the unallocated half claim
  (2026-12-16): the LP slice (80%) of the unallocated
  half of mint/redeem fees (DECISIONS.md section 8,
  80/20/0 for both fee stacks) -- until now accounting
  only, while the insurance slice was already claimable
  into the fund -- is now claimable out of accrual into
  a collective paid ledger, while WP6 on-chain rolls
  wait for the 2026-12-22 maturity. No new economics
  and no invented individual attribution, authorization,
  cadence or pay policy, and nothing distributed to
  pool holders: `insurance.py`
  `claim_unallocated_lp(currency)` moves exactly the
  whole outstanding LP slice for that currency (the
  decided split of the cumulative unallocated half ever
  credited minus the cumulative already paid) into the
  cumulative `unallocated_lp_paid_sats` ledger
  (claimable falls to zero, allocation == claimable +
  paid per currency, exact conservation; the paid total
  is derived by replay, so old journals load
  unchanged), the caller receives nothing and no amount
  argument exists, so no partial claim is designed --
  like `claim_keeper_fees` and `claim_hp_fees`, the
  claim only moves sats already allocated by the
  decided split. `unallocated_split_sats` is now the
  outstanding allocation on both slices (lp and
  insurance each still-claimable, protocol 0), summing
  exactly to the unallocated balance whichever claim
  ran first and identical before any claim.
  Unknown-currency and zero-claimable claims (no fees
  yet, or a second claim with no new fees) refuse
  whole, mutating and journaling nothing; a claim after
  more mint/redeem fees pays only the new increment,
  and interleaving with `claim_unallocated_insurance`
  in either order conserves exactly. Claims journal as
  `unallocated_lp_claim` entries replay recomputes, so
  a forged amount/allocation/balance -- and a stored
  claim when nothing is claimable -- fails even with
  hashes recomputed. `composed.py` exposes
  `claim_unallocated_lp` journaled by slice like `draw`
  (plus the `unallocated_lp_claimable_sats` and
  `unallocated_lp_paid_sats` accessors), so a bypass
  claim directly on the insurance object fails composed
  load. Honest limits: the accrual is pooled per
  currency and no individual LP is recorded against
  mint/redeem flow, so the paid ledger is collective --
  attributing it to individual LPs (which LPs, for flow
  that never used the pool, stays the recorded open
  objection), who may trigger the claim and on what
  cadence remain unspecified and nothing here invents
  them; the protocol slice stays 0% decided with no
  mechanism, in-kind conversion/counting stays
  undesigned, decision 4 untouched; one-process
  emulation, no rollup/token/real funds. Remaining: the
  breaker swap-pause decision (owner, not delegated),
  the amm_rate re-centring cadence and keeper pay,
  individual-keeper attribution/authorization/cadence
  for the roll-fee claim, individual hedge-provider
  attribution/authorization/cadence for the stability
  claim, individual-LP attribution/authorization/
  cadence for this claim, in-kind
  conversion/coverage-counting policy, protocol payout
  if a nonzero budget is decided, insurance-claim
  keeper cadence/pay, and WP6 on-chain rolls at the
  2026-12-22 maturity. 10 new tests (7 insurance,
  3 composed); amm/amm_claims/amm_lp/bound_amm/
  bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params suites pass (18 + 23 + 19 + 17 + 34 + 14 +
  28 + 27 + 12 + 12 + 52 + 18 = 274 tests) and
  `simulate.py` exits 0.

- Phase 2 in-kind coverage reporting (2026-12-16): the
  segregated in-kind cents ledger (credited and drawn
  in the same currency only) can now be sized against
  supply, as decision material only, while WP6 on-chain
  rolls wait for the 2026-12-22 maturity.
  `insurance.py` `in_kind_coverage_bps(currency)` is
  floor(in-kind cents x 10000 / that currency's supply
  cents) -- cents against cents of the same currency,
  so no price is needed and none is invented -- and
  `coverage_bps_including_in_kind(currency,
  price_cents)` is the hypothetical sum if in-kind
  counted: floor((fund cents at that price, by
  `coverage_bps`' existing floor conversion, plus
  in-kind cents) x 10000 / supply), the price validated
  exactly as `coverage_bps` (positive integer, bool
  rejected); both report None on zero supply and raise
  on unknown/malformed currency, and `composed.py`
  mirrors both via `_report` (`ComposedError` on bad
  input). Reporting only: neither accessor is used by
  any transition, claim, draw or target gate,
  `coverage_bps` itself is unchanged and still excludes
  in-kind, and reporting mutates and journals nothing.
  Honest limits: converting in-kind cents into sats
  and whether they count toward coverage/target remain
  undecided policy -- this slice decides neither and
  invents no price or conversion; decision 4 untouched;
  one-process emulation, no rollup/token/real funds.
  Remaining: the breaker swap-pause decision (owner,
  not delegated), the amm_rate re-centring cadence and
  keeper pay, individual-keeper
  attribution/authorization/cadence for the roll-fee
  claim, individual hedge-provider
  attribution/authorization/cadence for the stability
  claim, individual-LP attribution/authorization/
  cadence for the unallocated-half LP claim, the
  in-kind conversion/coverage-counting policy itself,
  protocol payout if a nonzero budget is decided,
  insurance-claim keeper cadence/pay, and WP6 on-chain
  rolls at the 2026-12-22 maturity. 7 new tests
  (5 insurance, 2 composed); amm/amm_claims/amm_lp/
  bound_amm/bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params suites pass (18 + 23 + 19 + 17 + 34 + 14 +
  30 + 27 + 12 + 12 + 57 + 18 = 281 tests) and
  `simulate.py` exits 0.

- Phase 2 credited-total reporting (2026-12-16): the
  cumulative credited totals behind the claim mechanisms
  -- derived in replay for conservation, but until now
  readable only through the raw `balances()` dict -- are
  now public reporting-only accessors, while WP6
  on-chain rolls wait for the 2026-12-22 maturity.
  `insurance.py` gains `keeper_credited_sats(currency)`
  and `hp_credited_sats(currency)` (credited ==
  claimable + paid per currency, exact conservation,
  unchanged by a claim), `unallocated_credited_sats
  (currency)` (the cumulative unallocated half ever
  credited; credited == unallocated balance + insurance
  claimed + LP paid) and
  `unallocated_insurance_claimed_sats(currency)` (the
  cumulative insurance slice claimed into the fund;
  cumulative insurance allocation == claimable +
  claimed, mirroring the existing LP paid accessor);
  `composed.py` mirrors all four via `_report`
  (`ComposedError` on bad input), and unknown/malformed
  currency raises exactly as the neighboring accessors.
  Reporting only: no transition, claim, draw or gate
  uses them, reporting mutates and journals nothing,
  and no policy, attribution, cadence or authorization
  is invented or implied. Honest limits unchanged: the
  totals are collective per currency -- individual
  keeper/hedge-provider/LP attribution, authorization
  and cadence for the claims, the in-kind
  conversion/coverage-counting policy and protocol
  payout remain undecided/unspecified; decision 4
  untouched; one-process emulation, no rollup/token/
  real funds. Remaining: the breaker swap-pause
  decision (owner, not delegated), the amm_rate
  re-centring cadence and keeper pay, individual-keeper
  attribution/authorization/cadence for the roll-fee
  claim, individual hedge-provider
  attribution/authorization/cadence for the stability
  claim, individual-LP attribution/authorization/
  cadence for the unallocated-half LP claim, the
  in-kind conversion/coverage-counting policy, protocol
  payout if a nonzero budget is decided,
  insurance-claim keeper cadence/pay, and WP6 on-chain
  rolls at the 2026-12-22 maturity. 7 new tests
  (5 insurance, 2 composed); amm/amm_claims/amm_lp/
  bound_amm/bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params suites pass (18 + 23 + 19 + 17 + 34 + 14 +
  32 + 27 + 12 + 12 + 62 + 18 = 288 tests) and
  `simulate.py` exits 0.

- Phase 2 fund shortfall-history reporting (2026-12-16):
  the cumulative shortfall history behind `draw_count`
  -- tracked per currency, but until now readable only
  through the raw `balances()` dict -- is now public
  reporting-only accessors, while WP6 on-chain rolls
  wait for the 2026-12-22 maturity. `insurance.py`
  gains `drawn_sats(currency)` (the cumulative covered
  part of `draw()` shortfalls), `uncovered_sats
  (currency)` (the cumulative uncovered part, the
  recorded pro-rata haircut amount; drawn + uncovered
  == the sum of all `draw()` shortfalls per currency)
  and `stability_unpaid_sats(currency)` (the cumulative
  payable-minus-paid recorded at redeem settlements --
  a shortfall candidate, never automatically drawn, so
  recording it triggers no draw); `composed.py` mirrors
  all three via `_report` (`ComposedError` on bad
  input), and unknown/malformed currency raises exactly
  as the neighboring accessors. Reporting only: no
  transition, claim, draw or gate uses them, reporting
  mutates and journals nothing, and no authorization,
  haircut distribution, cadence or policy is invented
  or implied. Honest limits unchanged: only the
  uncovered total is recorded -- the per-holder
  pro-rata allocation is not computed -- who authorizes
  a draw and what event proves a shortfall remain open
  governance questions, and an unpaid stability
  shortfall is recorded, not collected from anyone;
  decision 4 untouched; one-process emulation, no
  rollup/token/real funds. Remaining: the breaker
  swap-pause decision (owner, not delegated), the
  amm_rate re-centring cadence and keeper pay,
  individual-keeper attribution/authorization/cadence
  for the roll-fee claim, individual hedge-provider
  attribution/authorization/cadence for the stability
  claim, individual-LP attribution/authorization/
  cadence for the unallocated-half LP claim, the
  in-kind conversion/coverage-counting policy, protocol
  payout if a nonzero budget is decided,
  insurance-claim keeper cadence/pay, and WP6 on-chain
  rolls at the 2026-12-22 maturity. 7 new tests
  (5 insurance, 2 composed); amm/amm_claims/amm_lp/
  bound_amm/bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params suites pass (18 + 23 + 19 + 17 + 34 + 14 +
  34 + 27 + 12 + 12 + 67 + 18 = 295 tests) and
  `simulate.py` exits 0.

- Phase 2 LP outstanding decomposition reporting
  (2026-12-16): `lp_outstanding` mixed what known
  holders can claim with the stranded locked-genesis
  portion and accumulator rounding, and holders who
  fully exited vanish from `lp_holders` while their
  settled claim stays claimable, so the split was not
  externally auditable; it now is, while WP6 on-chain
  rolls wait for the 2026-12-22 maturity. `amm.py`
  gains `lp_claimable_total` (the sum of
  `lp_claimable` over every holder known to the claim
  mechanism, exited holders included) and
  `lp_unattributed` (LP outstanding minus that total:
  the locked-genesis portion plus accumulator rounding
  not yet attributed), so `lp_outstanding ==
  lp_claimable_total + lp_unattributed` holds per
  currency; `bound_amm.py` mirrors both and
  `composed.py` exposes `pool_lp_claimable_total()` /
  `pool_lp_unattributed()`, unopened/no-pool refusing
  like the neighboring accessors. Reporting only: no
  transition, claim or gate uses them, reporting
  mutates and journals nothing, and nothing
  redistributes or sweeps the unattributed remainder.
  Honest limits unchanged: the locked-genesis portion
  stays stranded like the locked shares and no policy
  for it is decided or implied, accumulator rounding
  may still become claimable as more fees accrue, and
  individual attribution/authorization/cadence for the
  other claims, the in-kind conversion/counting policy
  and protocol payout remain undecided/unspecified;
  decision 4 untouched; one-process emulation, no
  rollup/token/real funds. Remaining: the breaker
  swap-pause decision (owner, not delegated), the
  amm_rate re-centring cadence and keeper pay,
  individual-keeper attribution/authorization/cadence
  for the roll-fee claim, individual hedge-provider
  attribution/authorization/cadence for the stability
  claim, individual-LP attribution/authorization/
  cadence for the unallocated-half LP claim, the
  in-kind conversion/coverage-counting policy, protocol
  payout if a nonzero budget is decided,
  insurance-claim keeper cadence/pay, and WP6 on-chain
  rolls at the 2026-12-22 maturity. 6 new tests
  (4 amm_claims, 1 bound_amm_lp, 1 composed_lp);
  amm/amm_claims/amm_lp/bound_amm/bound_amm_lp/router/
  composed/composed_lp/composed_router/
  composed_forwards/insurance/pool_params suites pass
  (18 + 27 + 19 + 17 + 35 + 14 + 34 + 28 + 12 + 12 +
  67 + 18 = 301 tests) and `simulate.py` exits 0.

- Phase 2 breaker swap pause (2026-12-16): decision 4,
  delegated by the owner to the council the same day, is
  decided 3-1 (risk dissenting for the full-hour pause)
  and implemented: while a circuit breaker is active,
  swaps pause until the centre is booked at the stress
  6-of-7 tier during a breaker, resuming for at most the
  breaker's hour from that booking
  (`bound_amm.BREAKER_CENTRE_MAX_AGE_SECONDS = 3600`);
  LP deposits pause under the same gate (shares priced
  at a stale centre are a synthetic swap), withdraw and
  both fee claims never pause (they price nothing).
  Quote/swap/deposit take the `breaker_active`/`now`
  keeper context, journaled on every entry (bound,
  router, composed) and re-judged on replay against the
  centre booking consumed; the router quotes the AMM
  leg under the same context, so a paused pool is the
  recorded AMM refusal and the backstop's mint-pause
  rejection is returned, never a silent fall back to the
  paused pool; pre-decision entries without the context
  load unchanged. Record, votes and reopening gates:
  DECISIONS.md section 10. Honest limits: the context is
  keeper-supplied (a keeper lying about the breaker
  journals a self-consistent lie, the booking ledger's
  known policy-not-L1-lock limit), a stress TWAP in a
  crash can still book a lagging centre, and re-centring
  cadence/keeper pay -- now also carrying swap
  availability during breakers -- remain unspecified.
  Remaining: the amm_rate re-centring cadence and keeper
  pay, individual attribution/authorization/cadence for
  the keeper/hedge-provider/unallocated-LP claims, the
  in-kind conversion/coverage-counting policy, protocol
  payout if a nonzero budget is decided, insurance-claim
  keeper cadence/pay, and WP6 on-chain rolls at the
  2026-12-22 maturity. 7 new tests (5 bound_amm,
  1 router, 1 composed_lp); amm/amm_claims/amm_lp/
  bound_amm/bound_amm_lp/router/composed/composed_lp/
  composed_router/composed_forwards/insurance/
  pool_params suites pass (308 tests) and `simulate.py`
  exits 0.

- Phase 2 individual keeper attribution (2026-12-16):
  the pooled keeper roll-fee accrual is now attributed
  per executing keeper. `insurance.py` roll and
  `composed.py` roll/step take an optional `keeper_id`
  (None unattributed -- every pre-attribution journal
  entry included, loading unchanged -- or a non-empty
  string recorded exactly as given; bool, non-string,
  empty or whitespace-only refuses whole before anything
  accrues, books or journals; on a check step the
  identity is recorded and unused, like the rate), the
  `roll_carry` entry records it with the bucket balance
  after, and replay derives per-(currency, keeper)
  credited/claimable/paid buckets that plus unattributed
  sum exactly to the collective totals.
  `claim_keeper_fees(currency, keeper_id=None)` claims
  one bucket whole into its paid ledger; naming no
  keeper claims only the unattributed bucket -- no
  collective sweep of attributed accrual, so the
  pre-attribution behaviour is preserved exactly where
  it applied and existing tests pass unmodified. The
  caller receives nothing, no amount argument exists,
  and per-keeper accessors (`keeper_*_sats_for`,
  `keeper_ids`) are mirrored by `composed.py` via
  `_report`; the composed roll/step/claim entries record
  the identity and replay cross-checks it against the
  insurance slice in the same shape (legacy only against
  legacy), so a forged identity or amount fails even
  rechained and a bypass claim fails composed load.
  Honest limits: the identity is an unauthenticated
  caller assertion -- who may trigger a keeper's claim,
  what proves the identity, and the claim cadence remain
  unspecified, and rolls recorded without an identity
  stay unattributed. Remaining: the amm_rate
  re-centring cadence and keeper pay, keeper-claim
  authorization/cadence, individual
  attribution/authorization/cadence for the
  hedge-provider/unallocated-LP claims, the in-kind
  conversion/coverage-counting policy, protocol payout
  if a nonzero budget is decided, insurance-claim keeper
  cadence/pay, and WP6 on-chain rolls at the 2026-12-22
  maturity. 10 new tests (keeper_attribution);
  insurance/composed/composed_lp/composed_router/
  composed_forwards/autoroll/keeper_attribution suites
  pass (188 tests) and `simulate.py` exits 0.

- Phase 2 individual hedge-provider attribution
  (2026-12-16): the pooled hedge-provider stability-fee
  accrual is now attributed per hedge provider.
  `insurance.py` redeem and `composed.py` redeem/swap
  take an optional `hp_id` (None unattributed -- every
  pre-attribution journal entry included, loading
  unchanged -- or a non-empty string recorded exactly as
  given; bool, non-string, empty or whitespace-only
  refuses whole before anything accrues, books or
  journals; on a swap the identity is recorded and
  unused when no backstop settlement applies, like the
  rate, and a quote takes none because it settles
  nothing), the insurance `redeem` entry records it with
  the bucket balance after, and replay derives
  per-(currency, hedge provider)
  credited/claimable/paid buckets that plus unattributed
  sum exactly to the collective totals.
  `claim_hp_fees(currency, hp_id=None)` claims one
  bucket whole into its paid ledger; naming no hedge
  provider claims only the unattributed bucket -- no
  collective sweep of attributed accrual, so the
  pre-attribution behaviour is preserved exactly where
  it applied and existing tests pass unmodified. The
  caller receives nothing, no amount argument exists,
  and per-hedge-provider accessors (`hp_*_sats_for`,
  `hp_ids`) are mirrored by `composed.py` via `_report`;
  the composed redeem/swap/claim entries record the
  identity and replay cross-checks it against the
  insurance slice in the same shape (legacy only against
  legacy), so a forged identity or amount fails even
  rechained and a bypass claim fails composed load.
  Honest limits: the identity is an unauthenticated
  caller assertion -- who may trigger a hedge
  provider's claim, what proves the identity, and the
  claim cadence remain unspecified, and settlements
  recorded without an identity stay unattributed.
  Remaining: the amm_rate re-centring cadence and keeper
  pay, keeper/hedge-provider claim
  authorization/cadence, individual
  attribution/authorization/cadence for the
  unallocated-LP claim, the in-kind
  conversion/coverage-counting policy, protocol payout
  if a nonzero budget is decided, insurance-claim keeper
  cadence/pay, and WP6 on-chain rolls at the 2026-12-22
  maturity. 10 new tests (hp_attribution);
  insurance/composed/composed_router/composed_lp/
  composed_forwards/keeper_attribution/hp_attribution
  suites pass (174 tests) and `simulate.py` exits 0.

- Phase 4 per-currency supply-cap ladder, advanced ahead
  of phase (2026-12-16, while WP6 on-chain rolls wait for
  the 2026-12-22 maturity): the ROADMAP Phase 3-4 ladder
  (US$ 100,000 equivalent per currency, 6 clean months --
  no insurance-fund draw, no depeg >1% for >1 hour -- to
  US$ 1,000,000, another 6 to US$ 10,000,000, any draw
  pausing scaling until a public post-mortem) had no code;
  `prototype/cap_ladder.py` is that evidence engine as a
  standalone, journaled, replay-verified local module in
  the forwards.py shape (hash-chained journal opening with
  a genesis entry, exact entry shapes, replay recomputing
  every tier/clock/pause/cap so forged entries fail even
  rechained). Currencies validate against
  `lifecycle.CURRENCIES`; a disqualifying depeg (>100 bps
  and >3600 s -- exactly 100 bps or exactly 3600 s stays
  clean, journaled as observed-but-clean evidence) resets
  the clean clock; a draw pauses and resets it, only a
  post-mortem clears the pause; advance promotes one tier
  per call and refuses whole, journaling nothing, when its
  conditions are unmet; event times are monotonic per
  currency and malformed input (bool is not an int)
  refuses whole; `check_mint` is a pure cap check on
  caller-supplied USD-equivalent cents. Labelled design
  choices where the roadmap is silent: "6 months"
  operationalised as half a 365-day year (15,768,000 s),
  clean clock restarting at the post-mortem, one tier per
  promotion even after two periods, failed advances not
  journaled, and no demotion (none specified, none
  invented -- the cap never decreases here). Honest
  limits: standalone, NOT wired into the mint path
  (engine/insurance/composed do not consult it; wiring is
  a later slice), timestamps/draw/depeg facts are caller
  assertions with no oracle authentication, post-mortem
  existence/quality is not verified, and USD-equivalent
  conversion is the caller's problem. 24 new tests
  (cap_ladder, hand-computed expected values) pass and
  `simulate.py` exits 0.

- Phase 3 supply-cap ladder wired into the composed mint
  path, opt-in (2026-12-16, while WP6 on-chain rolls wait
  for the 2026-12-22 maturity): `ComposedKeeper` takes an
  optional clean-start `cap_ladder` (genesis entry only,
  like a mid-life pool/forwards book refused); with one
  composed, `mint()`, `swap()` and `quote_swap()` require
  caller-supplied USD-equivalent figures
  (`current_supply_usd_cents`, `mint_usd_cents` -- for a
  swap, the potential backstop output mint), validated
  as strict ints (bool is not an int) before anything
  accrues, books or journals, and a mint over the vault
  currency's current tier cap refuses whole, journaling
  nothing anywhere; no price/FX conversion is invented.
  The swap cap check runs before route choice, so an
  over-cap backstop mint refuses the whole swap even if
  the AMM leg could fill (conservative), the cap facts
  journal on the swap entry either route, and
  `_backstop_leg` re-checks the pending facts on the
  mint leg itself; a roll/step successor is a supply
  continuation, not a new mint, and is not cap-checked.
  Ladder evidence is recorded through the composed
  keeper (`record_cap_draw`/`record_cap_depeg`/
  `record_cap_post_mortem`/`advance_cap_tier`), journaled
  by slice, so replay tiles the ladder journal and
  re-judges every mint/swap entry's recorded currency,
  tier, cap and figures against the tier at that point
  -- forged tier/cap/currency, or figures forged over
  the cap, fail load even rechained. Without a ladder,
  operations, journal entries and the serialized shape
  are byte-identical to before (legacy journals load
  unchanged; supplying cap figures with no ladder
  refuses rather than silently ignoring them). Honest
  limits: the USD-equivalent figures and the ladder
  evidence facts are unauthenticated caller assertions
  (a figure forged downward within the cap is
  undetectable), the wiring is opt-in prototype code,
  not Phase 3's immutable mainnet cap, and Phase 3
  audits/mainnet remain future and owner-gated.
  Remaining: WP6 on-chain rolls at the 2026-12-22
  maturity and the Phase 3 audit/mainnet gates. 15 new
  tests (composed_cap_ladder, hand-computed expected
  values); composed/composed_router/composed_forwards/
  composed_lp/composed_cap_ladder/insurance/cap_ladder/
  router/forwards suites pass (223 tests) and
  `simulate.py` exits 0.

- Phase 2 AMM re-centring cadence decided and judged in
  code (2026-12-16, while WP6 on-chain rolls wait for the
  2026-12-22 maturity): the internal council decided the
  cadence `bound_amm.py` left unspecified (DECISIONS.md
  section 11 -- soft trigger clamp(50% of the CL
  half-width, 15, 50) bps, 25 bps at genesis; 24 h
  maximum centre age as a hard deadline; 30 min minimum
  interval; fees-vs-cost guard deferring the soft trigger
  only; hard override at min(50, 75% of half-width) bps
  ignoring guard and interval; during breakers no routine
  re-centring, only stress-tier booking -- immediate if
  the centre was not booked during the breaker, refresh
  at 1 h age or soft-trigger drift, reconciling with
  section 10). `prototype/recentre_policy.py` is that
  policy as a pure judge: exact Fraction deviation and
  thresholds, strict input refusal (bool is not an int,
  the fees guard figures come as a pair or not at all),
  no journal. The seeded GBM measurement behind the
  decision (5-minute steps, 30 days, vol 5/8/15%, no
  jumps -- labelled) is reproduced in `simulate.py`
  against the 15 bp/4 h and 50 bp/4 h alternatives.
  Honest limits: at that point not yet wired into
  `bound_amm.py` (the wiring is the next bullet), every
  input is an unauthenticated caller assertion, and who
  pays the keeper remains open -- no funding source
  invented, the 80/20/0 fee split unchanged. Remaining:
  WP6 on-chain rolls at the 2026-12-22 maturity and the
  keeper-pay specification. 33 new tests
  (recentre_policy, hand-computed expected values) pass
  and `simulate.py` exits 0.
- Phase 2 re-centring cadence judge wired into the
  keeper path (2026-12-16, while WP6 on-chain rolls wait
  for the 2026-12-22 maturity): the named next slice
  closes -- `BoundAmm.recentre_due()` derives the centre
  rate, CL half-width, centre age (`now` minus the centre
  booking's `booked_at`) and booked-during-breaker flag
  from the pool itself and asks `recentre_policy.judge`,
  so a keeper can ask the pool whether a re-centring is
  due without re-asserting facts the pool records; the
  caller supplies only the current oracle rate, `now`
  (required always, because the age needs it), the
  breaker flag and the optional fees/cost pair.
  `ComposedKeeper.pool_recentre_due()` mirrors it
  following the `pool_*` accessor pattern. Honest
  limits: advisory only -- it journals nothing, mutates
  nothing and does not gate `recentre()`, because cadence
  enforcement (refusing an early re-centring) was not
  decided, so no pool re-centres because of the judge;
  the oracle rate, `now`, breaker flag and fees/cost
  figures remain unauthenticated caller assertions, and
  who pays the keeper remains open. Malformed caller
  input (bool `now`, `now` before the centre booking --
  a negative age refused, not clamped -- half a fees
  pair, non-positive oracle rate, non-bool breaker)
  refuses whole as `BoundAmmError`/`ComposedError`,
  journaling nothing. Remaining: WP6 on-chain rolls at
  the 2026-12-22 maturity, cadence enforcement and the
  keeper-pay specification. 17 new tests
  (bound_amm_recentre_due, hand-computed expected
  values) pass, the full prototype suite passes (603
  tests), and `simulate.py` exits 0.
- Phase 2 in-kind conversion/counting decided
  (2026-12-16, while WP6 on-chain rolls wait for the
  2026-12-22 maturity): the council decided
  (DECISIONS.md section 12) that the segregated in-kind
  cents count ZERO toward coverage and the 500 bps
  target and are never converted into sats -- they are
  the insured currency's own token (wrong-way risk:
  measured at supply EUR 10M, sats fund 300 bps,
  in-kind face 200 bps, face counting declares 500 bps
  while true coverage under a 25/50/90% depeg of the
  same currency is 450/400/320 bps, and counting face
  could stop sats accumulation 4-40 years early), and
  every conversion path credits sats nobody paid in,
  extracts vault collateral at a caller/oracle price
  during a depeg (excess 20/50/100 bps of supply at a
  10/25/50% depeg), or burns supply no vault owns.
  Spent only in kind in the same currency
  (`draw_in_kind`, already implemented). Implemented
  as the official `decided_coverage_bps` /
  `coverage_target_met` / `coverage_shortfall_bps` /
  `in_kind_counted_cents` (always 0) accessors in
  `insurance.py`, mirrored by `composed.py` via
  `_report`; the hypothetical face accessors remain
  reporting only and gate nothing, no conversion API
  exists, and the measurement is reproduced in
  `simulate.py` with literal asserts. Honest limits:
  in-kind may sit idle or evaporate in a depeg
  (accepted, never counted); who authorizes a
  `draw_in_kind` and what same-currency obligation it
  pays remain open, like `draw`; reopening needs sats
  actually received or a proved pro-rata vault-debt
  extinction on burn. Remaining: WP6 on-chain rolls at
  the 2026-12-22 maturity, cadence enforcement and the
  keeper-pay specification. 6 new tests (4 insurance,
  2 composed, hand-computed literals: 55 fund sats =
  4 bps, 500 in-kind cents = 504 bps hypothetical
  face sum, target still not met) pass, the full
  prototype suite passes (609 tests), and
  `simulate.py` exits 0.
- Phase 2 unallocated-half LP attribution decided and
  implemented (2026-12-16, while WP6 on-chain rolls
  wait for the 2026-12-22 maturity): the council
  decided (DECISIONS.md section 13, 3-0) that the LP
  slice of the unallocated mint/redeem half (80% of
  5 bp = 4 bp of notional; US$ 8,000/yr = 0.80% APR of
  2.80% total in the section 8 scenario) is attributed
  by a fee-per-share accumulator in sats at the
  mint/redeem event, rejecting snapshot-at-claim (a 9x
  flash deposit captures 90% of the accumulated slice,
  an exited LP gets 0) and collective-until-rollup
  (realized APR 2.00%, just-in-time premium growing);
  wash mint/redeem pays 20 bp to recapture at most
  8 bp. Implemented as derived state in `composed.py`
  only (`insurance.py` learns no shares, `amm.py`
  learns no sats): per-currency sats-per-share index
  at scale 10^18, reward debt/settled/paid per known
  holder (genesis plus depositors, surviving full
  exit), increments credited on direct mint/redeem and
  backstop legs over total shares with locked genesis
  stranded, pre-pool/out-of-pair increments to an
  exact unattributed bucket never retro-attributed,
  deposit/withdraw settling before debt adjustment so
  a late depositor earns zero of the past.
  `claim_unallocated_lp_for(holder, currency)` claims
  the holder's whole claimable through `insurance.py`'s
  internal partial claim (0 < amount <= claimable,
  unchanged journal shape; legacy full amount valid),
  journaled by slice under a new kind; the caller
  receives no sats -- claimable moves to the holder's
  paid ledger, identity is a caller assertion, real
  transfer awaits authenticated identity/rollup. The
  collective `claim_unallocated_lp(currency)` sweeps
  only the exact bucket, never holder claimable and
  never the locked-genesis/index-dust residual (dust
  can still attribute on later flow; sweeping it would
  double-pay), and is unchanged where no pool ever
  opened. Conservation per currency: allocation ==
  holder paid + holder claimable + unattributed +
  collective paid. No existing journal entry changes
  shape and attribution is never serialized: replay
  recomputes it in journal order, forged claim amounts
  fail rechained, legacy no-pool journals replay
  identical, and a legacy pool-era collective sweep of
  holder-attributed accrual no longer loads composed
  rather than double-paying. Honest limits: identity
  unauthenticated, authorization/cadence unspecified,
  residual stranded, flow that never used the pool
  still paid to pool holders under section 8 as
  decided. Remaining: WP6 on-chain rolls at the
  2026-12-22 maturity, cadence enforcement and the
  keeper-pay specification. 17 new tests
  (unallocated_lp_attribution, hand-computed literals:
  two equal holders split 44 sats 21/21 with 2 dust,
  late depositor 0 of the past, exit keeps 21, locked
  genesis strands 23, pre-pool bucket 44) pass, the
  full prototype suite passes (626 tests), and
  `simulate.py` exits 0.
- Phase 2 re-centring keeper pay decided and
  implemented (2026-12-16): the council decided
  (DECISIONS.md section 14, unanimous) that the LP
  pays the re-centring keeper, because the LP is the
  beneficiary (stale centre leaks LVR against LP
  margin; insurance covers the holder peg, not LP
  loss; protocol slice stays 0 under the section 8
  gate), through a pre-funded bucket carved from the
  LP slice of swap fees at accrual -- genesis terms
  journaled at pool open, default carve 5% of the LP
  slice (= 4% of swap fees) and bounty cap 200 quote
  cents; legacy genesis means carve 0 forever, legacy
  re-centring entries load with keeper None, payout 0.
  Base scenario, corrected 2026-12-17 (B9 validation;
  DECISIONS.md section 14 amendment -- the old US$ 35k
  was both fee stacks and 949/yr mixed two cadence
  runs): US$ 1M TVL, US$ 25k gross swap fees/yr, bucket
  US$ 1,000/yr, about US$ 1.13 per re-centring at
  888/yr, swap LP APR 2.00% -> 1.90% (2.80% -> 2.70%
  with the unallocated slice), insurance timeline
  unchanged at 2.17y; keeper cost US$ 0.10/1 per
  re-centring is covered (US$ 1 by US$ 112), US$ 5
  (US$ 4,440/yr, 17.8% of swap fees) is not and no
  slice pays it; at 15% vol (2,847/yr, fees held fixed)
  the bucket is about US$ 0.35 per re-centring. The 5%
  carve was kept, not raised to restore the mistaken
  dollar figure. The bounty is min(bucket value at
  the newly booked centre rate, cap), pro-rata across
  bucket currencies, floor cents, excess staying as
  breaker reserve (swap fees are zero during a
  breaker, so pay-as-you-go would fail exactly when
  the stress re-centring that reopens the pool needs
  paying); credited to the recorded keeper's claimable
  bucket in kind and claimed whole via
  `claim_recentre_keeper_fees`, never breaker-gated,
  conservation exact per currency. Payout only on a
  due re-centring judged in `bound_amm` from journaled
  inputs (old centre, booked rate, centre age, breaker
  flags, swap fees since booking derived from the
  journal, fees guard against the cap) under section
  11 judge semantics; a non-due re-centring still
  applies, pays 0 and preserves the bucket -- cadence
  enforcement itself remains undecided. Exposed
  through bound and composed by mirror/slice (bypass
  fails composed replay, forged reason/input/payout
  fails rechained); the router deliberately does not
  expose it. Rejected: insurance slice (wrong-way,
  18-89% of it), protocol reopen (section 8 gate not
  met), unpaid/roll-keeper cross-subsidy, fixed bounty
  with payable debt and 3x multiplier, vol-scaled
  carve (deferred), 10x-cap reserve floor (reopening
  candidate). Honest limits: keeper identity is a
  caller assertion awaiting rollup authentication,
  launch/near-zero-fee bucket is empty so payout is 0
  and LP self-service is the fallback, who triggers
  the insurance claim in production remains open, and
  keeper-claim authorization/cadence is unspecified.
  Remaining: WP6 on-chain rolls at the 2026-12-22
  maturity, cadence enforcement, insurance-claim
  trigger and identity authentication. 32 new tests
  (recentre_keeper, hand-computed literals: carve
  39/40 cents, cap-binding pro-rata 25/24 and 16/16,
  cumulative rounding 0/0/1/1/1/2, every due reason
  paying and every not-due reason paying 0) pass, the
  full prototype suite passes (658 tests), and
  `simulate.py` exits 0.
- Phase 2 re-centring cadence enforcement decided and
  implemented (2026-12-16, while WP6 on-chain rolls
  wait for the 2026-12-22 maturity): the council
  decided (DECISIONS.md section 15, option B partial
  anti-abuse 3-0 over full enforcement and none, scope
  2-1 with the risk seat dissenting) that
  `BoundAmm.recentre()` refuses whole pre-booking --
  `BoundAmmError`, round unburned, nothing journaled
  -- iff a breaker is claimed and the judge reason is
  `breaker_hold` (centre already booked during this
  breaker, under 1 hour old, below the soft trigger:
  a refresh would only extend the section 10 unpause
  window), or no breaker is claimed, the centre age
  is inside the 30-minute minimum interval and the
  deviation is below the hard threshold min(50 bps,
  75% of half-width), 37.5 bps at genesis. Everything
  else books as before: due reasons pay per section
  14, hard deviation inside the interval and
  `breaker_stress` apply, `not_due` / `deferred_fees`
  at or past 1,800s apply paying 0, preserving LP
  self-service (full enforcement would block it where
  section 14 names it the fallback: US$ 10k TVL, fees
  about US$ 350/yr, bucket about US$ 14/yr, the US$ 2
  guard about 2.1 days of fees against the 24 h
  maximum centre age and a 1.56% of TVL/yr LVR bound;
  no enforcement lets unpaid churn reset the
  centre-age/fees-snapshot clocks, burn single-use
  rounds, take centre-timing optionality and extend
  the breaker unpause window in sub-hour steps).
  Implemented in `bound_amm.py` only (unbound
  `amm.HybridAmm.recentre` and the router untouched,
  genesis `open()` untouched): `_judge_recentre`
  judges from (rate, breaker_active, now) so the live
  pre-judge, apply-judge and replay re-judge share one
  path, the pre-judge running only on a readable rate
  with strict-int `now` / strict-bool `breaker_active`
  so malformed-input error precedence is preserved,
  replay re-judging both conditions for current-shape
  entries (forged/rechained non-compliant entries fail
  load, legacy entries exempt, no new journal fields).
  Honest limits: refused attempts leave no audit
  evidence, a forged-rate round can raise the cadence
  error before its booking rejection is recorded,
  `now` fuzz from TWAP freshness (about 600s) makes
  the interval boundary fuzzy, lying about
  `breaker_active` bypasses the hold refusal and can
  manufacture a `breaker_stress` bounty (pre-existing
  section 14 hole), a 25-37.5 bp deviation can wait up
  to 30 minutes, and about-31-minute griefing remains
  self-funded; reopening at the section 8 gate-2
  review (US$ 250k TVL / six months) with measured
  keeper cost, LVR, centre error and churn evidence.
  Remaining: WP6 on-chain rolls at the 2026-12-22
  maturity, keeper identity authentication and
  keeper-claim cadence authorization (the
  insurance-claim trigger is decided in the next
  entry). 5 new tests and 4 rewritten
  (recentre_keeper, hand-computed boundary literals:
  refusal at 1,799s with the same round booking and
  paying the 200 cap at 1,800s, `not_due` refused at
  60s and applying paying 0 at 1,800s, `deferred_fees`
  applying paying 0 at 1,800s, `breaker_hold` refused
  with drift-to-trigger `breaker_stress` paying and a
  flat refresh at exactly 3,600s applying, forged
  inside-interval/`breaker_hold` entries failing load,
  legacy inside-interval journal loading, composed
  refusal journaling nothing) pass, the full prototype
  suite passes (663 tests), and `simulate.py` exits 0.
- Phase 2 insurance-claim trigger decided and
  implemented (2026-12-16, while WP6 on-chain rolls
  wait for the 2026-12-22 maturity): the council
  decided (DECISIONS.md section 16, 3-0 on
  who/pay/cadence, 2-1 against an enforcement gate
  with the risk seat dissenting) that anyone triggers
  the pool insurance claim, permissionlessly and
  unpaid -- no bounty, no carve from any slice, the
  caller still receives nothing -- with the production
  duty piggybacking on the re-centring keeper process
  (checked when it evaluates a re-centring and at
  least daily), due at 10,000 quote cents of claimable
  value at the booked centre rate or a 30-day-old
  unclaimed accrual, whichever first. Base scenario
  (US$ 1M TVL, US$ 25k swap fees/yr as corrected): the
  insurance slice is US$ 5,000/yr, about US$ 13.70/day,
  so the threshold binds every 7.3 days for about 50
  claims/yr costing US$ 5-50/yr at US$ 0.10-1.00 a
  claim (0.10-1.00% of the slice, 0.50-5.00% of the
  section 14 keeper bucket); at US$ 250k TVL the
  threshold binds every 29.2 days, barely before the
  age rule, at US$ 10k the slice is about US$ 50/yr and
  the 30-day age sweep binds moving about US$ 4.11 a
  month. Delay costs no
  coverage -- in-kind counts zero and is never
  converted (section 12), the outstanding amount is
  disclosed by `insurance_claimable`, and whoever
  executes a `draw_in_kind` claims first if needed --
  so pay would buy speed nobody needs, from the
  fund's own wrong-way slice or the LP's re-centring
  bucket. Implemented as the pure advisory judge
  `prototype/insurance_claim_policy.py` (exact
  Fraction value at the centre rate, boundary
  inclusive, age a caller assertion since the journals
  record no claim timestamps), wired as
  `BoundAmm.insurance_claim_due()` and mirrored as
  `ComposedKeeper.pool_insurance_claim_due()`, gating
  nothing: a below-threshold claim at any age, during
  a breaker included, still applies exactly as
  before, journal shapes and replay unchanged, legacy
  journals loading as before; the claim is not made
  atomic inside `recentre()` or a roll (coupling
  bound booking to composed in-kind crediting, with
  the common zero-outstanding refusal inside, to save
  one call). Spam is self-funded: zero claims refuse
  journaling nothing, each cent after the first needs
  about 5 cents of swap fees (about US$ 100 notional
  at 5 bp), and the honest cadence journals at most
  250 entries/yr at base. Honest limits: the unpaid
  duty is production policy, not a code guarantee --
  if no keeper runs the slice waits, disclosed and
  claimable by anyone; at small TVL and high
  transaction cost the age sweep stretches or the LP
  self-serves; who authorizes `draw_in_kind` remains
  open, and the unallocated-half claims' trigger and
  every attributed claim's authorization/cadence are
  decided in the next entry (section 17); reopening at
  the section 8 gate-2 review (US$ 250k TVL / six
  months) on measured transaction cost, claim latency,
  draw usage and journal growth. Remaining: WP6
  on-chain rolls at the 2026-12-22 maturity (keeper
  identity authentication and keeper-claim cadence
  authorization are decided in the next entry). 8 new
  tests (insurance_claim_policy boundary literals at
  rates
  3/2 and 1/3, age boundary 2,591,999/2,592,000
  seconds, malformed refusals; bound and composed
  wiring judged not due, due by age, judging
  journaling nothing, below-threshold claim still
  applying and crediting in kind, zero never due)
  pass, the full prototype suite passes (671 tests),
  and `simulate.py` exits 0.
- Phase 2 attributed-claim authorization/cadence/pay
  decided and implemented (2026-12-16, while WP6
  on-chain rolls wait for the 2026-12-22 maturity): the
  council decided (DECISIONS.md section 17, 3-0) that
  the five whole-bucket claims whose caller receives
  nothing -- executing-keeper roll remainder,
  hedge-provider stability remainder, unallocated-LP
  per holder, re-centring keeper bounty, unallocated
  insurance into the fund -- are triggered
  permissionlessly and unpaid (no bounty: a skim/tax on
  the beneficiary and a farming surface; the beneficiary
  normally self-triggers and bears the transaction
  cost; the unallocated-insurance claim piggybacks
  unpaid on the re-centring keeper process like section
  16, except its sats count toward coverage once
  claimed), with authentication binding identity to
  payout destination on the rollup rather than the
  per-claim trigger (destination/pubkey bound at or
  before first credit; registration/change by
  domain-separated signature plus proof of control of
  the new destination under a timelock/two-step change
  with cancellation, claims during the window to the
  old destination; an unbound production claim refuses
  and stays claimable, never to the paid ledger or the
  triggerer; unattributed buckets have no payee and
  stay until bound/governance, legacy string buckets
  paid-ledger-only until bound via an earning
  credential), at an advisory cadence gating nothing:
  due at 100,000 sats claimable (0.001 BTC, US$
  47.50-90 across the paper/design BTC levels, around
  the economics seat's US$ 50 where a US$ 0.10-1.00
  claim cost is 0.2-2%) or 5,000 quote cents of value
  at the booked centre for the re-centring keeper, or
  at a 30-day-old unclaimed accrual -- a 365-day
  reminder for the unallocated-LP holder, because a
  0.1% holder accrues US$ 8/yr at base and a US$ 1
  claim is 12.5% of that. Base scenario (US$ 1M TVL):
  roll keeper US$ 2,600/yr (0.5 bp x 52 weekly rolls,
  US$ 50 in 7.02 days), hedge provider US$ 24,000/yr
  total lumpy at redeem (10% share US$ 2,400, 7.60
  days), re-centring bucket US$ 1,000/yr (18.25 days,
  US$ 83.33/month), unallocated LP US$ 8,000/yr total
  (10% holder US$ 800, 22.81 days; 1% US$ 80, 228.13
  days), unallocated insurance US$ 2,000/yr (US$ 50 in
  9.13 days, 40 claims/yr, 30-day accrual US$ 164.38,
  piggyback US$ 4-40/yr); monthly professional amounts
  US$ 216.67 / US$ 200 / US$ 83.33, a US$ 1 monthly
  claim at 0.46/0.50/1.20% of those years. Rejected: signed self-claim only
  (hot key, liveness/key-loss stranding, replay/
  phishing surface, authenticates the string-binder
  not the earner) and an enforcement minimum (strands
  exit/wind-down dust, no journaled age, legacy-shape
  forgery bypass); a recipient-set minimum/opt-out is
  an allowed production preference, not a protocol
  gate. Implemented as the pure advisory judge
  `prototype/attributed_claim_policy.py` (exact Fraction
  valuation at the booked centre, age a caller
  assertion since the journals record no timestamps,
  zero never due), wired as
  `BoundAmm.recentre_keeper_claim_due()`, mirrored as
  `ComposedKeeper.pool_recentre_keeper_claim_due()`,
  plus `keeper_claim_due()` / `hp_claim_due()` /
  `unallocated_insurance_claim_due()` /
  `unallocated_lp_claim_due_for()` over the existing
  claimable accessors (a None identity refuses whole:
  no payee), gating nothing: a below-threshold claim at
  any age still applies exactly as before, journal
  shapes and replay unchanged, legacy journals loading
  as before. Honest limits: the prototype cannot
  enforce destination binding, so until the rollup
  registry exists the claims are ledger moves not
  payment; the earning-event identity is still a
  caller-asserted string (upstream forgery/squatting
  surface); permissionless triggering can force timing
  (tax/accounting/dust/privacy linkage), the claim
  crediting the paid ledger with the actual transfer
  owner-batched in production; who authorizes
  `draw`/`draw_in_kind` and any nonzero protocol payout
  remain open; reopening at the section 8 gate-2 review
  (US$ 250k TVL / six months) or earlier on
  forced-claim harm, destination fraud, bloat or
  inactive balances, threshold at 50-100x measured
  transaction cost. Remaining: WP6 on-chain rolls at
  the 2026-12-22 maturity. 16 new tests
  (attributed_claim_policy boundary literals at
  99,999/100,000 sats and 4,999/5,000 cents, Fraction
  valuation at rates 3/2 and 1/3, age boundaries
  2,591,999/2,592,000 and 31,535,999/31,536,000
  seconds, zero-but-old never due, bool/float/negative
  refusals; bound and composed wiring judged not due,
  due by age, None/unknown/malformed refusing whole,
  judging journaling nothing, below-threshold claims
  still applying) pass, the full prototype suite passes
  (687 tests), and `simulate.py` exits 0.
- Phase 2 per-holder haircut allocation decided and
  implemented (2026-12-16, while WP6 on-chain rolls wait
  for the 2026-12-22 maturity): the council decided
  (DECISIONS.md section 18, 3-0 on the rule, tie-break
  hash over lexicographic 2-1 with the implementation
  seat's dissent recorded) that one draw's uncovered
  sats are allocated pro-rata largest-remainder
  exact-sum over the event-time holder snapshot: floors
  `U * b_i // S`, the residual (under the holder count)
  one sat each to the largest exact remainders, ties by
  larger balance then ascending SHA256 of
  `f"{draw_seq}\0{holder_id}"`, every holder within
  < 1 sat of exact, no minimum/exemption for tiny
  holders. Measured: U = 500 over 100,000 holders of
  1,000 cents floors to 0 allocated and ceilings to
  100,000 (200x), largest-remainder exactly 500; at
  0.01 sat/cent a 100,000-cent holder's exact 1,000 sats
  floors to 0 split 10,000 x 10 cents, so floor-only is
  escaped by splitting. The snapshot sums exactly to
  the supply as at that draw (never rescaled; a later
  snapshot trades the loss to uninformed buyers and
  rewards exiting first) and the amount is that one
  draw's explicit uncovered sats, never above the
  currency's cumulative uncovered total. Reporting
  only -- no balance moves, no journal entry, no debit
  (holders hold cents, not sats; enforcement if ever
  via redemption scaling, never double-counted) --
  implemented as `insurance.allocate_haircut_sats` /
  `InsuranceKeeper.haircut_allocation_sats`, mirrored
  by `composed.py` via `_report`, measurement in
  `simulate.py`. Honest limits: the prototype cannot
  enforce or hash-commit the event-time snapshot and a
  forged snapshot redistributes the whole haircut, so
  the figure is never debited on; fractional
  carry-forward deferred (needs journaled state); who
  authorizes `draw`/`draw_in_kind` remains open;
  reopening at the section 8 gate-2 review (US$ 250k
  TVL / six months) or earlier if debit/enforcement is
  designed, an authenticated registry exists, or
  fractional carry is needed. Remaining: WP6 on-chain
  rolls at the 2026-12-22 maturity. 12 new tests
  (hand-literal base vector and tie-breaks, hash winner
  flipping with `draw_seq`, insertion-order
  independence, exact-sum/within-1-sat invariants,
  validation-refusal matrix, journal unchanged,
  composed mirror) pass, the full prototype suite
  passes (699 tests), and `simulate.py` exits 0.
- Phase 2 draw / draw_in_kind authorization and proof
  decided and implemented (2026-12-16, while WP6
  on-chain rolls wait for the 2026-12-22 maturity): the
  council decided (DECISIONS.md section 19, 2-1 on the
  contested points with dissents recorded) that the
  journaled gap event authorizes a draw, never a
  person: permissionless unpaid trigger, caller supplies
  only the obligation reference, currency/amount/
  destination derived from the journal. A gap settlement
  (attested p1 strictly below the CET floor 0.5x P0)
  closes the vault, credits the whole collateral to the
  user side (HP 0, supply burned, no redeem fee,
  stability payable recorded unpaid whole) and derives
  the only drawable sats obligation: owed =
  ceil(burned * 10^8 / p1), 50 bps holder first-loss
  deductible, shortfall = max(0, owed - total
  collateral - deductible). `stability_unpaid` is not
  drawable (circular; HP share at 8% on EUR 10M is
  EUR 640,000/yr against a EUR 500,000 target fund).
  Covered pays into the per-currency holder-settlement
  escrow, never the caller, single-use, uncovered
  final; `draw_in_kind` only after the sats draw, on
  the uncovered residual in cents at the attested p1,
  partial, single-shot, no conversion (section 12
  stands). Legacy asserted-amount entries load only as
  exact history before the monotone cutover (first gap
  settlement or current-shape draw); the live
  asserted-amount API is gone. Measured: council vector
  shortfall 4,875,000 sats, 5%-target fund covers
  1,250,000, uncovered 3,625,000; EUR 10M supply /
  EUR 500,000 fund covers a gap to -52.75% with the
  deductible, haircuts 4.5% at -55% and 14.5% at -60%.
  Implemented in `engine.py` (`gap_settle`),
  `insurance.py` (derived obligation, reference-only
  draws, escrow ledgers, strict replay, cutover) and
  `composed.py` (mirror by slice), measurement in
  `simulate.py`. Honest limits: a false oracle print
  below the floor fabricates an obligation (residual
  threshold-oracle risk), the section 18 snapshot is
  unverifiable so escrow is a ledger not per-holder
  payment, BTC correlation makes simultaneous
  obligations across currencies likely, and obligations
  outside the gap enum have no draw path by design;
  reopening at the section 8 gate-2 review or earlier
  on a fabricated obligation, a separate cents
  obligation, an authenticated holder registry, or
  measured deductible mispricing. Remaining: WP6
  on-chain rolls at the 2026-12-22 maturity. 18 new
  tests (`test_gap_draw_authorization.py`; existing
  draw call sites migrated to the reference-only flow
  or exact legacy history without weakening
  assertions) pass, the full prototype suite passes
  (717 tests), and `simulate.py` exits 0.
- Phase 3 payout property verification prepared locally
  (2026-12-16, while WP6 on-chain rolls wait for the
  2026-12-22 maturity): new
  `scripts/verify_payout_properties.py` checks the vault
  payout math in `prototype/lifecycle.py` (collateral,
  settlement, CET grid and selection, roll trigger, fees)
  plus the section 3.4 cross-rate arithmetic against the
  whitepaper section 3.2 specification computed
  independently in exact rational arithmetic
  (`fractions.Fraction`) -- no expected value copies an
  implementation formula. Grid: entry prices 1 cent to
  10^15 cents/BTC, mints 1 cent to 10^12 cents, every CET
  step, settlement prices across and beyond [0.5x, 2.0x]
  including the exact 0.5x/0.7x/1.3x/2.0x boundaries
  +-1 cent. Measured: 243,105 checks, 0 failures; peg
  error at most 0.5 sat when unclamped; the exact user
  claim at the 0.5x floor exceeds the locked total by at
  most 1.98 sats on the grid (collateral-floor bound
  <2 sats, so no shortfall finding); nearest-CET selection
  error at most 23.53 bps against a 25 bp half-step; HP
  2x return error within its sat-rounding bound (worst
  93.5% of the bound). Honest limits: property
  verification over a grid is not a formal proof and not
  an independent audit -- the Phase 3 audits, formal
  verification proper and any mainnet step remain future
  and owner-gated; dust vaults whose collateral floors to
  0 sats are refused at mint and counted separately, not
  payout-verified. Remaining: WP6 on-chain rolls at the
  2026-12-22 maturity. 5 new tests
  (`test_payout_properties.py`: reduced grid plus the
  section 3.3 worked example as fixed vectors, within
  1 sat of the exact spec claim and within the paper's
  100-sat display granularity) pass, the full prototype
  suite passes (722 tests), and `simulate.py` exits 0.
- Phase 3 AMM property verification prepared locally
  (2026-12-16, second part, while WP6 on-chain rolls wait
  for the 2026-12-22 maturity): new
  `scripts/verify_amm_properties.py` checks the hybrid AMM
  swap math in `prototype/amm.py` (CL + stableswap legs,
  5 bp fee) as spec-level invariants from whitepaper
  sections 4.2/4.5 and DECISIONS.md sections 8-10, in exact
  rational arithmetic -- no CL or stableswap formula is
  reimplemented as its own oracle. Properties: input/gross/
  net-fee conservation, fee = floor(5 bps of gross), dust-leg
  rule, output within reserves, CL hard stop before the
  stableswap leg is used, CL leg price inside its range, no
  free money at the oracle rate from a balanced pool, quote
  purity and quote == swap, exact reserve/fee accounting
  (output reserves fall by gross, the fee is credited to the
  fee balance in the output currency and does not stay in
  reserves), refusal and `min_amount_out` atomicity,
  monotonicity, round-trip and splitting bounds, 80/20/0
  fee-split and fee-claim conservation after every swap, and
  pool oracle value along deterministic swap sequences.
  Grid: 20 pool configurations (balanced genesis-like at
  rate 1.08 with the decided A = 25 / 50 bp defaults,
  imbalanced and one-sided reserves, tiny to large pools,
  rates 0.85-160.00, A 5-1000, CL range 10-200 bps), amounts
  1 cent to 4x reserves, both directions; refusals counted
  separately, never as property passes. Measured: 202,619
  checks, 0 failures; balanced gross gain at the oracle rate
  at most -0.04 cents (never positive); round trips from
  balanced pools and from reachable post-whale and
  post-re-centring states never profit (best measured
  outcome -1 cent); splitting gains at most 2 cents of
  flooring, and the bound is attained (A = 50, range 100 bps,
  amount beyond reserves); pool oracle value never falls
  below genesis along sequences (worst measured delta
  +0.08 cents). Findings measured, not asserted away: an
  artificially imbalanced genesis pool (centred CL leg beside
  a heavily imbalanced stableswap leg -- a state swaps alone
  cannot reach from balanced genesis, because CL routes
  first) quotes the rebalancing direction up to 66.88 bps
  better than the oracle rate and a round trip there profits
  262,344 cents on 38,500,000 in (cross-leg arbitrage, the
  known centre-lag/LVR exposure of DECISIONS.md sections
  8/10, not a math error); average price can improve with
  size by up to 4.59 bps when a growing trade exhausts the
  CL leg at its edge and routes to a stableswap leg still
  quoting near the peg, so average-price-worsens is asserted
  only within the range-width-plus-flooring bound. Honest
  limits: property verification over a grid is not a formal
  proof and not an independent audit -- the Phase 3 audits,
  formal verification proper and any mainnet step remain
  future and owner-gated; the breaker pause of DECISIONS.md
  section 10 lives in `bound_amm.py`, not this unbound layer,
  and is not checked here. Remaining: WP6 on-chain rolls at
  the 2026-12-22 maturity. 13 new tests
  (`test_amm_properties.py`: reduced grid, hand-computed
  vectors from the section 4.2 fee table and sections 8-9,
  and the two measured counterexamples pinned as regression
  evidence) pass, the full prototype suite passes (735
  tests), and `simulate.py` exits 0.
- Phase 3 insurance property verification prepared locally
  (2026-12-17, third part, while WP6 on-chain rolls wait for
  the 2026-12-22 maturity): new
  `scripts/verify_insurance_properties.py` checks the
  insurance math in `prototype/insurance.py` (protocol roll
  fee, stability fee, gap-settlement obligation, per-holder
  haircut allocation, in-kind credit) as spec-level
  invariants from whitepaper sections 7/8 and DECISIONS.md
  sections 5, 12, 18, 19, in exact rational arithmetic -- no
  insurance formula is reimplemented as its own oracle; where
  a spec formula is the oracle (1 bp roll fee floored, the
  stability accrual floor, owed ceiling / deductible floor)
  it is asserted as exact-rational bounds. Properties: roll
  fee free inside the 7-day interval and floor(1 bp) outside
  it, dust floor at 10,000 sats, monotonicity and splitting
  bounds for both fees, stability APY at the 1%/3%/8% points
  and the whitepaper section 7 worked example, gap owed
  covering the burned face with under 1 sat of ceiling
  overpay, deductible never above 50 bps of owed, shortfall
  conservation and monotonicity in collateral, burned face
  and attested price, exact zero-shortfall threshold, haircut
  exact-sum with every holder within < 1 sat of the exact
  pro-rata share, residual 0 <= R < holder count,
  largest-remainder ordering, balance monotonicity,
  determinism and insertion-order independence, scale
  invariance, splitting bounds, in-kind credit conservation,
  per-currency segregation, no sats balance moving, counted
  zero, and refusal atomicity throughout. Grid: collateral 0
  to the whole BTC supply, stability rates 0-10,000 bps
  (across and beyond the decided 100-800 band; the pure
  function does not validate the band, `accrue` does), burned
  faces 1 to 10^12 cents, attested prices 1 to 10^15
  cents/BTC, holder snapshots of 1 to 100,000 holders
  (equal, whale/dust and deterministic pseudo-random);
  refusals counted separately, never as property passes.
  Measured: 240,372 checks, 0 failures; worst haircut
  deviation from the exact share 0.99999 sat; residual up to
  50/51 of holders rounded up; splitting a holder into up to
  10,000 dust holders gains at most 1 sat (exact-sum removes
  the floor-only escape section 18 rejected). Findings
  measured, not asserted away: a lineage charged at t=0 and
  then weekly is charged 53 times inside the first 365-day
  window (53 bps of a constant collateral in year one,
  settling to the long-run 365/7 = 52.14 charges/year;
  DECISIONS.md section 5 states a 52 bps/year ceiling);
  hourly stability accrual floors to zero on small vaults
  (100,000 sats of collateral at the 3% default collects 0
  over a year of hourly accrual vs 3,000 sats accrued
  annually, and even at 1 BTC hourly accrual loses 4,080
  sats/year to flooring; the 1-sat hourly threshold at 3% is
  ~292,000 sats of collateral, so accrual cadence is a
  flooring decision); at exactly p1 = 0.4975 x P0, where the
  exact arithmetic cancels (collateral covers owed net of
  the 50 bp deductible), the collateral floor, owed ceiling
  and deductible floor leave a 2-sat shortfall on a
  100,000,000-cent mint at P0 9,000,000 -- a dust-sized but
  real obligation where the exact math says none. Honest
  limits: property verification over a grid is not a formal
  proof and not an independent audit -- the Phase 3 audits,
  formal verification proper and any mainnet step remain
  future and owner-gated; a successful `draw_in_kind` is not
  exercised here because it needs a journaled gap-settlement
  obligation (the signed-round fixture of
  `test_gap_draw_authorization.py`), so in-kind coverage is
  credit conservation/segregation/counted-zero plus draw and
  draw_in_kind refusal atomicity on malformed or unknown
  references. Remaining: WP6 on-chain rolls at the 2026-12-22
  maturity. 12 new tests (`test_insurance_properties.py`:
  reduced grid, hand-computed vectors from whitepaper
  section 7 and DECISIONS.md sections 5, 18, 19, and the
  three measured findings pinned as regression evidence)
  pass, the full prototype suite passes (747 tests), and
  `simulate.py` exits 0.
- Phase 3 forwards property verification prepared locally
  (2026-12-17, fourth part, while WP6 on-chain rolls wait for
  the 2026-12-22 maturity): new
  `scripts/verify_forwards_properties.py` checks the forwards
  math in `prototype/forwards.py` (required collateral,
  bounded cash settlement, +-30% roll trigger, open-terms
  validation, roll successor funding composition) as
  spec-level invariants from whitepaper section 4.4 and the
  module's documented design, in exact rational arithmetic --
  no forwards formula is reimplemented as its own oracle;
  where a spec formula is the oracle (ceiling collateral at
  hedger 2x / HP 1x the locked amount, floor pnl) it is
  asserted as exact-rational bounds. Properties: collateral
  covering each side's bounded worst case by <1 sat of
  ceiling, 2-to-1 asymmetry up to the ceilings, total 3x the
  locked amount up to <2 sats, dust 1-sat minimums,
  monotonicity in notional/strike/inception price, splitting
  and doubling bounds, settlement conservation (premium
  outside the split), payouts never negative at exactly
  required collateral inside and far outside the [0.5x, 2.0x]
  range (no margin calls), pnl bounded by the other side's
  required collateral, clamp bounds/behaviour and cap flags
  per leg and direction, pnl floor and sign, the section 4.4
  guaranteed amount exact in USD terms and inside the range,
  monotonicity in spot and BTC price, excess-collateral
  pass-through, settlement splitting bounds, trigger
  boundaries exact at +-30% (inclusive), due-reason
  composition, roll successor funding identity, and the
  open-terms refusal matrix. Grid: notionals 1 to 10^12
  cents, strikes 500,000-2,000,000 micro including odd
  values, inception BTC prices 3 to 10^12 cents, settlement
  spot from 1 micro to 10x strike and BTC price from 1 cent
  to 10x inception; refusals counted separately, never as
  property passes. Measured: 277,027 checks, 0 failures;
  every ceiling/floor rounding under 1 sat; minimum payout
  0, attained at the spot-doubles/BTC-halves corner;
  splitting a notional costs at most 2 sats total (1 per
  side) of extra ceiling collateral. Findings measured, not
  asserted away: the capped guarantee is asymmetric -- as
  spot falls to zero the hedger keeps only ~half the locked
  amount (measured ratio down to 0.50000025), while at 10x
  the strike its total is 9x locked, so the cap bounds the
  HP's loss but not the hedger's windfall and only the
  downside breaks the guarantee against the hedger; the pnl
  floor favours the HP by up to <1 sat on every settlement,
  and on a 1-cent dust forward (each side posting the 1-sat
  minimum, total collateral 40,000x the locked amount in
  sats) a 1-micro adverse move floors an exact pnl of
  -5x10^-11 sats to -1 sat, half the total collateral
  changing hands; rolling at spot 2.00 with BTC halved
  demands a hedger top-up of 853,333,334 sats on the
  EUR 100,000 at 1.08 example, 3.56x its original
  240,000,000 posting (HP top-up up to 1x its original), so
  a roll through a combined FX+BTC move is a large liquidity
  demand even though the old forward never margin-calls; the
  pure math assumes validated inputs -- zero inception price
  raises ZeroDivisionError rather than ForwardError, a
  negative notional returns negative required collateral,
  and a zero settlement BTC price is silently clamped to
  the 0.5x bound (validation lives in open_forward and the
  booked rounds). Honest limits: property verification over
  a grid is not a formal proof and not an independent audit
  -- the Phase 3 audits, formal verification proper and any
  mainnet step remain future and owner-gated; forwards
  launch in Phase 4, after spot is proven, and the journal/
  booking/roll application layers are covered by
  `test_forwards.py`, not re-verified here. Remaining: WP6
  on-chain rolls at the 2026-12-22 maturity. 11 new tests
  (`test_forwards_properties.py`: reduced grid, hand-computed
  vectors from section 4.4 and the documented design, and
  the measured findings pinned as regression evidence) pass
  and `simulate.py` exits 0.
- Phase 3 cap-ladder property verification prepared locally
  (2026-12-17, fifth part, while WP6 on-chain rolls wait for
  the 2026-12-22 maturity): new
  `scripts/verify_cap_ladder_properties.py` checks the
  per-currency supply-cap ladder in `prototype/cap_ladder.py`
  (ROADMAP Phase 3 cap US$ 100,000, Phase 4 evidence scaling
  to US$ 1,000,000 and US$ 10,000,000) as spec-level relations
  between observed pre/post state -- no transition function is
  reimplemented as its own oracle; caps, the 182.5-day clean
  period and the depeg thresholds enter as specification
  literals, and a refusal counts only when a spec condition
  for it held in the observed pre-state, with atomicity.
  Coverage: advance timing around both clean-period
  boundaries and the top tier for every currency (USD/EUR/
  BRL), depeg magnitude x duration grid around >100 bps /
  >3600 s from fresh, promoted and draw-paused states,
  draw/post-mortem at every tier, `check_mint` around and far
  beyond every cap, all 8^5 length-5 event sequences plus
  two-currency interleavings with replay of every reached
  journal, malformed (bool-as-int included) and
  non-monotonic refusal matrix, and single-field journal
  forgeries with the hash chain recomputed; refusals counted
  separately, never as property passes. Measured: 1,614,044
  checks, 0 failures, 60,267 refusals; minimum
  genesis-to-top-tier time exactly two clean periods
  (31,536,000 s = 365 days); cap never decreases, promotion
  exactly one tier only after a full clean period, exactly
  100 bps or exactly 3600 s never disqualifies, `check_mint`
  never permits above the tier cap and the cap is exactly
  reachable, currencies fully isolated. Findings measured,
  not asserted away: a late advance discards clean time
  beyond one period instead of banking it (top tier delayed
  second-for-second; a full period late means top at genesis
  + 3 periods); 182 daily near-miss depegs at exactly 100 bps
  lasting a day each never reset the clock -- the threshold
  is a cliff with no accumulation below it -- while one
  disqualifying depeg 1 s before promotion delays it by a
  full period minus 1 s, and a draw then with a 30-day
  post-mortem wait by a period + 30 days - 1 s; a draw pauses
  scaling but not minting (mints up to the cap still check
  true while paused, top tier included), a second draw while
  paused needs no second post-mortem, and a disqualifying
  depeg's duration is not added to the restarted clock;
  rechained derived-field forgeries (tier/clock/pause/cap/
  disqualifying, 90 cases) all fail replay, but 8 of 64
  rechained single-field input forgeries and rule-consistent
  structural alternatives (dropped middle depeg, duplicated
  clean depeg, cross-currency reorder) load as alternative
  histories, and a truncated prefix journal loads as the
  earlier state -- the hash chain anchors consistency, not
  history or length, against an external copy. One real
  defect found and fixed with a regression test: `from_dict`
  accepted `version=1.0` and the constructor accepted
  `genesis_at=True`/`1.0` beside a journal (Python equality)
  against the exact writer shape; both now require a true
  int. Honest limits: property verification over grids and
  exhaustive short sequences is not a formal proof and not
  an independent audit -- the Phase 3 audits, formal
  verification proper, the immutable mainnet cap and any
  mainnet step remain future and owner-gated; draw/depeg/
  post-mortem facts and USD-equivalent supply conversion are
  caller assertions. Remaining: WP6 on-chain rolls at the
  2026-12-22 maturity. 12 new tests
  (`test_cap_ladder_properties.py`: reduced grid,
  hand-computed vectors, measured findings pinned as
  regression evidence) plus the regression test in
  `test_cap_ladder.py` pass (52 tests with
  `test_composed_cap_ladder.py`) and `simulate.py` exits 0;
  the full prototype suite was not run this round.
- Phase 2 SATBRL oracle leg prototyped locally (2026-12-17,
  while WP6 on-chain rolls wait for the 2026-12-22 maturity):
  new pure module `prototype/oracle/brl_leg.py` implements the
  whitepaper section 3.5 price-feed design -- PTAX fixes the
  amount owed, a live quote moves the money. Settlement/roll
  price is the PTAX-derived BTC/BRL (attested BTC/USD cents x
  PTAX USD/BRL micro, exact integer centavos, half-to-even, no
  float in the derived path; R$ 511,200.00 at the design rates
  BTC/USD 90,000 x USD/BRL 5.68); mint/redeem between fixings
  executes at the live BTC/BRL spot median (minimum 3 distinct
  venues, 1% median discard reusing `oracle.median_discard`).
  The PTAX reference leg is required with a freshness check
  mirroring `ecb_reference_failure` (7-day bound labelled a
  design choice, no Brazilian holiday calendar encoded), and
  derived-vs-live divergence over the section 5 0.5% cross
  threshold halts the leg whole, compared in exact integers:
  live median R$ 513,756.00 (fix +0.5% exactly, 50.00 bps)
  stands, R$ 513,756.01 halts. Malformed inputs (bool,
  non-positive, missing PTAX leg, too few venues, stale fix)
  halt with named reasons, mirroring `build_round`; nothing
  journals, nothing signs, no network. The oracle diversity
  review is recorded in the module header: PTAX's trimmed
  dealer poll (Res. BCB 45/2020) is independent of exchange
  order books, aggregators republishing PTAX or a venue print
  do not count as extra sources, PTAX alone cannot execute
  mint/redeem (daily morning average published about 13:05
  Brasilia time, nobody transacts at it, weekend fix is
  Friday's), and the residual risks are publication lag,
  weekend/holiday gap, the single-fix publisher surface, and
  the still-open choice of PTAX buy/sell/midpoint side, which
  the module takes as a caller input and does not decide.
  Honest limits: tolerances borrowed from the BTC/EUR legs are
  inference for BTC/BRL venue spreads (unmeasured, no live
  feed wired); the module counts distinct venue names and
  cannot verify operator independence; wiring into the
  attestation round (v2 shape unchanged) and engine, a live
  PTAX/spot feed, and a Signet SATBRL vault remain pending.
  18 new tests (`prototype/oracle/tests/test_brl_leg.py`:
  hand-computed literals from section 3.5, divergence boundary
  both sides, stale/future/missing PTAX, discard outlier,
  purpose selection) pass, the oracle suite passes from the
  repo root (334 tests), the full prototype suite passes
  (747 tests), and `simulate.py` exits 0 with a measured
  SATBRL oracle-leg section (settlement R$ 511,200.00, live
  median R$ 512,000.00, divergence 15.65 bps).
- Phase 2 SATBRL leg wired into the attestation round
  (2026-12-17): `oracle.build_round` accepts optional
  `ptax_usd_brl_micro`, `ptax_date` and `btc_brl_spot_prices`
  inputs; supplying any of them builds the leg through
  `brl_leg.build_brl_leg` off the round's attested BTC/USD
  TWAP cents and carries it as the round's nested `brl_leg`
  field (settlement cents, live spot median cents, PTAX
  micro/date, divergence, kept/discarded venues), so
  `brl_leg.select_price_cents` consumes the field as written.
  `canonical_message` (sorted keys, compact separators) signs
  the leg field for field; `verify_round` accepts exactly the
  Phase 1 field set or that set plus `brl_leg`, and judges the
  leg semantically: exact subfield shape, leg priced off this
  round's BTC/USD cents, settlement cents recomputing in
  exact integers, PTAX date fresh at signing time, live median
  within the exact 50 bps cross threshold (not just the
  rounded bps field), at least 3 distinct spot venues across
  kept and discarded. Halts mirror the EUR leg: stale PTAX or
  fewer than 3 venues (precondition) returns no round;
  divergence over 50 bps returns the round unsigned with the
  halt named `brl: ...`. A round without BRL inputs is
  byte-identical to the pre-wiring canonical message (pinned
  as a literal in the tests). Honest limits, unchanged: the
  inputs are caller-supplied -- no live PTAX/spot feed is
  wired; which PTAX side (buy/sell/midpoint) the micro value
  binds to is still undecided; the engine does not consume
  `brl_leg` for mint/redeem yet and the v2 round shape
  (`attestation_v2.py`) is unchanged; a Signet SATBRL vault
  remains pending. 13 new tests
  (`prototype/oracle/tests/test_brl_round_wiring.py`:
  hand-computed literals, divergence/stale/too-few-venues
  halts, tamper of every BRL subfield, malformed leg shapes
  failing cleanly, no-BRL byte identity) pass, the oracle
  suite passes from the repo root (347 tests), the prototype
  suite passes (747 tests), and `simulate.py` exits 0.
- Phase 2 engine consumes the SATBRL leg (2026-12-17): the v2
  round now carries the leg too --
  `attestation_v2.build_round_v2` takes the same optional
  PTAX/live-spot inputs as `oracle.build_round` and
  `validate_round_v2` judges a present `brl_leg` field by
  field (the shared semantic check), rounds without BRL
  inputs byte-identical to before -- because the booking
  ledger judges v2 rounds, so a leg only the v1 round could
  carry could never book. The emulated engine
  (`prototype/engine.py`) opens currency "BRL" vaults
  (booking pin "SATBRL"; `lifecycle.CURRENCIES` and the Rust
  currency set are not widened -- engine emulation only) and
  prices every BRL transition off the booked round's leg via
  `brl_leg.select_price_cents`: mint and redeem at the live
  spot median (a mint's P0 is the live price), gap-settle
  and roll at the PTAX-derived settlement price (a roll
  binds both the closing CET split and the successor's
  reopening collateral/P0 to the fix), roll-check recording
  and judging roll-due on the settlement price a roll would
  bind to. A BRL round with no leg, a malformed leg or a
  non-positive price raises before booking -- round not
  burned, no journal entry -- and the CET-range,
  below-floor, roll-due and zero-collateral pre-checks read
  the same per-transition price the apply step uses;
  journal shapes are unchanged and replay recomputes BRL
  amounts from the consumed rounds (forged top-up refused).
  USD/EUR pricing and journal shapes are untouched. Honest
  limits, unchanged: inputs caller-supplied, no live
  PTAX/spot feed; PTAX buy/sell/midpoint side undecided; no
  lifecycle/Rust BRL, no Signet SATBRL vault. 9 new tests
  (`prototype/tests/test_engine_brl.py`: hand-computed
  literals at BTC/USD 90,000 x PTAX 5.68 = 51,120,000
  centavos settlement vs 51,300,000 live, mint/redeem live,
  roll/gap-settle/roll-check settlement, leg-less and
  malformed-leg pre-booking refusal with the round still
  usable for a USD vault, unknown currency refused, replay
  round-trip and forged-amount refusal) pass, the prototype
  suite passes (756 tests), and `simulate.py` exits 0.
- Phase 2 lifecycle/Rust currency widening (2026-12-17): BRL
  joins `lifecycle.CURRENCIES` and the Rust currency set
  (`Currency::Brl` in `terms.rs`, tag byte 0x42 on both sides;
  the vault-id cross-language literal for the prototype SATBRL
  terms -- R$ 10,000 mint at the live R$ 513,000.00 median,
  collateral 1,949,317 sats/side -- is pinned in both test
  suites, and `oracle/dlc.vault_id` plus the DLC/threshold
  announcement currency sets widen with it so no side names a
  currency the other refuses). The dry-run lifecycle ledger
  prices BRL off the verified round's `brl_leg` through
  `brl_leg.select_price_cents`, the engine precedent: an
  attested mint's P0 must equal the live spot median (a mint at
  the PTAX fix is refused), settle and roll bind to the
  PTAX-derived settlement price with the successor reopening at
  the fix, and a BRL mint/settle/roll against a leg-less round
  (a valid Phase 1 shape for USD/EUR) or a malformed leg
  refuses with a named `LifecycleError` before anything is
  journaled -- never a fallback to the USD/EUR price; ledger
  bytes are asserted unchanged across each refusal. The
  operator-asserted fixture mint contract is unchanged for
  BRL, settlement record shapes are unchanged (the PTAX
  micro/date stay in the round, which the ledger does not
  store -- the USD/EUR close limit), `cli.py` mint accepts
  BRL, the WP6 cross-check stays USD/EUR-only explicitly
  (BRL closes ignored, not counted and not a refusal), and the
  Rust WP5 pair gate now refuses any pairing but one SATUSD +
  one SATEUR by name in release builds too (it was a
  same-currency check plus a `debug_assert`, which a USD/BRL
  pair would have passed). `cap_ladder` and insurance validate
  against `lifecycle.CURRENCIES`, so BRL is a known currency
  there now; their unknown-currency tests moved to JPY.
  Honest limits, unchanged: inputs caller-supplied, no live
  PTAX/spot feed; PTAX buy/sell/midpoint side undecided; no
  Signet SATBRL vault (`wp5.py`/`wp5_setup` stay USD/EUR --
  that is the WP5 pair driver, not the currency set); the
  lifecycle ledger remains dry-run only. 10 new tests
  (`prototype/tests/test_lifecycle_brl.py`: hand-computed
  literals at BTC/USD 90,000 x PTAX 5.68 = 51,120,000
  centavos settlement vs 51,300,000 live -- settle CET step
  99 user 1,959,113 / HP 1,939,521, maturity roll successor
  collateral 1,956,181 with HP top-up 16,660, -30% trigger
  roll at the 35,784,000 fix -- leg-less and malformed-leg
  refusal with the ledger byte-unchanged, cross-check
  ignoring a BRL close, unknown currency still refused) plus
  Rust terms/oracle-set/pair tests pass, the prototype suite
  passes (766 tests), the oracle suite passes from the repo
  root (347 tests), `cargo test` passes (110 tests), and
  `simulate.py` exits 0.

- Phase 2 PTAX side decided: exact midpoint (2026-12-17,
  DECISIONS.md section 20, internal council 3-0): the SATBRL
  leg binds to the exact midpoint of the PTAX buy and sell
  sides (Res. BCB 45/2020 arts. 1-4: dealers' average buy
  and sell quotes), because neither vault party buys or
  sells dollars at the fix -- either side alone would pay
  one party a systematic half-spread rent (~0.6 bps at the
  section 3.5 average 0.012% gap; design pair buy 5.679660 /
  sell 5.680340: buy-only fix R$ 511,169.40, midpoint
  R$ 511,200.00, sell-only R$ 511,230.60). Both sides are
  now required named inputs everywhere (`brl_leg`,
  `oracle.build_round`, `attestation_v2.build_round_v2`);
  settlement is `btc_usd_cents x (buy + sell) / 2_000_000`
  in exact integers (odd sums are exact half-micro
  midpoints, carried as `ptax_midpoint_twice_micro`), a
  missing/malformed side or an inverted pair (buy above
  sell) halts/refuses by name, and a legacy leg carrying
  one ambiguous `ptax_usd_brl_micro` refuses in selection,
  round verification, engine (before booking) and
  lifecycle (before journaling) instead of being
  reinterpreted. WHITEPAPER.md/.pt-BR.md section 3.5 and
  ROADMAP.md Phase 2 updated in sync. Honest limits,
  unchanged: inputs caller-supplied, no live PTAX/spot
  feed; no Signet SATBRL vault; lifecycle dry-run only.
  2 new oracle tests plus widened BRL cases in the wiring,
  engine and lifecycle suites (52 BRL tests) pass, the
  oracle suite passes from the repo root (349 tests), the
  prototype suite passes (766 tests), and `simulate.py`
  exits 0 with the section 20 measurement asserted.

- Phase 2 PTAX feed adapter (2026-12-17,
  `prototype/oracle/ptax_feed.py`): the SATBRL leg's PTAX
  inputs now have a source adapter for the BCB Olinda
  OData service (no key; `CotacaoDolarDia` for one date,
  `MM-DD-YYYY`, `$select` pinning `cotacaoCompra`,
  `cotacaoVenda`, `dataHoraCotacao`). The parser is pure
  and offline-tested: Decimal parsing so no float ever
  decides, both sides converted to exact micro-units
  (5.679660/5.680340 -> 5,679,660/5,680,340; sub-micro
  precision refuses by name, never rounds a settlement
  fix), only the "Fechamento" (closing) bulletin counts
  when `tipoBoletim` tags are present, identical
  duplicates collapse while disagreeing fixes refuse,
  an empty weekend/holiday payload is a named no-fix
  refusal (never a carried-forward price), and an
  expected-date mismatch refuses a wrong-day fix. Output
  is exactly the `ptax_buy_usd_brl_micro` /
  `ptax_sell_usd_brl_micro` / `ptax_date` triple
  `build_brl_leg`/`build_round` consume (integration
  test: design pair settles at 51,120,000 centavos);
  `fetch_ptax` takes an injectable opener and is never
  exercised against the network in tests. Honest limits:
  the adapter is not yet wired into the attest CLI, the
  live BTC/BRL spot feed and the Signet SATBRL vault
  remain pending, and no live Olinda response has been
  fetched by the test suite -- the payload shape is the
  researched 2026-12-17 contract, fixture-tested. 20 new
  offline tests pass (`test_ptax_feed.py`, hand-computed
  literals).
- Phase 2 live BTC/BRL spot feed + attest wiring
  (2026-12-17, `prototype/oracle/btc_brl_feed.py`,
  `attest --with-brl`): the SATBRL leg's live side now
  has a source feed over four venues in the researched
  2026-12-17 contracts -- venue E v4 tickers
  (`BTC-BRL` row by `pair`/`symbol`, `last` as a decimal
  string), venue A market-data `ticker/price`
  (`BTCBRL`), venue H v3 ticker (`btc_brl`, `success`
  exactly true), venue G REST v3 `ticker/24hr` (public
  endpoint; `data` envelope with exactly one `btcbrl`
  row, nested `last_trade.price` string; venue I
  considered and rejected, winding down its Brazil
  exchange operations) -- with strict parsers (duplicate JSON
  keys refuse, symbol/book must match exactly, price
  must be a plain unsigned decimal string parsed via
  Decimal, positive and below a R$ 1 billion plausible
  bound; duplicate matching rows and error envelopes
  refuse by name) and `(prices, errors)` aggregation
  mirroring `oracle.fetch_btc_usd_spot`, opener
  injectable and bounded/no-redirect by default. The
  PTAX adapter is wired in beside it:
  `ptax_feed.fetch_latest_ptax` walks back from the
  current America/Sao_Paulo date over no-fix days only
  (empty `value` now raises the named `NoFix`
  subclass; any other error propagates immediately, no
  walking past a broken feed), at most 7 days, and an
  all-no-fix range refuses naming the range. In the
  CLI, `attest --with-brl` collects both sides through
  the unit-testable `attest.collect_brl_inputs` and
  passes them into `oracle.build_round`; a PTAX fetch
  failure halts with halt evidence (`round: None`), no
  signature, exit 2, while spot errors print like the
  other legs and fewer than 3 venues halts inside
  `build_round`. Without the flag the CLI is unchanged.
  Honest limits: four venues against the leg minimum
  of three -- one venue failure still meets the
  minimum, two halt the BRL leg -- the venue contracts
  are researched fixtures with no live response fetched
  yet (live verification pending), counting venue names
  does not by itself verify operator independence, and
  the Signet SATBRL vault remains pending. 31 offline
  tests pass in the file (`test_btc_brl_feed.py`, hand
  literals: design rates settle and mint/redeem at
  51,120,000 centavos through the collector into
  `build_round`).
- Phase 2 SATBRL feeds live-verified; venue H replaced by
  venue F (2026-12-17, superseding the "live verification
  pending" limit above): all four venue contracts and
  the PTAX Olinda contract were fetched live once and
  answered in exactly the fixture shapes -- Mercado
  Bitcoin, venue A and venue G around R$ 259.5k-260.6k,
  PTAX 2026-12-16 fix cotacaoCompra 5.76850 /
  cotacaoVenda 5.76910. venue H did not: its
  `btc_brl` ticker answered HTTP 400 "Unknown
  OrderBook btc_brl" (the book no longer exists
  there), which left only three live venues, exactly
  the leg minimum with no redundancy. venue F v5 market
  ticker (`instId=BTC-BRL`, live-verified the same
  day: `code` "0", one `data` row, `instType` SPOT,
  `last` "259800" as a plain decimal string) replaces
  it in `btc_brl_feed.py` with the same strictness --
  error envelope, non-string code, zero/two rows,
  wrong instrument, non-SPOT type and non-string
  `last` all refuse by name -- restoring the spare
  venue. Honest limits: live-verified once is not a
  guarantee the contracts stay (venue H is the proof),
  counting venue names still does not verify operator
  independence, and the Signet SATBRL vault remains
  pending with the lifecycle ledger dry-run only. 33
  offline tests pass in the file
  (`test_btc_brl_feed.py`).
- Phase 2 Signet SATBRL vault path prepared offline
  (2026-12-17, `prototype/wp5.py` + `wp5_setup`): what
  blocked a BRL vault was only the WP5 layer -- the
  scaled-mint cap table had no BRL, `plan` had no BRL
  leg, every `wp5.py` subcommand limited `--currency` to
  USD/EUR, and the Rust `wp5_setup` currency parser
  refused `brl` (setup/complete/status, the DLC
  announcement and the lifecycle math were already
  currency-generic). BRL now joins the caps at the
  prototype scale -- R$ 100 mint (10,000 centavos) at the
  section 3.5 design rate BTC/BRL R$ 511,200
  (51,120,000 centavos) locks floor(10,000 * 1e8 /
  51,120,000) = 19,561 sats/side -- `plan` takes an
  optional BRL leg priced at the live BTC/BRL spot median
  (a mint executes at a live quote; the PTAX-derived fix
  binds settlement) and reports the exact per-wallet
  shortfall against the funded 241,111-sat USD/EUR
  wallets (250,672 collateral + 1,500 fees at the design
  rates = 11,061 sats/wallet still to fund; the BRL cap
  was not in the faucet sizing, and the two-vault plan is
  unchanged), all subcommands and the Rust parser accept
  BRL as a separate vault (the WP5 pair gate still
  requires one SATUSD + one SATEUR and refuses a BRL leg
  by name), and the BRL setup/complete records label the
  section 3.5 price sources (P0 live spot median, P1
  PTAX-derived fix, both operator-supplied -- this driver
  fetches and verifies neither feed; that stays
  `attest --with-brl`). Honest limits: nothing was
  broadcast and no SATBRL vault has run on Signet --
  funding one still needs faucet coins in both wallets
  plus the runbook operator steps; the lifecycle ledger
  remains dry-run only. 5 new Python tests
  (`test_wp5.py`, 31 in the file: hand literals at the
  design rate, at the R$ 513,000 live median -- mint
  10,035 at the same 19,561 cap -- and at half the design
  rate, plan totals/fee budget/shortfall, offline BRL
  setup + complete at the PTAX fix through the Rust
  builder -- step 99, user 19,660 / HP 19,462 -- and
  unknown-currency refusal on both sides) plus 1 new
  Rust bin test (`cargo test` 111 tests) pass, and
  `simulate.py` exits 0.
- Phase 3 engine property verification prepared locally
  (2026-12-17, eighth part, while WP6 on-chain rolls wait
  for the 2026-12-22 maturity): new
  `scripts/verify_engine_properties.py` checks the
  booking-wired mint/redeem engine in `prototype/engine.py`
  (open/mint/redeem/gap_settle/roll_check/roll, whitepaper
  sections 3.2/4, DECISIONS.md sections 5/10/19) as
  spec-level relations -- accounting identities, exact
  rational floor bounds on collateral and the 0.10% fees,
  CET grid relations, monotonicity, exact one-cent flips
  at the CET floor/cap (odd P0 included), the +-30% roll
  triggers, maturity and the zero-collateral boundary,
  refusal atomicity (pre-check refusals book and journal
  nothing and burn no round; booking refusals are recorded
  and move no balance), breaker/replay/single-use gates,
  BRL live-vs-settlement price selection, and journal
  replay with rechained single-field forgeries -- with no
  engine formula reimplemented as its own oracle; refusals
  counted separately, never as property passes. Coverage:
  mint price x size x currency grids, a redeem sweep
  across [0.5x, 2.0x] of P0, gap/roll/roll-check grids,
  the full action x vault-status matrix, malformed-round
  and BRL-leg matrices, dense pre-check price grids, and
  62 rechained journal forgeries. Measured: 49,562
  checks, 0 failures, 47,080 refusals; CET peg error
  within 0.5 sat when unclamped (worst 0.499996 sat),
  nearest-CET distance within half a grid step (bound
  attained), every floor remainder under 1 sat. Findings
  measured, not asserted away: gap recovery is always
  strictly below the peg face at the attested price
  (99.9999% of face one cent below the floor, 2% of face
  at 1% of P0); the roll's would-be redeem+mint fees are
  about 10x the 1 bp protocol roll fee and the largest
  roll top-up is half the new total (at the CET floor,
  HP share 0); roll-due is judged on the round's
  signed_at, not presentation time; pre-checks trust the
  presented price only to refuse early, never to apply,
  and a negative/zero price refuses pre-booking on
  redeem/roll but is a recorded booking refusal on
  mint/gap/roll-check; rechained derived-field forgeries
  all fail replay, but substituting another valid party
  key in the open entry (2 cases) loads as an alternative
  history (the booking pin anchors the oracle set, not
  the party keys) and a consistently truncated
  journal+booking prefix loads as the earlier state. One
  real defect found and fixed with regression tests: mint
  had no state guard, so a roll successor (open by
  continuation, its own mint single-use unconsumed) could
  mint a second time, doubling supply and producing a
  journal `from_dict` itself refused to reload; minting a
  non-unminted vault now refuses before booking. Two
  smaller defects fixed with it: the idempotent re-open
  path leaked `booking.BookingError` instead of
  `EngineError` (a non-bytes party key leaked
  `TypeError`), and `from_dict` accepted `version=1.0`.
  Honest limits: property verification over grids is not
  a formal proof and not an independent audit -- the
  Phase 3 audits and any mainnet step remain future and
  owner-gated; balances are ledger numbers in one
  process, with no CET completed, no transaction built,
  no rollup, token or real funds; the booking rule is
  policy for honest keepers, not an L1 lock; fees accrue
  with no recipient split and top-ups are ledger numbers
  nobody is proven to have paid. Remaining: WP6 on-chain
  rolls at the 2026-12-22 maturity. 11 new tests
  (`test_engine_properties.py`: reduced grid,
  hand-computed vectors, measured findings pinned as
  regression evidence) plus 3 regression tests in
  `test_engine.py` pass (41 tests with
  `test_engine_brl.py`) and `simulate.py` exits 0; the
  full prototype suite was not run this round.

**Acceptance:** both wallets hold faucet coins; a plain payment
confirms on Signet; the operator can inspect any transaction through
the public API.

### WP2 — Vault terms and CET generation

**Status: vault crate done 2026-12-10, CET builder done 2026-12-11
(`prototype/sfd-vault`, 36 Rust tests, clippy + fmt clean).** `VaultTerms` in integer satoshis
(currency-tagged vault id, so a SATUSD vault and a SATEUR vault can
never collide) and the 301-CET payout grid for both prototype vaults
reproduce every section 3.3 settlement row within 1 satoshi of
`simulate.py` (SATUSD: 123,457 / 98,765 at −10%, 101,010 / 121,212 at
+10%, 222,222 / 0 at the −50% floor, 55,556 / 166,666 at the +100%
cap; SATEUR: 133,333 / 106,667, 109,091 / 130,909, 240,000 / 0,
60,000 / 180,000). MuSig2 key aggregation is order-independent and
rejects empty key sets (same two findings as the Satoshi Mirror
prototype). The manual-roll top-up is computed in the crate:
102,857 sats on the SATEUR vault at −30% (exactly the `simulate.py`
float 0.00102857 BTC — the new side is the floor collateral
171,428 sats, not the user's round-half-up share 171,429; an
earlier crate version used the share and returned 102,858, funding
the reopened vault 1 sat over its terms) and 95,238 sats on the
SATUSD vault. The nearest-CET grid error reproduces the whitepaper
§5.5 worst case (0.50% at the floor) from the Rust side for both
vaults. One cent-rounding note: the integer SATEUR P0 is 8,333,333
euro-cents (nearest cent to 83,333.333...), so the cross implied by
the two integer P0s is 1.08000004, not exactly 1.08 — a 4e-8
artefact, far inside the 0.5% cross tolerance of WP6.

The library evaluation is done and shared with the SATD run (same
toolchain, same Taproot spec shape — see
`~/workspace/satoshi-dollar/prototype/RUST_DLC_EVALUATION.md`):
`rust-dlc` 0.8 does not build end to end here and its CET machinery
is ECDSA, not Schnorr, so it is not a go. No library choice is made.
The Schnorr adaptor prototype is done 2026-12-10
(`sfd-vault/src/adaptor.rs`, 7 tests, same code shape as the SATD
run's `satd-vault/src/adaptor.rs`): both parties adaptor-sign the
+10% CET of each vault under the MuSig2 aggregate key, encrypted
under the oracle adaptor point; the adaptor signature verifies,
adapting with the oracle secret yields a valid BIP-340 Schnorr
signature, and the pair reveals the oracle secret. The SATUSD
signature does not verify against the SATEUR message (same step,
different vault id — the currency tag is in the hash), and a
one-satoshi payout move breaks the message. The hand-rolled CET
builder is done 2026-12-11 (`sfd-vault/src/tx.rs`, 12 tests, same
code shape as the SATD run's `satd-vault/src/tx.rs`): the funding
output and the CET transactions are built on `rust-bitcoin`, the
BIP-341 Taproot sighash is computed two ways (the `bitcoin` crate's
`SighashCache` and a hand-built preimage, agreeing exactly) and
pinned against the BIP 341 wallet test vector, and both parties
adaptor-sign that sighash under the Taproot-tweaked aggregate key —
adapting with the oracle secret yields a valid key-path witness for
the CET. The tweak is computed three ways (manual, `bitcoin` crate,
`musig2`) and all three agree on the MuSig2 aggregate of both
vaults. The CET size is now measured, not estimated: 137 vB unsigned
/ 154 vB signed for both vaults (1 key-path input, 2 P2TR outputs).
One fixture fix along the way: the `HP_PK` test constant was not a
curve point (its x-coordinate was a quadratic non-residue — the same
bad fixture the SATD run found on 2026-12-10), corrected to the real
2G and pinned by a regression test deriving both test keys from
secrets 1 and 2. Next is WP3 (oracle service).

Prototype vaults (design rates from WHITEPAPER.md §3.3):

| Vault | Mint | P0 | Per side | Total locked |
|---|---|---|---|---|
| SATUSD | US$ 100 | BTC/USD 90,000 | 0.00111111 BTC | 0.00222222 BTC |
| SATEUR | €100 | BTC/EUR 83,333.33 | 0.00120000 BTC | 0.00240000 BTC |

Settlement rows (verified in `simulate.py`, same percentages as §3.3):

| BTC move | User gets | HP gets | HP return |
|---|---|---|---|
| −10% | mint (US$ 100 / €100) | 80% of mint | −20.0% |
| +10% | mint | 120% of mint | +20.0% |
| −50% | mint (whole vault) | 0 | −100.0% |
| +100% | mint | 300% of mint | +200.0% |

CET grid: 0.5% steps over the DLC range [0.5x, 2.0x] P0 — 301
outcomes per vault, same grid as SATD. The quantization bound is
verified for SFD's two vaults in the crate: 0.50% worst at the floor
step, 0.25% at the peg, 0.125% at the cap, mean absolute error 0.116%
(SATD PHASE1_PLAN / WHITEPAPER §5.5) — do not quote the old "at most
0.25%" claim, which was wrong.

Before building on a DLC library, evaluate it against the §3.3
vectors: the library must reproduce every settlement row above
within 1 satoshi, or WP2 grows (own CET code). This is the first test
in WP2 because a library that cannot reproduce the vectors invalidates
everything downstream.

**Acceptance:** CET tables for both vaults generated and checked
against `simulate.py` rows within 1 satoshi; library evaluation
recorded with a go/no-go.

### WP3 — Single-oracle attestation service

**Status: built 2026-12-11 (`prototype/oracle/`, Python stdlib only,
23 offline tests; first live round signed and verified the same
day).** BTC/USD is the 1-hour TWAP of per-minute medians
(venue B/venue C/venue D candles; venue A spot attempted and
region-blocked HTTP 451, 3-of-4 rule). EUR/USD is the median of the
ECB daily reference rate and two live commercial feeds (venue C,
venue D), 0.5% discard, ECB leg required. BTC/EUR is derived
(BTC/USD / EUR/USD, §3.4); the direct BTC/EUR spot median is the
independent cross-check — spot-implied EUR/USD vs attested EUR/USD
divergence over 0.5% halts the round unsigned. First live round
2026-12-11 12:08 UTC: BTC/USD TWAP US$ 46,874.73, EUR/USD 1.082300
(ECB 1.0855 dated 2026-12-10, 0.30% from the median, kept), derived
BTC/EUR €43,310.29, cross divergence 0.11 bps, signature verifies.
Honest limitation: the ECB leg is a daily reference, so the EUR/USD
leg is a spot median anchored by it, not a 1-hour TWAP; an intraday
FX TWAP needs a commercial feed (Phase 2 procurement, not decided
here). Reference-rate aggregators (an ECB-rate aggregator, another reference-rate aggregator) were
probed and excluded as non-independent of the ECB leg. Oracle test
key outside the repo (`~/.config/sfd-oracle/`, mode 0600); public key
in `prototype/oracle/RUNBOOK.md`. Verifier hardening 2026-12-12
(4 more oracle tests, 1 WP4 integration test): `verify_round`
claimed to check signing time but never did, and accepted a TWAP
window of any length -- a validly signed 60-second window (a spot
price) or 24-hour window (a stale average) verified, `signed_at`
could be 0 or a week in the future (the ledger uses it as the
round identity and as a roll's creation time), the same venue
listed three times met the three-source minimum, and a negative
cross divergence passed the halt threshold. The verifier now pins
the window to exactly 3,600 s, requires `twap_end <= signed_at
<= now`, counts distinct known venues per leg, and requires
divergence in [0, 50] bps; the producer halts on a non-hour
window instead of signing it. Next is WP4 (CLI + ledger).
The DLC announcement/attestation half landed 2026-12-13
(`prototype/oracle/dlc.py`, 7 offline tests): a signed announcement
per vault settlement event (oracle key + fresh nonce point, even-y
compressed form, grid descriptor) and the per-outcome reveal
`s_m = k + e_m*x` that completes exactly the attested CET. Two
constraints are enforced, not just documented: one reveal per nonce
ever, via a used-nonce registry that burns the nonce before the
reveal (two reveals under one nonce recover the oracle key --
measured in the tests -- and because the outcome message binds the
vault id, SATUSD and SATEUR must be announced under different
nonces or settling both leaks the key); and even-y keys, because
the x-only Python oracle parity-normalizes its secrets while the
Rust pre-signing uses compressed-key parity, so `presign_all_cets`
now refuses odd-y oracle/nonce keys at setup. The cross-language
pinned vector (prototype SATUSD, step 120) caught a real bug: the
Rust challenge used `Scalar::reduce_from`, which in the `secp`
crate is `(hash mod (n-1)) + 1`, not the BIP 340 `hash mod n` --
every outcome point was shifted by exactly `P` versus a standard
DLC oracle's reveal, internally consistent and silently
incompatible. Fixed to `MaybeScalar::reduce_from`; Python and Rust
now agree byte-for-byte on message, outcome point and revealed
secret. Recorded prototype limit: the vault-specific outcome
message means the oracle learns which vault it attests for; a
discreet price-outcome attestation (digit decomposition) is Phase
2 design work. Durable nonce burn landed 2026-12-14 (1 more oracle test, 37 total): the burn wrote through a predictable `<registry>.tmp` with no lock and no fsync, so a planted symlink there was followed (target overwritten, registry left as a symlink to it), two concurrent attestations could both read the empty book and both reveal under one nonce, and a power loss after the rename could resurrect the pre-burn book -- each a second reveal recovering the oracle key, reproduced before the fix. Load-check-write now runs under an exclusive flock on the registry directory, the new book goes to an exclusive 0600 temp file there, is fsynced, renamed over the registry, and the directory is fsynced; a registry that is itself a symlink refuses outright. Attestation recovery landed 2026-12-14 (1 more oracle test, 38 total): the burn recorded only event/vault/message and a second `attest()` -- even for the same outcome -- refused, so a crash or lost output after the burn, with the nonce secret destroyed as the runbook requires, stranded the vault on its refund timelock although the oracle had attested (reproduced). The burn now records the outcome and the attestation secret (public once revealed; never the oracle/nonce secret) before the reveal leaves the process, re-issuing the same outcome returns the identical recorded attestation, and `recover_attestation` re-releases it with no secret needed, re-verified against the announcement; a substituted recorded secret, an outcome whose message does not recompute, a legacy burn, and any different outcome all refuse. Exclusive key/evidence writes landed 2026-12-14 (1 more oracle test, 39 total): `keygen` checked `exists()` then wrote the secret with `write_text`, so a dangling symlink at the key path read as absent and the secret was written through the link, the file sat at the umask mode until a later chmod, and a second keygen could replace the key whose public half was just printed for pinning; run evidence overwrote on a same-second rerun (all reproduced). Creation is now the check (`O_EXCL|O_NOFOLLOW`, mode 0600 from the first byte, file and directory fsynced), evidence takes the next free suffix instead of overwriting or following a planted link, and loading the secret refuses a symlinked or group/other-accessible key file.

- The oracle publishes two prices per round: BTC/USD (direct — median
  of the exchange set in §5: venue A, venue B, venue C, venue D) and
  EUR/USD (cross — ECB euro reference rate + median of two
  commercial FX feeds, 0.5% outlier rejection per §5).
- Settlement and roll prices use the **1-hour TWAP** (§5, §8).
- The oracle signs the outcome message for the CET that matches the
  settlement price (standard DLC attestation: the oracle never holds
  funds; the contract enforces the payout). One operator key for the
  prototype — this is the deliberate Phase 1 simplification, replaced
  by 5-of-7 FROST in Phase 2. The key is a fresh testnet key; its
  public key is recorded in the runbook, its private key never is.
- The oracle's EUR/USD and the vaults' implied cross are compared in
  WP6; a divergence beyond 0.5% halts settlement for that round and
  is recorded, not overridden.

**Acceptance:** the service produces a signed attestation for a
stated price; the signature verifies against the recorded public key;
the attested price matches an independent check (exchange median for
BTC/USD, ECB reference for EUR/USD) within 0.5%.

### WP4 — CLI lifecycle driver and local ledger

**Status: first slice built 2026-12-11 (`prototype/cli.py` +
`prototype/lifecycle.py`, 10 offline tests, dry-run only).** The
append-only JSONL ledger is hash-chained (tampering is detected on
load) and reconstructs every vault state by replay; the integer
math mirrors the Rust crate exactly (floor collateral, round-half-up
settlement, nearest-CET payout with the grid deviation recorded).
`mint` / `status` / `settle` / `roll` run from the CLI; settle and
roll are accepted only against a signed oracle round that passes
`oracle.verify_round`, a price outside the CET range is refused, a
second close is refused, and the roll records the HP top-up before
any signing (102,857 sats on the prototype SATEUR vault at −30%,
the WP6 figure, with the 1-sat user excess recorded, not dropped).
Verified end to end against the first live attestation
(2026-12-11: SATEUR dry-run settle at derived BTC/EUR €43,310.29,
CET step 4, grid deviation −123 sats). Honest scope: this slice
builds no transaction, signs nothing, and broadcasts nothing —
`--broadcast` is refused explicitly, entries record
`mode: dry-run` and null transaction ids. The read-only chain view
landed 2026-12-11 (`prototype/chainview.py`, 9 offline tests,
`cli.py chain-status`): confirmed/mempool balances for both wallets
from explorer A with explorer B fallback (source recorded,
malformed payloads and total outage fail closed, mempool funds never
count toward readiness), judged against the 241,111-sat per-wallet
funding need; exit 0 only when both wallets are ready, 3 when not.
First live run 2026-12-11: 0 confirmed sats in both wallets,
shortfall 241,111 sats each — the faucet blocker is unchanged, and
is now machine-checkable instead of hand-copied. Second slice built
2026-12-12 (7 more offline tests, 26 WP4 total): mint is bound to
the oracle the same way settle/roll are -- with an attestation,
P0 must equal the attested price exactly, and an operator-asserted
fixture P0 is labelled `operator-asserted-fixture` in the ledger
(the CLI refuses an unlabelled one); mint/redeem fees (0.10% each,
whitepaper section 4.1) are recorded in satoshis next to every
mint and settlement with the user net after the redeem fee (SATEUR
mint fee 120 sats, SATUSD 111; +10% SATUSD settle gross 101,010,
fee 101, net 100,909) while the CET split stays gross -- who
receives the fee, and whether a roll charges both legs, stay open
Phase 2 decisions, recorded not adopted; a roll up at the +30%
trigger withdraws the HP excess (55,385 sats on the prototype
SATEUR vault); and `cli.py cross-check` pre-builds the WP6
implied-cross arithmetic over the ledger (same-round SATUSD+SATEUR
closes, deviation within the 0.5% bar; mismatched rounds refused)
-- an offline consistency harness, since BTC/EUR is derived, not
the on-chain WP6 acceptance, which remains gated on faucet coins.
Oracle pinning landed 2026-12-12 (4 more tests, 30 WP4 total):
the oracle key is pinned in the ledger (`cli.py pin-oracle`)
before any attested mint/settle/roll, because a per-call
`--oracle-pubkey` pins itself -- any fresh key could sign a fake
price and verification would agree the signer matched the key it
was handed. Unpinned ledgers and non-pinned signers are refused
state-unchanged, re-pinning a different key is refused (rotation
means a new ledger, or the Phase 2 FROST set), the signer is
recorded on every attested entry, and `status` flags legacy
entries with a missing or mismatched signer.
Party-key validation landed 2026-12-12 (1 more WP4 test, 32 total;
1 more Rust test, 36 total): mint checked only that each party
pubkey was 33 bytes, so the same key on both sides (the 2-of-2
collapsing to one party holding both shares, able to spend the
vault alone), garbage bytes, a bad prefix, and an x-coordinate off
the curve all recorded open vaults no MuSig2 aggregate exists for
-- reproduced before the fix. Both layers now refuse them
state-unchanged (`lifecycle.py` checks prefix, x < p, and x^3+7 a
quadratic residue, plus user != HP; `VaultTerms::new` parses both
keys with `secp256k1` and refuses identical keys), and `status`
flags pre-guard/hand-edited mints as `invalid_party_key_vaults`.
Mint-record re-derivation landed 2026-12-13 (2 more WP4 tests, 42
total incl. the 8 preflight tests): the hash chain does not make a
mint record true -- inflating collateral/total 10x and recomputing
the chain replayed cleanly and settlement paid the HP 2,121,210
sats out of a 222,222-sat vault, reproduced before the fix. Every
mint record now re-derives on replay (vault id, collateral, total,
maturity, recorded mint fee; duplicate mints and a `rolled_from`
naming no earlier mint mismatch; legacy entries judged on the
fields they carry), `status` flags `mint_record_mismatch_vaults`,
settle/roll/cross-check refuse a mismatched vault, and replay no
longer crashes on a hand-edited record.
Close-record re-derivation landed 2026-12-13 (2 more WP4 tests,
44 total): the mint guard left the settle/roll record trusted --
rewriting the SATUSD payout to user 222,222 / HP 0 and
recomputing the chain replayed cleanly with no status flag, the
WP6 cross-check still passed, and a second hand-appended close
silently overwrote the first in replay, all reproduced before
the fix. Every close record now re-derives from the mint terms
and the recorded attested price (currency, CET step/price/
payouts, exact split, grid deviation, recorded redeem fee;
signer equal to the oracle key pinned before the close; no
second close, no close of an unminted vault, no settlement txid
claimed in dry-run), and a roll additionally re-derives its new
P0/collateral/top-up/excess figures and must be followed by a
successor mint matching them. `status` flags
`close_record_mismatch_vaults`, cross-check refuses a mismatched
close, and the successor of a mismatched roll cannot close.
Honest limit: the oracle round itself is not stored in the
ledger, so this proves the record is internally the settlement
the terms imply at the recorded price, not that the pinned
oracle attested that price -- that remains the `verify_round`
gate at close time.
Pin-record and mint-provenance re-derivation landed 2026-12-13
(2 more WP4 tests, 46 total): the pin record itself was still
trusted -- `pinned_oracle_pubkey` returned the LAST pin entry, so
a hand-appended second `pin-oracle` silently replaced the trust
root and an attacker's attested mint and settle were accepted
(the settle flagged only afterwards, because the close check read
the first pin), and a fixture mint relabelled
`oracle-attestation` with an invented funding txid replayed
clean, all reproduced before the fix. Now the first pin is the
pin, a second or malformed (non-point) pin flags
`oracle_pin_mismatch_entries` and every transition refuses while
one exists, pinning a non-point key is refused at write time, and
mint provenance re-derives in the exact shapes `mint()` writes
(dry-run, no funding txid, fixture/attested/roll-successor shapes
with signer the pin in force before the mint and `signed_at` not
after creation). Same honest limit as closes: the round is not
stored, so a relabel naming the pin with a pre-creation
`signed_at` is record-internally an attested mint.
Unknown-record and exact-shape re-derivation landed 2026-12-13
(4 more WP4 tests, 50 total): a hand-appended record of a kind no
writer emits (a live-mode "transfer") replayed invisibly, and so
did extra fields on a known kind -- a mint hand-edited to carry
"beneficiary", "live_payout_address", or even "private_key"
(which `append()` refuses but a chain-recomputing hand edit
bypasses), all reproduced before the fix. Unknown kinds flag
`unknown_record_entries`; every known record must now carry
exactly the fields its writer emits (legacy fee fields may be
absent, never extra ones, settlement sub-record included) or it
flags `unaudited_field_entries`; every transition refuses while
either exists, and malformed shapes flag instead of crashing
`status`.
Roll-trigger gate landed 2026-12-13 (2 more WP4 tests, 52
total): why a vault may roll was unchecked -- the whitepaper
rolls every 7 days with an early roll at +-30% from P0
(sections 3.2/9), but `roll()` accepted any attested price at
any time, so a +1% roll one day after minting reopened at a
fresh P0 with a fresh maturity (fee legs recorded, uncharged
while that Phase 2 question is open) and its successor could
be backdated before the attestation, all replaying unflagged,
reproduced before the fix. A roll is now due only at the +-30%
trigger or at/after maturity, the successor cannot predate
the attestation, close re-derivation judges both (a
hand-appended early roll flags
`close_record_mismatch_vaults` and its successor cannot
close), and settle stays anytime as the section 4.1 redeem
exit.
Preflight ledger soundness landed 2026-12-13 (2 more tests, 54
total): `preflight.py` judged the ledger on its hash chain alone,
so a hand-appended live-mode "transfer" (chain recomputed)
replayed cleanly and the WP5 gate called the ledger ok while
every lifecycle transition refused it, reproduced before the
fix. The ledger check now also requires every `status()` flag
empty (mint/close/pin re-derivation, unknown/unaudited records,
party keys, signer-vs-pin) and names the flags when it blocks.
Funding-gate identity landed 2026-12-13 (4 more tests, 58
total): the gate counted addresses, not wallets -- the same
funded address in both roles read ready with half the coins
(one 241,111-sat balance counted twice), an empty or
single-wallet mapping was vacuously ready, and the preflight
trusted the claimed `ready` flag over the figures, all
reproduced before the fix. `funding_status` now requires
exactly the `sfd-user` and `sfd-hp` roles at two distinct,
checksum-valid Signet `tb1` addresses (v0 bech32 / v1 bech32m;
a mainnet address, a typo'd checksum, or a path-shaped string
never reaches the API), a payload whose confirmed spends
exceed confirmed funding is refused as a broken endpoint, and
the preflight re-derives readiness from the per-wallet
confirmed/shortfall figures instead of the flag.
Funding-payload consistency landed 2026-12-13 (3 more tests, 61
total): the figures themselves were not held to being possible --
a payload claiming 241,111 funded sats in zero transactions and
zero funded outputs read ready, the Esplora txo counts could be
missing entirely, the mempool could spend more outputs and sats
than ever funded the address, and the preflight accepted figures
for the same address in both roles or from an invented source,
all reproduced before the fix. `parse_address_stats` now
requires both txo counts, refuses sums without the outputs (or
outputs without the transactions) that carry them, refuses
spends -- confirmed, and confirmed-plus-mempool together --
above the funding that could pay for them, and refuses a
confirmed balance above the total supply; the preflight also
re-derives each role's own WP1 address, the exact funding need,
and a known endpoint source.
Cross-endpoint funding corroboration landed 2026-12-13 (3 more
tests, 64 total): `address_status` returned the first valid
answer, so one endpoint claiming the full 241,111 confirmed sats
green-lit WP5 while the other endpoint -- never asked -- reported
an empty wallet, reproduced before the fix. Every endpoint is now
asked and the verdict is the lowest confirmed balance any of them
reports, with the per-endpoint figures carried in `sources`; the
preflight re-derives that minimum (known endpoints only, `source`
naming an endpoint that reported it), so a disagreeing endpoint
can no longer be hidden behind a higher claimed figure.
Disagreement can only block, never fund. Full-corroboration
gate landed 2026-12-13 (3 more tests, 67 total): silence did
not block -- one endpoint claiming the full need while the
other errored still read ready for both wallets, against the
"never depend on one" mitigation in the risk table, reproduced
before the fix. A lone answer still reports its balance and
shortfall, but readiness now requires every configured
endpoint to answer validly (`corroborated`, with
`endpoint_errors` naming who did not), duplicate endpoint
labels or bases are refused so one endpoint listed twice is
not corroboration, and the preflight re-derives that `sources`
covers every known endpoint.
Strict JSON load landed 2026-12-13 (1 more WP4 test, 68 total;
1 more oracle test, 31 total): every re-derivation above judges
the parsed record, but Python's parser is last-wins on duplicate
object names (RFC 8259 section 4 leaves that behaviour
unpredictable), so a ledger line carrying `"kind": "transfer"`
before the real pin loaded as the pin with no flag, and the
oracle's used-nonce registry carrying the burned book first and
an empty `"used_nonce_pubkeys": {}` second loaded as an empty
registry -- un-burning a nonce, after which a second reveal
recovers the oracle key, both reproduced before the fix. Ledger
lines, CLI attestation files, and the registry now parse
strictly (duplicate names at any depth and the non-JSON
NaN/Infinity constants refused, malformed text a named error,
the writer refuses to emit NaN), and the registry must carry
exactly its writer's shape with canonical lowercase even-y nonce
keys -- an uppercase key would never match the announcement key
`attest` looks up -- and object records; anything else refuses
before any reveal, file untouched.
Strict parsing at every remaining boundary landed 2026-12-13
(1 more WP4 test, 69 total; 2 more oracle tests, 33 total):
the strict load above covered the ledger, CLI attestation
files, and the registry, but the other bytes a verdict is
judged from still parsed last-wins -- an endpoint payload
carrying an empty `"chain_stats"` first and a funded one
second read ready at exactly 241,111 sats (both endpoints
serving the same ambiguous bytes would corroborate it), a
ticker carrying `"last"` twice read whichever price came
second, `{"last": NaN}` parsed to a NaN price that poisoned
the median into a NaN fallback, the ECB parser kept the first
of two USD cubes silently, a key file carrying `"secret_hex"`
twice signed under whichever secret came last, and
`attest verify` verified a duplicated-field file the lifecycle
CLI refuses (all reproduced). Endpoint payloads, exchange
feeds, the oracle key file (exact writer shape, 32-byte
secret), and `attest verify` now parse strictly; the ECB
parser requires exactly one dated cube and one USD cube; and
the canonical signers and attestation writers refuse to emit
NaN. An ambiguous payload is a failed endpoint/source, never
a balance or a price.
Oracle-artifact exact shape and ECB freshness landed
2026-12-13 (2 more oracle tests, 35 total): the round carried
`ecb_reference_date` but nothing judged it, so a validly signed
round anchored to a 2015 reference (or null, or garbage)
verified clean, and so did extra fields, invented discarded
venues, and a venue both kept and discarded; the announcement
likewise accepted extra fields, a missing/non-string
`event_id`, `announced_at` at/after maturity, and uppercase
hex (which `attest` and the used-nonce registry compare
against lowercase, so it verified clean and then broke at use
time) -- all reproduced. Rounds and announcements must now
carry exactly their writer's fields in canonical form, source
books must be consistent (known venues, no duplicates, no
kept/discarded overlap), and the ECB reference date must be a
real date within 7 days of signing (the ECB publishes around
16:00 CET on TARGET working days only; the longest ordinary
gap is Easter, Thursday's rate in force Tuesday morning, 5
days) -- the producer halts on a stale reference instead of
signing it. `attest` also refuses non-integer outcomes instead
of truncating step 120.9 into step 120's reveal.
Durable exclusive append landed 2026-12-14 (3 more WP4 tests,
73 total): every re-derivation above judges entries once they
are in the ledger, but the append itself was a buffered
`open("a")` with no lock and no fsync -- two CLI processes
loaded from the same snapshot both appended the same `seq`
chained to the same `prev_hash`, forking the chain so the
ledger no longer loaded at all, a dangling symlink planted at
the ledger path was followed and the audit trail created at
its target, and a power loss could drop the last entry while
the operator believed it recorded (all reproduced). Append now
runs under an exclusive flock on the ledger directory, re-reads
the on-disk entries and refuses from stale state instead of
forking (reload and retry the transition), writes the line in
one `O_APPEND|O_NOFOLLOW` write (new ledger created 0600, a
symlinked ledger refused at load and at append), and fsyncs
file and directory before claiming the entry in memory. A
crash mid-write can still tear the final line; the strict load
then refuses the whole ledger rather than replaying a partial
history.
Preflight path-shape gate landed 2026-12-14 (1 more WP4 test,
74 total): the WP5 preflight judged the oracle key and the
ledger with `exists()` + `stat()`, which follow links -- a
symlink to a 0600 key file passed while `load_secret` refuses
it with `O_NOFOLLOW`, a FIFO at mode 0600 passed while the
signer would block reading it, and a dangling symlink at the
ledger path read as "absent, fine before first mint" while the
first append refuses it (all reproduced). Both checks now
`lstat` and refuse symlinks and non-regular files, so preflight
mirrors the load/append/sign gates it stands in for and cannot
call WP5 ready on paths those gates will reject.

Corroborated UTXO view landed 2026-12-14 (1 more WP4 test,
75 total): `funding_psbt` takes explicit wallet UTXOs and its
receiving gate says those inputs must come from the party's own
wallet or the corroborated chain view, but the chain view only
read balances -- a ready funding view carried no outpoint, value,
or script to build from, so the operator's only route was copying
outpoints by hand from an explorer (reproduced). `cli.py
chain-utxos` (`chainview.utxo_status`) is that source: every
endpoint is asked for both the address stats and the UTXO set,
the confirmed set must sum and count exactly to that endpoint's
own confirmed balance, all endpoints must agree on the confirmed
set exactly, the scriptPubKey is derived from the address (never
taken from the payload), mempool UTXOs are the intersection of
what endpoints see and never count toward the need, and no
confirmed outpoint may be claimed by both wallets. A lone or
disagreeing answer reports the conservative set but never reads
ready. Live check 2026-12-14: both wallets corroborated at 0
confirmed sats, exit 3 -- the faucet blocker is unchanged.

Corroborated transaction view landed 2026-12-14 (3 more WP4
tests, 78 total): WP5 acceptance must verify every txid through
the public API and, before a CET or refund broadcast, that the
funding output is still unspent (the Rust completed-transaction
gates explicitly do not check that), but no tool read a
transaction at all -- `cli.py chain-tx` was not a command, so
the only route was eyeballing an explorer (reproduced).
`chainview.tx_status` asks every endpoint for the transaction,
its outspends, and the tip height; the answer must name the
txid asked for, inputs must be distinct non-self outpoints, the
fee must re-derive exactly as inputs minus outputs, outspends
must cover exactly the outputs (a mempool spend counts as
spent, a self-spender refuses), and confirmations re-derive as
tip minus block height plus one. Readiness requires every
endpoint to answer and agree on the canonical view exactly, the
transaction confirmed, and any `--require-unspent-vout` output
(0 for a vault funding output) unspent; a lone or disagreeing
answer reports the conservative view, never ready. Live check
2026-12-14: a real Signet transaction at tip 335117 read
corroborated by both endpoints, 1 confirmation, fee 17 sats
re-derived, output 0 unspent, exit 0; both SFD wallets remain
at 0 sats, so the faucet blocker is unchanged.

Script/address consistency and spender chronology landed
2026-12-14 (same 78 WP4 tests, malformed-payload test
extended): `parse_tx` accepted an output whose
`scriptpubkey_address` named sfd-user while its script paid a
different witness program -- the corroborated view could read
"change back to sfd-user" for coins the script sends elsewhere
-- and a spender confirmed at height 999 against a tip of 105
still read ready (both reproduced). A present address must now
re-derive exactly from its script (P2PKH/P2SH base58check,
witness bech32/bech32m; a script with no address form, such as
OP_RETURN, may not carry one), pinned by the classic testnet
P2PKH vector, and per endpoint a confirmed spender requires
the transaction confirmed at or below the spender's height,
itself at or below the tip. Live check 2026-12-14: five real
Signet transactions from the tip block read corroborated by
both endpoints under the new gate; both SFD wallets remain at
0 sats, so the faucet blocker is unchanged.

Expected-output binding landed 2026-12-14 (1 more WP4 test, 79
total): corroboration alone did not say the transaction was the
agreed one -- a confirmed, unspent output 0 paying a different
Taproot program, or 2*C shaved by a sat, read ready, leaving the
operator to eyeball script and value against the vault terms
(reproduced). `tx_status(expected_output=(vout, scriptpubkey,
value_sats))` -- CLI `--expect-vout/--expect-script/
--expect-value-sats`, all three together or refused -- binds one
output to the agreed script and value; a mismatch is corroborated
but never ready, and malformed expectations refuse before any
endpoint is asked.

Exact output-set binding landed 2026-12-14 (1 more WP4 test, 80
total): one bound output was still not the agreed transaction --
a CET whose user payout matched exactly while the HP payout paid
a different program read ready, and a funding transaction whose
change was diverted would too (reproduced).
`tx_status(expected_outputs=[(vout, scriptpubkey, value_sats),
...])` -- CLI `--expect-output VOUT:SCRIPT:VALUE_SATS`, repeated
once per output -- must name every output exactly: same count,
distinct vouts covering all outputs, each script and value
exact, so a diverted second payout or an unnamed extra output
is corroborated but never ready. This is the form WP5 acceptance
uses for CET, refund, roll, and funding-with-change
transactions; the single-output form remains for the funding
output alone, and the two forms may not be combined.

Exact input-set binding landed 2026-12-14 (1 more WP4 test, 81
total): exact outputs still did not say the agreed coins were
spent -- a CET-shaped transaction paying both payouts exactly
while spending an unrelated UTXO instead of the funding
outpoint read ready, and so did one spending the funding
outpoint plus an extra 100,000-sat input burned into the fee
(both reproduced). `tx_status(expected_inputs=[(vin,
prev_txid, prev_vout, scriptpubkey, value_sats), ...])` -- CLI
`--expect-input VIN:PREV_TXID:PREV_VOUT:SCRIPT:VALUE_SATS`,
repeated once per input -- must name every input exactly: same
count, distinct vins and outpoints covering all inputs, each
prevout script and value exact, so a wrong or unnamed extra
input is corroborated but never ready and the fee is pinned by
the agreed inputs minus the agreed outputs. WP5 acceptance
pairs it with the output set: CET/refund name the single
funding outpoint, funding names the agreed wallet UTXOs.

Header binding landed 2026-12-14 (1 more WP4 test, 82 total):
exact inputs and outputs still did not say the agreed timing
held -- a refund-shaped transaction spending the funding
outpoint and paying both sides exactly, but with locktime 0
and a final sequence (`0xffffffff`, which disables nLockTime
entirely) instead of the agreed maturity locktime and
`0xfffffffe`, read ready, an early unwind at par
indistinguishable in the acceptance check from the agreed
refund (reproduced). `tx_status(expected_version=...,
expected_locktime=..., expected_sequences=[...])` -- CLI
`--expect-version`, `--expect-locktime`, and repeatable
`--expect-sequence` (decimal or `0x` hex, once per input in
vin order, complete set) -- binds the header exactly:
version 2, locktime 0 and final sequences for funding/CET/
roll, the maturity locktime with `0xfffffffe` for a refund,
so an early refund or an RBF-signalling funding/CET is
corroborated but never ready. Malformed expectations refuse
before any endpoint is asked.

UTXO chronology landed 2026-12-14 (1 more WP4 test, 83 total):
the corroborated UTXO read never asked for the tip, so a
"confirmed" faucet UTXO at block height 999,999,999 -- a block
no chain has reached -- summed and counted exactly to both
endpoints' stats and read ready, green-lighting WP5 on coins
that cannot exist yet (reproduced). `address_utxos` now asks
every endpoint for its tip height too and fails that endpoint
when a confirmed UTXO sits above it (the same chronology
`tx_status` already required of a spender); the per-endpoint
tips travel in `tip_heights` so confirmations re-derive
instead of trusting, and out-of-range heights/block times
refuse at parse time. Live check 2026-12-14: both endpoints
at tip 335141, both SFD wallets corroborated at 0 sats, exit
3 -- the faucet blocker is unchanged.

Block identity binding landed 2026-12-14 (1 more WP4 test, 84
total): chronology still did not say the blocks were the same
blocks -- one faucet transaction confirmed at two heights (its
two outputs in two different blocks), and two UTXOs at one
height under two different block hashes, both summed and
counted exactly to both endpoints' stats and read ready (both
reproduced). One height is one block and one txid sits in at
most one of them, now bound wherever statuses meet: within a
UTXO set (confirmed here and mempool there refuses too), across
the two wallets (the transaction that paid both sides sits in
one block), and between a transaction and its spenders (a
spender at the transaction's height under a different hash
fails that endpoint); one spender input claimed for two
outputs refuses as well. Live check 2026-12-14: both endpoints
at tip 335144, both SFD wallets corroborated at 0 sats, exit
3 -- the faucet blocker is unchanged.

Block ancestry binding landed 2026-12-14 (1 more WP4 test, 85
total): identity still did not say the block is in the best
chain -- a faucet UTXO "confirmed" in an invented or orphaned
block (plausible height at or below the tip, any hex64 hash)
summed exactly to both endpoints' stats and read ready,
because nobody asked which block the best chain actually has
at that height (reproduced). Every distinct confirmed
(height, hash) -- UTXOs, a transaction, its spenders -- is now
bound to that endpoint's own `/block-height/<height>` answer
(plain text, fetched under the same pinning/cap/deadline as
JSON); a mismatch fails that endpoint, so an orphan or reorg
race can only block. Live check 2026-12-14: both endpoints at
tip 335146 returning the same best-chain hash for that height,
both SFD wallets corroborated at 0 sats, exit 3 -- the faucet
blocker is unchanged.

Contents and inclusion binding landed 2026-12-14 (1 more WP4
test, 86 total): ancestry bound the block hash, but the
transaction itself was pure claim -- an invented txid carrying
the exact agreed inputs, outputs, and header, "confirmed" under
a real best-chain hash, read ready, because the contents were
never hashed and no inclusion proof was checked (reproduced).
`tx_status` now fetches the raw transaction
(`/tx/<txid>/hex`): its stripped serialization must
double-SHA256 to the txid asked for and carry exactly the
version, locktime, inputs, outputs, size, and weight the JSON
payload claims. A confirmed transaction must also carry the
Electrum-format merkle proof (`/tx/<txid>/merkle-proof`)
folding to the merkle root of the block header
(`/block/<hash>/header`), whose double-SHA256 is the claimed
block hash and whose timestamp is the claimed block time.
Prevout scripts/values are not in the raw transaction and stay
endpoint claims unless `expected_inputs` binds them; an
unspent claim is an absence no proof can bind, so corroboration
stands there. Live check 2026-12-14: the coinbase and the last
transaction (position 330 of 331) of Signet block 335148 read
corroborated and ready on both endpoints; both SFD wallets
still corroborated at 0 sats (tip 335149), exit 3 -- the faucet
blocker is unchanged.

Prevout binding landed 2026-12-14 (1 more WP4 test, 87 total):
contents and inclusion bound the transaction, but its prevouts
stayed pure claim -- inflating the prevout by 100,000 sats and
the fee by the same amount re-derived exactly and read ready,
so the booked fee was whatever the endpoints said the spent
coins were worth (reproduced). Every input's claimed prevout
must now be the named output of the previous transaction's raw
contents (`/tx/<prev_txid>/hex` hashing to the prev txid, exact
script and value; `prevouts_bound` counts them), which
consensus already fixes once this transaction's inclusion is
proven. Live check 2026-12-14: the last transaction (position
245 of 246) of Signet block 335151 read corroborated and ready
with its prevout bound on both endpoints; both SFD wallets
still corroborated at 0 sats (tip 335151), exit 3 -- the faucet
blocker is unchanged.

UTXO contents and inclusion binding landed 2026-12-14 (1 more
WP4 test, 88 total): ancestry bound the block hash, but the
UTXO set itself stayed pure claim -- an invented faucet txid
carrying exactly the funding need, "confirmed" under a real
best-chain hash and summing exactly to both endpoints' stats,
read ready, so the funding PSBT would spend a coin no
transaction created (reproduced). Every UTXO, confirmed and
mempool, must now be the named output of its transaction's raw
contents (`/tx/<txid>/hex` hashing to the claimed txid, paying
exactly this address's script exactly the claimed value;
`utxos_bound` counts them), and a confirmed UTXO must also
prove inclusion in its claimed block by merkle proof folding
to that block's header (`utxo_inclusions_bound` counts them).
That a UTXO is still unspent remains an absence no proof can
bind; corroboration and the stats reconciliation stand there.
Live check 2026-12-14: explorer A at tip 335154 reports
both SFD wallets at 0 sats, explorer B timed out, exit 3 --
the faucet blocker is unchanged.

Preflight on the bound UTXO view landed 2026-12-14 (1 more
WP4 test, 89 total): the WP5 preflight still stood on the
balance-only `funding_status`, so address stats both endpoints
invented at exactly the 241,111-sat need over an empty UTXO set
read ready for WP5 while the bound UTXO view refused that same
chain view outright (reproduced). `preflight.py` now judges
funding on `chainview.utxo_status` -- the view the funding PSBT
is built from -- and re-derives confirmed as the sum of the
confirmed UTXOs, every one counted in `utxos_bound` and
`utxo_inclusions_bound`, each wallet at its own address and
script, no outpoint in both wallets, one block identity across
both, and no confirmed UTXO above any answering endpoint's
tip. Live check 2026-12-14: preflight reports both SFD wallets
at 0 sats with 0 bound UTXOs (explorer A tip 335157,
explorer B did not answer), exit 3 -- the faucet blocker is
unchanged.

Spender contents and inclusion binding landed 2026-12-14 (1 more
WP4 test, 90 total): prevouts were bound, but the spender claim
stayed pure claim in the other direction -- an invented spender
txid against the funding output read corroborated on both
endpoints, so "spent by this txid" could name a transaction
that spends nothing at all (reproduced). Every claimed spender
must now spend exactly the outpoint it is claimed against in
its own raw contents (`/tx/<spender>/hex` hashing to the
spender txid, the named input naming this txid:vout;
`spenders_bound` counts them), and a confirmed spender must
also prove inclusion in its claimed block by merkle proof
folding to that block's header. That an output is unspent
remains an absence no proof can bind; corroboration stands
there. Live check 2026-12-14: a Signet transaction in block
335160 with a spent output bound its spender on
explorer A (tip 335162); explorer B timed out on every
read, so the view reported uncorroborated rather than ready --
fail-closed on a lone endpoint. Both SFD wallets still report
0 sats -- the faucet blocker is unchanged.

UTXO unspent binding landed 2026-12-14 (1 more WP4 test, 91
total): contents and inclusion bound the coin, but nothing
asked whether it is still there -- a confirmed UTXO carrying
exactly the funding need read ready while the same endpoints'
own `/tx/<txid>/outspends` said a mempool transaction already
spends it, so a stale UTXO index would green-light a funding
PSBT built on a coin already gone (reproduced). Every listed
UTXO, confirmed and mempool, must now read unspent in its
transaction's outspends on that endpoint (`utxos_unspent_bound`
counts them, and the WP5 preflight re-derives the count);
a spent answer contradicts the UTXO list and fails that
endpoint. Unspent remains an absence no proof can bind -- this
binds each endpoint to itself, and corroboration stands on the
rest. Live check 2026-12-14: explorer A at tip 335164
reports both SFD wallets at 0 sats with 0 bound UTXOs,
explorer B timed out, exit 3 -- the faucet blocker is
unchanged.

Coinbase maturity binding landed 2026-12-14 (1 more WP4 test,
92 total): contents, inclusion, and unspent bound the coin, but
nothing asked whether it can move yet -- a coinbase UTXO
carrying exactly the funding need, 51 confirmations deep, read
ready while consensus rejects spending a coinbase output until
the spending block sits 100 heights above its creation block
(`bad-txns-premature-spend-of-coinbase`), so the funding PSBT
would be built on a coin no node accepts yet (reproduced).
Every listed UTXO must now be spendable at that endpoint's own
tip: a confirmed coinbase output needs `COINBASE_MATURITY`
(100) confirmations, a coinbase-shaped mempool UTXO refuses
outright, and ordinary faucet coins are unaffected
(`utxos_mature_bound` counts them, and the WP5 preflight
re-derives the count). Live check 2026-12-14: explorer A
at tip 335165/335166 reports both SFD wallets at 0 sats with 0
bound UTXOs, explorer B timed out, exit 3 -- the faucet
blocker is unchanged.

Locktime finality binding landed 2026-12-14 (1 more WP4 test,
93 total): header binding pinned the agreed locktime, but
nobody judged the claimed block against it -- a refund-shaped
transaction (maturity locktime, sequence `0xfffffffe`, exact
header expectations) "confirmed" a hundred blocks before its
locktime height read ready, a confirmation consensus never
produces (`IsFinalTx` mines no non-final transaction, and a
height locktime is the last invalid height). Every confirmed
transaction the chain view binds -- the transaction itself, a
claimed spender, a listed UTXO's transaction -- must now be
final in its claimed block: a height locktime below the block
height, a timestamp locktime below the claimed block time
(the median time past it must sit below sits below the header
timestamp). Locktime 0 and all-`SEQUENCE_FINAL` inputs are
unaffected, a mempool transaction is not judged, and
`utxos_final_bound` counts the UTXO side for the WP5 preflight
to re-derive. Live check 2026-12-14: explorer A at tip
335169 reports both SFD wallets at 0 sats with 0 bound UTXOs,
explorer B timed out, exit 3 -- the faucet blocker is
unchanged.

Raw-transaction validity binding landed 2026-12-14 (1 more WP4
test, 94 total): finality judged the claimed block, but the
raw-only paths never judged the transaction itself -- a listed
UTXO's transaction spending one prevout twice, a coinbase input
beside an ordinary one, a coinbase with an empty scriptSig, and
outputs totalling more than the whole supply (the wallet's
241,111 sats beside a second output of `MAX_MONEY`) all read
ready at exactly the funding need. `parse_raw_tx` now applies
the context-free consensus rules (`CheckTransaction`) to every
raw transaction the chain view binds -- a UTXO's, a claimed
spender's, a prevout's, and the transaction itself: no duplicate
inputs (`bad-txns-inputs-duplicate`), a null prevout only as the
sole coinbase input (`bad-txns-prevout-null`) with a 2..100-byte
scriptSig (`bad-cb-length`), and outputs totalling at most
`MAX_MONEY` (`bad-txns-txouttotal-toolarge`). The coinbase test
fixtures now carry a real height-bearing scriptSig instead of
the empty one consensus would reject. Live check 2026-12-14:
explorer A at tip 335170 reports both SFD wallets at 0
sats with 0 bound UTXOs, explorer B timed out, exit 3 -- the
faucet blocker is unchanged.

Serialization and size binding landed 2026-12-14 (1 more WP4
test, 95 total): validity judged the transaction's contents,
but not its serialization or its size -- counts and lengths
written in a wider CompactSize form than they need (input
count 1 as `fd0100`, output count 1 as `fe01000000`, a script
length in the 9-byte form, non-canonical witness counts and
item lengths), a stripped transaction over 1,000,000 bytes
(sixty 20,000-byte output scripts), and a segwit transaction
heavier than a whole block (a 900,000-byte scriptSig plus a
1,500,000-byte witness item) all parsed and could read ready.
Bitcoin Core's `ReadCompactSize` rejects every non-canonical
encoding at deserialization, `CheckTransaction` rejects a
stripped size whose quadruple exceeds `MAX_BLOCK_WEIGHT`
(`bad-txns-oversize`), and no block contains a transaction
heavier than `MAX_BLOCK_WEIGHT` itself; `parse_raw_tx` now
enforces all three on every raw transaction it binds, with
the canonical floors and the exact 1,000,000-byte /
4,000,000-weight boundary still accepted. Live check
2026-12-14: explorer A at tip 335171 reports both SFD
wallets at 0 sats with 0 bound UTXOs, explorer B timed
out, exit 3 -- the faucet blocker is unchanged.

Coinbase height binding landed 2026-12-14 (1 more WP4 test,
96 total): validity judged the transaction, but not which
block a coinbase belongs to -- since BIP 34, enforced on
Signet from the block after genesis, the coinbase scriptSig
must open with the minimally encoded push of its own height
(`OP_1..OP_16` at heights 1..16), yet a coinbase committing
335,000 claimed confirmed at 335,200, mature with contents
and inclusion bound, read ready at exactly the funding need.
Every confirmed coinbase the chain view binds -- a listed
UTXO's transaction and the transaction itself -- must now
commit exactly its claimed height (`bad-cb-height`); the
genesis block is exempt, a prevout's coinbase is not judged
(its height is not fetched), and a spender cannot be a
coinbase at all. Live check 2026-12-14: explorer A at
tip 335176 reports both SFD wallets at 0 sats with 0 bound
UTXOs, explorer B timed out, exit 3 -- the faucet
blocker is unchanged.

Value conservation binding landed 2026-12-14 (1 more WP4
test, 97 total): contents, inclusion, unspent, maturity,
finality, and coinbase height bound the coin, but the
raw-only paths never asked what the transaction spent -- a
listed UTXO's transaction paying exactly the funding need
from an invented prevout whose value was never fetched read
ready, and a claimed spender paying out more than the
funding output is worth read corroborated, although
consensus creates no money inside a transaction. Every
non-coinbase transaction the chain view binds raw -- a
listed UTXO's and a claimed spender's (the transaction
itself already re-derives its fee from bound prevouts) --
must now name only outputs that exist in its previous
transactions' raw contents, with input total at most
`MAX_MONEY` (`bad-txns-inputvalues-outofrange`) and at
least its output total (`bad-txns-in-belowout`); a coinbase
is exempt (subsidy plus block fees are not fetched), and
`utxos_value_bound` counts the UTXO side for the WP5
preflight to re-derive. Live check 2026-12-14:
explorer A at tip 335178 reports both SFD wallets at
0 sats with 0 bound UTXOs, explorer B timed out, exit 3
-- the faucet blocker is unchanged.

Spend-shape binding landed 2026-12-14 (1 more WP4 test, 98
total): value conservation bound what a transaction spends,
but not how -- a listed UTXO's transaction spending a
P2WPKH prevout in legacy serialization with no witness at
all, and the transaction itself spending one under a
one-item witness, both read ready, although scriptSig and
witness are judged against the prevout script by consensus.
Every input whose prevout script the chain view binds --
the transaction's own, a listed UTXO transaction's, a
claimed spender's -- must now carry the BIP 141/341 shape
that script demands: a native witness program an exactly
empty scriptSig and its version's witness (v0 20-byte:
exactly two items of at most 520 bytes; v0 32-byte: a
witnessScript of at most 10,000 bytes under stack items of
at most 520; v0 other lengths fail outright; v1 32-byte
Taproot: a non-empty witness), a P2SH prevout whose
scriptSig is a single push of a witness program the nested
form of the same rules, and every other prevout an empty
witness field; a coinbase carrying witness serialization
must carry exactly the single 32-byte witness reserved
value. Signature validity is not judged -- shape is
necessary, not sufficient, and inclusion is what places the
transaction in a block -- and `utxos_spend_shape_bound`
counts the UTXO side for the WP5 preflight to re-derive.
Live check 2026-12-14: explorer A at tip 335181
reports both SFD wallets at 0 sats with 0 bound UTXOs,
explorer B timed out, exit 3 -- the faucet blocker is
unchanged.

Taproot witness-shape binding landed 2026-12-14 (spend-shape
test extended, 98 WP4 total): the Taproot shape was the
weakest of the spend shapes -- any non-empty witness passed,
so a claimed spender of the funding output under a one-byte
witness, a 63-byte "signature", or a two-item stack whose
control block is ten bytes read corroborated, although
BIP 341 defines the stack exactly. The native v1 32-byte
stack is now judged in full shape: an annex (at least two
items, the last opening 0x50) is set aside first; one
remaining item is the key path and must be a 64-byte
signature or a 65-byte one whose sighash byte is a defined
non-default type; two or more remaining items are the
script path and the last must be a control block of
33 + 32m bytes with m at most 128. The same check also
refused a P2SH-wrapped v1 program spent with an empty
witness, which BIP 341 leaves unencumbered (only the native
form carries the rules) -- an over-refusal, now corrected.
Signature and control-block commitment validity are still
not judged. Live check 2026-12-14: both endpoints
corroborated tip 335183, both SFD wallets at 0 sats with
0 bound UTXOs, exit 3 -- the faucet blocker is unchanged.

Witness/redeem hash binding landed 2026-12-14 (spend-shape
test extended, 98 WP4 total): shape did not bind the witness
contents to the program they spend -- a P2WPKH prevout spent
under a public key whose HASH160 is not the program, a
P2WSH prevout whose witnessScript does not SHA256 to the
program, and a P2SH prevout whose redeemScript does not
HASH160 to the script hash (or whose scriptSig is not
push-only at all) all read ready, although BIP 16/141 make
those hashes the whole commitment. The v0 witness contents
are now hash-bound to the program, nested forms included,
and a P2SH prevout requires a push-only scriptSig whose
last item HASH160s to the script hash -- exactly one push
when that redeemScript is itself a witness program.
Signature validity and the Taproot control-block commitment
are still not judged. Live check 2026-12-14: both endpoints
corroborated tip 335188, both SFD wallets at 0 sats with
0 bound UTXOs, exit 3 -- the faucet blocker is unchanged.

Script/element size binding landed 2026-12-14 (spend-shape
and oversize tests extended, 98 WP4 total): hash binding
did not judge the sizes consensus caps -- a P2SH prevout
spent revealing a 600-byte redeemScript whose HASH160 is
exactly the script hash, a P2PKH prevout spent under a
scriptSig pushing 600 bytes, and a Taproot script-path
spend whose initial stack carries a 600-byte item all read
ready, although no stack element may exceed 520 bytes
(`SCRIPT_ERR_PUSH_SIZE`, which is also why a redeemScript,
pushed as one element, caps at 520) and a scriptSig or
legacy scriptPubKey over 10,000 bytes fails before it
executes (`SCRIPT_ERR_SCRIPT_SIZE`). Every bound spend is
now judged against both caps, a truncated scriptSig push
refuses, and the Taproot initial-stack cap applies only
to a tapscript leaf (0xc0) carrying no OP_SUCCESSx opcode,
since BIP 342 lets OP_SUCCESSx succeed before the size
check and other leaf versions are unencumbered. Output
scripts are not judged: creating one over 10,000 bytes is
consensus-valid, only spending it fails. Live check
2026-12-14: both endpoints corroborated tip 335194, both
SFD wallets at 0 sats with 0 bound UTXOs, exit 3 -- the
faucet blocker is unchanged.

Executed-script binding landed 2026-12-14 (spend-shape
test extended, 98 WP4 total): size binding judged only the
containers, not the scripts consensus executes -- a prevout
scriptPubKey pushing 600 bytes (or carrying a truncated
push, or 202 non-push operations), a scriptSig of 202
OP_NOPs, a P2WSH witnessScript pushing 600 bytes, and a
tapscript pushing 600 bytes all read ready, although
EvalScript refuses a truncated push
(`SCRIPT_ERR_BAD_OPCODE`) and a push over 520 bytes
(`SCRIPT_ERR_PUSH_SIZE`) in every script it runs --
scriptSig, scriptPubKey, redeemScript, witnessScript,
tapscript -- executed branch or not, and caps a
legacy/SegWit-v0 script at 201 non-push operations
(`SCRIPT_ERR_OP_COUNT`). Every executed script of a bound
spend is now judged on exactly those terms; tapscript
carries no op cap, and an OP_SUCCESSx opcode anywhere in
it succeeds before all of these checks (a truncated push
before that opcode still refuses, one after it does not),
as do other leaf versions. Live check 2026-12-14: both
endpoints corroborated tip 335196, both SFD wallets at
0 sats with 0 bound UTXOs, exit 3 -- the faucet blocker is
unchanged.

Never-executable-script binding landed 2026-12-14
(spend-shape test extended, 98 WP4 total): executed-script
binding judged only sizes, not whether the script can
execute at all -- a scriptSig carrying OP_CAT, a prevout
scriptPubKey carrying a lone OP_ENDIF or a top-level
OP_RETURN/OP_RESERVED, and a witnessScript carrying
OP_VERIF all read ready. EvalScript refuses the fifteen
disabled opcodes (`SCRIPT_ERR_DISABLED_OPCODE`) and
OP_VERIF/OP_VERNOTIF (`SCRIPT_ERR_BAD_OPCODE`) before it
asks whether the branch executes, refuses an
OP_ELSE/OP_ENDIF with no open conditional and a
conditional left open at the end
(`SCRIPT_ERR_UNBALANCED_CONDITIONAL`), and fails a
top-level -- therefore certainly executed -- OP_RETURN or
reserved word; in tapscript the disabled and reserved
opcodes are OP_SUCCESSx and succeed first, while
OP_VERIF/OP_VERNOTIF, unbalanced conditionals, and a
top-level OP_CHECKMULTISIG(VERIFY) (disabled there by
BIP 342) still refuse. The same opcode inside a
conditional branch is not judged, since whether that
branch executes is the stack's business. Live check
2026-12-14: both endpoints corroborated tip 335201, both
SFD wallets still at 0 sats, exit 3 -- faucet coins have
been received at a separate address and their
distribution into the WP5 wallets is still pending.

Stack-size binding landed 2026-12-14 (spend-shape test
extended, 98 WP4 total): never-executable binding still did
not count the stack -- a legacy prevout spent under a
scriptSig of 1,001 OP_0 pushes, a P2SH prevout under 1,001
pushes ending in its redeemScript, a Taproot script-path
spend carrying 1,001 initial stack items, and a P2WSH spend
whose 1,000 initial items sit under a push-only
witnessScript all read ready. EvalScript refuses a stack
plus altstack over 1,000 elements after every opcode
(`SCRIPT_ERR_STACK_SIZE`), and BIP 342 extends that cap to
the tapscript initial stack itself (OP_SUCCESSx still
succeeding before it, other leaf versions unencumbered).
Every bound spend is now judged where the count is certain
without executing: a push-opcodes-only scriptSig,
redeemScript, scriptPubKey, witnessScript, or tapscript
whose pushes carry its known initial stack over 1,000, a
P2SH scriptSig of over 1,000 pushes, and a tapscript
initial stack over 1,000 items; a script carrying any
other opcode is not counted, since what it drops is
execution's business. The exactly-10,000-byte scriptSig and
scriptPubKey fixtures now reach that size in 22 pushes,
since 10,000 OP_0 pushes cross the stack cap. Live check
2026-12-14: explorer A reported tip 335206 with both
SFD wallets still at 0 sats (explorer B timed out on
this read), exit 3 -- distribution of the faucet coins into
the WP5 wallets is still pending.

Final-stack binding landed 2026-12-14 (spend-shape test
extended, 98 WP4 total): stack-size binding still did not
judge the stack a spend ends with -- a legacy prevout whose
scriptPubKey is OP_0, an empty scriptPubKey under an empty
scriptSig, a P2WSH spend whose empty witnessScript sits
over two initial items (or whose OP_1 witnessScript sits
over one), a Taproot script-path spend whose tapscript
OP_1 sits over one initial item, and a future-version
witness program of all zero bytes all read ready.
Consensus ends every spend on a true top item
(`SCRIPT_ERR_EVAL_FALSE`, negative zero reading false),
BIP 141/342 require SegWit-v0 and tapscript execution to
leave exactly one true item (`SCRIPT_ERR_CLEANSTACK`), and
BIP 141 fails every witness program whose CastToBool value
is zero. Every bound spend is now judged where the final
stack is certain without executing: a push-opcodes-only
scriptSig, scriptPubKey, redeemScript, witnessScript, or
tapscript over its known initial stack, and the witness
program's own CastToBool value; a script carrying any
other opcode is not judged, an OP_SUCCESSx tapscript and a
non-tapscript leaf stay unencumbered, and a legacy spend
may leave extra items under a true top. Fixtures that only
passed through the gap (an OP_1 witnessScript over one
item, a 10,000-byte scriptPubKey ending in OP_0 pushes, a
520-byte tapscript initial item under OP_1, 998 P2WSH
items under a push-only witnessScript) now end on exactly
one true item or refuse under cleanstack. Live check
2026-12-14: explorer A reported tip 335208 with both
SFD wallets still at 0 sats (explorer B timed out on
this read), exit 3 -- distribution of the faucet coins into
the WP5 wallets is still pending.

Deterministic-execution binding landed 2026-12-14
(spend-shape test extended, 98 WP4 total): final-stack
binding judged only push-opcodes-only scripts, so a
legacy OP_DROP scriptPubKey over an empty stack, OP_0
OP_VERIFY OP_1, OP_1 OP_2 OP_EQUALVERIFY OP_1, an
OP_SWAP over one item, and a P2WSH OP_DROP witnessScript
over no initial item all read ready. Pushes, stack and
altstack operations, OP_DEPTH, OP_SIZE, OP_EQUAL,
OP_VERIFY, and OP_EQUALVERIFY are certain over a known
initial stack, so every bound spend now simulates them
outright: an operation on a stack too short for it
(`SCRIPT_ERR_INVALID_STACK_OPERATION`, the altstack's
own error), OP_VERIFY on a false top
(`SCRIPT_ERR_VERIFY`), OP_EQUALVERIFY on unequal items
(`SCRIPT_ERR_EQUALVERIFY`), an OP_PICK/OP_ROLL index
outside the stack or over 4 bytes, a stack over the
1,000-element cap mid-script, and the certain final
stack all refuse; any other opcode -- a conditional, a
signature operation -- ends the judgement, and a
deterministic script that succeeds reads ready. Fixtures
that only passed through the gap (P2PKH prevouts spent
under empty scriptSigs, 201-OP_NOP scripts ending on an
empty or false stack, 1,000 OP_0 pushes under a P2PKH
OP_DUP) now carry the pushes or ending a real spend
carries. Live check 2026-12-14: explorer A
reported tip 335211 and both WP5 wallets now hold
241,111 confirmed sats each, exactly the funding need
-- the faucet distribution has landed; explorer B
timed out on this read, so the funding view is not yet
corroborated by the second endpoint.

Transient-fetch retry landed 2026-12-14 (1 more WP4 test,
99 total): a transient transport failure is not a
disagreement, but one timed-out read failed the whole
endpoint, so with both wallets funded at exactly the
need, corroboration -- and WP5 -- waited on explorer B
answering first try from a VM where it is intermittently
unreachable (reproduced). Each chain-view read now
retries up to three attempts on transient failures only
(timeout, connection reset, HTTP 429/5xx, short backoff);
a redirect, another 4xx, an oversized or slow-drip body,
and a wrong final URL are answers and never retry, every
attempt stays pinned, capped, and deadline-bound, and
readiness still requires every endpoint to answer and
agree. Live check 2026-12-14: explorer A tip
335216, both wallets 241,111 confirmed sats each;
explorer B timed out on all attempts this read, so
the funding view is still uncorroborated and WP5 has not
started -- the retry removes the coin flip when the
endpoint is merely flaky, it does not manufacture
corroboration while it is down.

Two-of-three corroboration quorum landed 2026-12-15
(1 more WP4 test, 100 total): retry did not cure a host
that is simply unreachable -- explorer B timed out on
every attempt again with both wallets funded at exactly
the need, and the every-endpoint rule kept WP5 waiting on
that one flaky host. The chain view now asks three
independent Esplora endpoints (explorer A,
explorer B, and explorer C, whose Signet API was
verified the same day to serve the same genesis block
and tip as explorer A) and corroboration requires
a quorum of two answering validly and agreeing
(`MIN_CORROBORATING_SOURCES`); the preflight re-derives
the same quorum from the recorded sources. The assurance
is unchanged -- two independent agreeing sources, a lone
answer never ready, any answering disagreement still
blocking -- without the single-host availability
failure. Live check 2026-12-15: explorer A tip
335227, both wallets 241,111 confirmed sats each in one
bound UTXO apiece; explorer B timed out and
explorer C failed its binding reads this round
(merkle-proof read timed out; HTTP 403 on the
chain-utxos read), so the funding view is still
uncorroborated, preflight exits 3, and WP5 has not
started. The quorum removes the one-host veto once any
second endpoint answers fully; it does not manufacture
corroboration while two of three are down.

Explicit fetch User-Agent landed 2026-12-15 (1 more WP4
test, 101 total): the explorer C HTTP 403 above was
not the endpoint being down -- it answers 403 to urllib's
default Python-urllib agent and 200 to an identified
client on the same URL in the same minute (reproduced
live), so the third endpoint was being silently removed
from the quorum by our own request shape. Every chain
read now carries `FETCH_USER_AGENT`
(`sfd-prototype/0.1 (Signet chain view)`, no personal
data); pinning, caps, deadlines, retry, and agreement
rules are unchanged. Live check after the fix:
explorer A and explorer C both answer tip
335228 through the chain view itself. A full preflight
re-run this round exceeded its 180 s bound on
explorer B retry timeouts and was not repeated, so
corroborated readiness is not yet claimed and WP5 has
not started.

Agreement-plus-one-bound-view corroboration landed
2026-12-15 (2 more WP4 tests, 103 total): the full
preflight then ran and still exited 3 with one source --
and hid why, because its funding detail dropped
`endpoint_errors`. Probing showed explorer B timing
out on every read and explorer C answering
address/utxo/tip/block-height in under a second while
every `/tx/*` route hung past 15 s and past 60 s, so no
second endpoint could complete the binding reads and the
quorum could never form, although explorer A bound
the set fully and explorer C agreed on stats, UTXO
set, tip, and block ancestry. A transport failure in the
binding reads now downgrades that endpoint to
agreement-only (its light reads still had to be
internally consistent; a 404 or any validation failure
still kills the endpoint), readiness requires a quorum
agreeing plus at least one fully bound view of the
agreed set (`bound_sources`, re-derived by the
preflight, which also surfaces `endpoint_errors`), and
agreement with no bound view never reads ready. The
assurance is unchanged: the binding proofs are
cryptographic given the ancestry hash both endpoints
confirmed, so an invented set still needs two endpoints
to list it. Live check 2026-12-15: preflight exits 0,
`ready_for_wp5: true` -- both wallets 241,111 confirmed
sats in one bound UTXO each, explorer A bound,
explorer C agreeing (tip 335238 both), explorer B
timed out. WP5 itself has not started; the next step is
the on-chain acceptance run.

Commands: `mint` (build + fund both vaults), `status` (vault states
from the ledger + chain view via the public API), `settle` (close a
vault at the oracle's attested price), `roll` (close + reopen at the
new price, with the HP top-up computed and shown before signing).
Every command appends to a local JSON ledger: vault id, currency,
mint, P0, collateral per side, oracle attestations used, transaction
ids, resulting payouts. The ledger is the audit trail for WP5/WP6; it
holds no private keys.

**Acceptance:** the full lifecycle runs from the CLI with no manual
transaction crafting; the ledger reconstructs every vault state from
its own records.

### WP5 — End-to-end acceptance run on Signet

**Status: run and closed on Signet 2026-12-15 -- both
vaults funded, settled on one oracle round and
`cet-confirmed` in block 335268 (see below); coins landed
2026-12-14 and the corroborated preflight exits 0
(2026-12-15, see WP4); funding PSBT
builder done 2026-12-13 (`sfd-vault/src/tx.rs::funding_psbt`, 5
tests — 41 Rust total, clippy + fmt clean).** The unsigned funding
transaction is built offline as a BIP 174 PSBT: user inputs first,
then HP inputs, output 0 fixed as the funding output (`2 * C` sats
to the vault Taproot key — the outpoint every CET spends), then each
side's change. Each side must cover its own collateral plus its own
explicit fee share (a short side is refused even if the other
overfunds — the vault is `C + C`), the same UTXO offered twice is
refused (counted twice it would "fund" the vault while spending
once), dust change below the script's relay threshold (P2WPKH 294,
P2WSH/P2TR 330 sats) is refused rather than built non-relayable,
change back into the vault key is refused, and every PSBT input
carries its `witness_utxo` so `sfd-user` and `sfd-hp` can each sign
their own inputs (`walletprocesspsbt`), combine, and finalize. Final
sequence, no RBF: a replacement funding tx would change the txid
and invalidate every CET adaptor-signed against it. Who pays the
funding fee stays the caller's explicit per-side shares, not a
default. Signing, broadcast, and settlement still wait for coins.

The acceptance driver now exists (2026-12-15,
`prototype/wp5.py` + `sfd-vault/src/bin/wp5_setup.rs`, 10 tests).
Premise finding: the prototype scale above (mint US$ 100 / EUR 100
at the design rates) cannot run at a real attested price far from
the design rate -- at BTC/USD ~44,775 the US$ 100 mint needs
~223,000 sats of collateral per side, more than the 241,111 sats
each wallet holds for both vaults, and settling a design-rate
vault at the real price lands on the grid floor (HP share 0, the
zero-fee CET completion refuses). WP5 therefore mints at the
attested P0 with the notional scaled to the collateral caps the
faucet funding was sized for (111,111 / 120,000 sats per side;
~US$ 49.75 / EUR 49.75 at that price, 231,087 sats per wallet,
9,024 sats headroom after the fee budget). The payout math is
scale-invariant; only the amounts change. The driver computes the
scale (`wp5.py plan`), builds one vault's whole pre-broadcast
setup -- party keys and oracle announcement outside the repo
(mode 0600), funding PSBT, pre-signed CET grid, signed refund --
and completes the attested CET at settlement, refusing a floor
settlement before the nonce burn. Both vaults share one wallet
UTXO each, so they fund sequentially: the second setup is built
against the first funding's change UTXO after it confirms.
Broadcast and wallet signing remain explicit operator steps
(runbook section 5). WP5 started on chain 2026-12-15: attested
P0 BTC/USD 44,609.87 / BTC/EUR 41,564.83 (oracle round
2026-12-15T054748Z), plan US$ 49.56 / EUR 49.87, SATUSD setup
built (vault 2103958e...f2af, collateral 111,096 sats/side),
funding PSBT signed by both wallets, finalized tx verified
against the agreed setup (`wp5.py record-funding`, Rust
`verify_final_funding_tx` -- exact inputs/outputs/fees and every
witness; the runbook named that gate but no operator command
reached it, reproduced) funding txid
4963b6b7c41a12720a47a72681c4b1ed304d0f9ef69234b5d69382389b0ffe47
broadcast 2026-12-15 07:35 -03 via explorer A
(`wp5.py broadcast --currency USD --what funding`, recorded in
state, already-known false); the bound corroborated chain read
then saw it in the mempool (confirmed:false, corroborated:true)
and `confirm-funding` refused until a block confirms it -- an
Esplora /status read answers confirmed:false even for a
nonexistent txid, so only the bound chain-tx read proves
broadcast. While waiting, `wp5.py complete` gained the missing
ordering gate: it refused nothing before attesting, so a CET
could be completed (burning the oracle nonce for one outcome)
before the funding tx was even signed/verified, stranding the
vault on that outcome if funding then never broadcast; it now
refuses until `record-funding` has verified the funding,
records the completed CET in state, returns the recording on a
same-price repeat, and refuses a different settlement price.
That gate still let a verified-but-never-broadcast funding
complete (reproduced 2026-12-15, tx still 404 on all three
endpoints): verification proves the signed tx matches the
setup, not that it reached the network. `wp5.py
confirm-funding` now runs the bound corroborated chain read
(quorum, confirmed, complete input/output sets, header and
sequences exact, funding output 0 unspent; every expectation
derived from the recorded setup) and `complete` requires the
resulting `funding-confirmed` status. The settlement end had
the same gap: `complete` proved the attested CET was built,
but nothing recorded its confirmation, so a
completed-but-never-broadcast CET (or a refund spend instead)
was indistinguishable from a settled vault. `wp5.py
confirm-cet` now runs the bound corroborated chain read
(quorum, confirmed, the single funding outpoint in, user/HP
payout scripts and grid amounts out -- HP share minus the CET
fee -- header/sequence exact; expectations derived from the
setup and payout) and only then marks the vault
`cet-confirmed`; `complete`/`confirm-funding` repeats stay
idempotent after settlement. Broadcast itself was still an
ad-hoc operator POST of hex copied out of state: nothing
recorded it, a re-POST after an unknown outcome surfaced
Core's already-known 400 as a bare failure, and nothing stopped
posting the refund before its locktime or a funding tx that had
not passed `record-funding`. `wp5.py broadcast --what
funding|cet|refund` now posts only the recorded hex from the
status that proves its gate passed (refund at/after
maturity+grace), records when/via/already-known without
changing the vault status (only the bound reads confirm), stops
on any HTTP answer instead of rerouting around a rejection or
pending approval, and moves to the next endpoint only on a
transport failure. The refund exit still had no terminal
recording: posting it left the vault `funding-confirmed`
forever, indistinguishable from a live vault, and `complete`
could still burn the oracle nonce on a CET whose input the
refund had spent. `wp5.py confirm-refund` now runs the bound
corroborated chain read (funding outpoint in, collateral minus
fee share to each payout script out, locktime maturity+grace,
sequence `0xFFFFFFFE`) and marks the vault `refund-confirmed`;
`complete` refuses once the refund is posted, and whichever of
CET/refund confirms first closes the other path. Setup
itself could strand a vault before it existed: a setup the
Rust builder refused (UTXO below collateral + fee share)
left its oracle nonce and announcement behind, and the
exclusive writes then killed every retry with a raw
`FileExistsError` (reproduced 2026-12-15). A failed setup now
removes the per-vault files it created -- nothing was
recorded or broadcast yet -- so fixing the input and
retrying builds the vault with a fresh nonce; orphaned
partial-setup files from an interrupted run refuse by name
instead of being silently overwritten, since that
announcement may already have been shared. The funding UTXO
spec itself was still operator-asserted, and every gate
verified against the assertion: building SATEUR against the
SATUSD change with the value misread by 100 sats (129,915
asserted, 129,815 on chain) passed setup, both wallet
signatures and `record-funding`, and only the network rejected
it at broadcast (`mempool-script-verify-flag-failed` -- the
wallets had signed the BIP 143 sighash over the wrong amount),
stranding a vault that setup then refused to replace
(reproduced 2026-12-15). Setup now proves each UTXO spec on
chain first (bound corroborated read: previous tx confirmed,
output at that vout paying exactly the asserted script and
value, still unspent) before any per-vault file exists, and
`wp5.py discard` is the explicit recovery for a
never-broadcast setup (removes record + nonce/announcement/
setup files; refuses once a broadcast is recorded, since that
funding may still confirm) (21 WP5 tests). Live 2026-12-15:
SATUSD funding confirmed in Signet block 335263
(`confirm-funding`, 1 confirmation, three sources agreeing);
the bad SATEUR setup was discarded, the wrong-value setup then
refused on the chain check, and SATEUR was rebuilt at attested
BTC/EUR 42,139.01 (mint EUR 50.56, 119,983 sats/side, vault
1f695c50...e400d5) against the verified 129,815-sat change
UTXOs, signed by both wallets, verified by `record-funding`
and broadcast via explorer A (funding txid
03b08ea2a308f274cc2399af3899ef0630d522b1b4bfb5a35248f7d685840776,
already-known false; bound read sees it in the mempool,
`confirm-funding` refuses until a block lands). SATEUR funding
then confirmed in Signet block 335267 (`confirm-funding`, 1
confirmation, three sources agreeing), and both vaults settled
on one oracle round (2026-12-15T113553Z: BTC/USD TWAP
45,323.66, EUR/USD 1.073320, derived BTC/EUR 42,227.54,
spot-implied cross divergence 0.66 bps, inside the 0.5% WP6
threshold): SATUSD at grid step 103 (+1.50%, grid price
45,279.02) paying user 109,455 / HP 112,537 sats net of the
200-sat CET fee (CET txid
c602dfe443987e5420fe57a483e66d32b3f5c81044c307b2483a7db593d4041c),
SATEUR at grid step 100 (par, grid price 42,139.01) paying
user 119,984 / HP 119,782 sats net (CET txid
54fe9e8e7acd29f08cc3451fca79ba792cff8b9903751fccc37ce009cdf848b0);
both CETs broadcast via explorer A (already-known
false), seen in the mempool on the bound corroborated read,
and then confirmed in Signet block 335268: `confirm-cet`
marked both vaults `cet-confirmed` (2 confirmations at the
read, three sources agreeing), closing the WP5 round trip
on chain -- funding, oracle attestation, CET settlement,
for both currencies on one oracle round. User
payouts are the mint value in BTC at the grid price rounded
up to the next satoshi (US$ 49.56 at 45,279.02 = 109,454.67
sats; EUR 50.56 at 42,139.01 = 119,983.83 sats), inside the
1-satoshi acceptance tolerance.
Next: the manual roll (WP6 cross acceptance on the settled
payouts, then a rolled vault with the HP top-up).
The refund transaction is also built 2026-12-13
(`tx.rs::refund_tx` + `sign_refund_tx`, 4 tests — 45 Rust total):
the DLC liveness leg. If the oracle never attests, the CETs can
never be completed, so each vault is co-signed at setup with a
plain MuSig2 refund returning exactly `C` to each side (minus each
side's explicit fee share, dust outputs refused), timelocked to a
caller-chosen `refund_locktime` well after the expected
attestation (zero refused then; bound to maturity 2026-12-14). The input sequence is `0xFFFFFFFE`
(`ENABLE_LOCKTIME`) — the CETs' final sequence would disable
`nLockTime` and make the refund broadcastable immediately. The
signature verifies at setup with no oracle secret, moving the
locktime earlier invalidates it, and the signed size is the same
154 vB as a CET. Both parties must hold the signed refund before
the funding transaction is broadcast.

The whole CET grid is now pre-signed at setup too, 2026-12-13
(`tx.rs::presign_all_cets`, 2 tests — 47 Rust total): all 301 CETs
adaptor-signed and each verified before funding, because after the
funding broadcast a party that has not co-signed can refuse and the
only exit left is the refund timelock. Each step is encrypted under
its own oracle outcome point `T_m = R + e_m*P` (announced nonce
point `R`, BIP 340 challenge `e_m` over the outcome message), and
the oracle attests by revealing only `s_m = k + e_m*x` for the
settled step — measured: step 120's revealed secret completes step
120's CET and does not verify on steps 0, 119, 121 or 300. The
single-secret prototype this replaces would have completed every
CET in the grid once revealed, letting either party broadcast the
split that pays it most. Recorded limits: the oracle must announce
a fresh nonce per settlement event and attest at most once under it
(two reveals recover the oracle key; enforced since 2026-12-13 by
the WP3 used-nonce registry in `prototype/oracle/dlc.py`, with a
separate nonce per vault), and the floor CET (HP share 0) carries no
fee and a zero-value HP output, so who pays for relay at the floor
stays an open WP5 question. Per-CET MuSig2 nonce seeds are derived
from per-signer secret seeds bound to vault and step, never reused
across CETs.

Settlement completion is built too, 2026-12-13
(`tx.rs::complete_cet`, 2 tests — 51 Rust total): given a
pre-signed CET and the oracle's revealed attestation secret, it
returns the broadcast-ready transaction — key-path witness
attached and verified against the tweaked aggregate key and the
real BIP-341 sighash, no party cooperation needed. Fail-closed:
a secret whose point is not this CET's outcome point is refused
by name (neighbouring step, garbage), a funding output that is
not this vault's Taproot script or does not cover outputs + the
recorded fee exactly is refused, an already-signed CET is
refused, and a zero-fee or below-dust CET is refused rather than
handed back as broadcast-ready — which keeps the floor CET
uncompletable until the open who-pays-at-the-floor question is
decided. Since 2026-12-13 completion is also bound to the
agreement (68 Rust total): it re-derives the grid row, the agreed
fee capped at the HP share, the step's oracle outcome point, and
the rebuilt CET for the agreed funding outpoint before attaching
the witness — previously it took no terms and checked only
internal consistency, so a CET pre-signed at ten times the agreed
fee, or the other vault's CET between the same parties, completed
as happily as the agreed one. Measured on the +10% SATUSD CET with a 200-sat fee:
154 vB, user 101,010 sats (the exact section 3.3 row), HP
121,212 − 200. It broadcasts nothing; WP5 on chain still waits
for faucet coins.

The receiving party's verification gate is built too, 2026-12-13
(`tx.rs::verify_presigned_cets`, 2 tests — 53 Rust total):
pre-signing verifies each adaptor signature in the process
holding both party secrets, but the party receiving the set
holds only its own key, and after funding a missing or wrong CET
cannot be fixed. With no secrets at all, the verifier re-derives
everything from public inputs — exactly the 301 grid steps in
order, each payout equal to the grid row, each fee equal to the
agreed fee capped at the HP share, each adaptor point equal to
that step's oracle outcome point under the announced keys, each
transaction equal to the rebuilt CET spending the agreed funding
outpoint, the funding output this vault's own Taproot output for
exactly `2 * C` sats, and every adaptor signature verified
against the tweaked aggregate key. Refused by test: a 300-CET
set, swapped neighbours, a one-satoshi payout move, an inflated
or misreported fee, a tampered transaction output, a
neighbouring step's adaptor point or signature, a funding output
one satoshi off, and an odd-y announced oracle key.


The same receiving-party gate now covers the refund, 2026-12-13
(`tx.rs::verify_signed_refund`, 2 tests — 55 Rust total): the
co-signed refund was verified only in the process holding both
party secrets, so a wrong refund (earlier locktime, fee split
moved onto the other side, final sequence disabling the timelock,
funding output of the right value under another script) would
surface only when the oracle stayed silent. With no secrets, the
verifier re-derives the funding output (this vault's Taproot
output for exactly `2 * C`), rebuilds the refund for the agreed
locktime and fee shares, requires byte equality, and verifies the
signature against the tweaked aggregate key. Refused by test:
earlier locktime, moved/zero fee shares, a one-satoshi payout
move, final sequence, an attached witness, another script's
funding output, the wrong outpoint, and the other vault's refund
signature.

Completion now goes through that gate, 2026-12-13
(`tx.rs::complete_signed_refund`, 2 tests — 57 Rust total): the
only code attaching the refund witness was the regtest example,
doing so by hand with no verification, so a wrong refund would
surface as a consensus rejection only after the oracle had gone
silent — exactly when the refund is the only exit. Completion
runs `verify_signed_refund` first and only then attaches the
64-byte key-path witness, preserving locktime, sequence, and
outputs (154 vB signed, both vaults); a zero total fee is refused
rather than handed back as broadcast-ready (it would not relay,
mirroring `complete_cet`'s floor guard — one side may pay zero if
the other covers the fee), as are an earlier agreed locktime and
a one-satoshi redirect. The regtest example now completes its
refund through this function instead of hand-attaching the
witness.

Builders and signers are now bound to the terms, 2026-12-13
(2 tests — 59 Rust total): `funding_txout`/`funding_psbt` trusted a
caller-supplied internal key, so a foreign (or single-party) key
would lock `2 * C` to somebody else while every amount looked
right, and `presign_all_cets`, `sign_cet_tx_adaptor_point`, and
`sign_refund_tx` signed under whatever secret keys and funding
output they were handed — signatures that cannot spend this
vault's funding output, discovered only at settlement (or when the
oracle went silent) if the receiving-party gate was skipped. The
funding output is now derived from the terms alone and compared
everywhere: a non-aggregate internal key, swapped or foreign
signer secrets, and a funding output with another script or one
satoshi off are all refused before anything is built or signed.
`verify_presigned_cets` is also exported from the crate root, so
the receiving party can actually call the gate.

The receiving party's gate now covers the funding PSBT too,
2026-12-13 (`tx.rs::verify_funding_psbt`, 2 tests — 67 Rust
total): the CET set, the refund, and the roll each had a
secret-free verification gate, but the funding PSBT — the first
thing either wallet signs — had none, so a handed-over PSBT with
redirected change, a one-satoshi change shave folded into the fee,
an extra output, an RBF-signalling sequence, or a
`SIGHASH_SINGLE` type asking a wallet to sign less than the whole
transaction would reach `walletprocesspsbt` unchallenged (BIP 174
requires a signer to check what it signs against what it
expects). With no secrets, the expected PSBT is re-derived from
the agreed terms, inputs, change scripts, and fee shares through
the same builder — so every builder refusal applies, including
the new zero-total-fee refusal (one side may pay zero if the
other covers; a zero-fee funding transaction would not relay) —
and the received PSBT must equal it exactly: same unsigned
transaction, each input map carrying only the agreed
`witness_utxo`, output maps empty, no global fields beyond the
unsigned transaction. Any extra field (partial signature, sighash
type, scripts, derivations, proprietary or unknown key-values) is
refused rather than ignored, which makes this a pre-signing gate:
both parties verify the same unsigned PSBT, then each signs its
own copy. Honest limit: the gate proves the PSBT spends exactly
the UTXOs, amounts, and scripts the caller supplied; it cannot
prove they exist or are unspent, so each side must take its own
inputs from its own wallet or the corroborated chain view, never
copy them out of the received PSBT.

The setup co-signing itself is now two-party, 2026-12-13
(`tx.rs::begin_vault_signing` / `VaultSigningSession::sign` /
`aggregate_vault_signatures`, 3 tests — 73 Rust total):
`presign_all_cets` and `sign_refund_tx` held both party secrets in
one process, so the real setup exchange — neither side ever holds
the other's secret — had no code path, only receiving gates for a
set signed somehow. Each party now begins a session with only its
own secret (role-checked against the terms; funding output,
oracle announcement parity, and refund parameters all validated
before any nonce exists), sends 302 public nonces (301 CET steps
+ refund, 66 bytes each), and partial-signs against the
counterparty's public nonces; the session is bound to the agreed
terms/fee/refund and re-derives every sighash and outcome point,
so the only counterparty input is nonces — a copied, repeated,
truncated, or garbage nonce set is refused, and `sign` consumes
the session so its secret nonces sign exactly once. Aggregation
needs no secrets: every partial is verified against its party's
key and nonce (a neighbouring step's partial, the user's partials
presented as the HP's, swapped nonce sets, and a CET partial in
the refund slot are all refused by party and step), and the
result passes `verify_presigned_cets` + `verify_signed_refund`
before it is returned. Both vaults run the full exchange in
tests, and the attested +10% CET and the refund complete from
the aggregated set (154 vB each). The seed must still be fresh
secret randomness per session, as with `presign_all_cets`.

The setup exchange now has a wire/storage encoding, 2026-12-13
(`tx.rs::encode_vault_pubnonces` / `decode_vault_pubnonces`,
`encode_vault_partial_signatures` /
`decode_vault_partial_signatures`, `encode_presigned_setup` /
`decode_presigned_setup`, 3 tests — 76 Rust total): the nonces,
partials, and aggregated pre-signed set existed only as
in-process values, so the two-party flow could not actually
cross between machines, and the pre-signed grid could not be
persisted before the funding broadcast — a restart after
funding would lose every CET and leave only the refund
timelock. Same shape as the DLC specification's contract
messages (one adaptor signature per CET plus the refund
signature, the receiver rebuilds the transaction set from the
agreed terms, funding does not broadcast before a valid sign
message is held), adapted to MuSig2/Schnorr adaptor signatures
and not wire-compatible with the ECDSA-based specification.
Exact-length binary, magic `SFD1`, a kind byte, and a header
binding the bytes to one vault (and, for nonces/partials, one
party role): another vault's or the other party's bytes, kind
confusion, truncation, trailing bytes, invalid or repeated
nonces, and out-of-range partial scalars are refused by name.
Measured sizes: nonces 19,970 bytes, partials 9,702 bytes,
pre-signed setup 19,796 bytes. The stored setup carries only
what cannot be re-derived (301 adaptor signatures + the refund
signature) plus the public rebuild parameters (oracle
announcement keys, funding outpoint, CET fee, refund locktime
and fee shares); decoding rebuilds payouts, transactions, and
adaptor points from the terms and returns the set only after
`verify_presigned_cets` + `verify_signed_refund` accept it, so
swapped neighbouring signatures, a corrupted byte, and header
tampering (fee, locktime, outpoint) are refused at load, while
funding can still be withheld. Tests run the whole exchange as
bytes only and complete the attested +10% CET and the refund
from the reloaded set (154 vB each). No secret material in the
encoding.

The finalized funding transaction now has a pre-broadcast gate,
2026-12-13 (`tx.rs::verify_final_funding_tx`, 2 tests — 78 Rust
total): `verify_funding_psbt` checked the unsigned PSBT before
either wallet signed, but the transaction that actually gets
broadcast returns from `walletprocesspsbt` on two machines,
`combinepsbt`, and `finalizepsbt`, and nothing checked that
return path — a redirected change output or a one-satoshi fee
shave there would move the txid (computed without witnesses) off
the outpoint the whole CET grid and the refund were pre-signed
against, or surface only as a broadcast failure. With no secrets,
the agreed unsigned transaction is re-derived and the received
transaction with witnesses stripped must equal it exactly; every
input witness must then actually spend its agreed UTXO under a
full-commitment sighash — P2WPKH (the WP1 wallets' shape) exactly
`[DER signature || 0x01, compressed pubkey]` hashing to the spent
program, low-S, verifying over the BIP 143 sighash; P2TR exactly
one 64-byte `SIGHASH_DEFAULT` signature verifying over the BIP 341
sighash. A weaker sighash byte is refused by name even when the
signature verifies, and any other witness program (P2WSH, future
versions) is refused as unsupported rather than waved through.
Refused by test: unsigned and half-signed returns, redirected
change, fee shave, RBF sequence, swapped witnesses, foreign
pubkey, `0x83` sighash byte, P2WSH input. Same honest limit as
the PSBT gate: agreed UTXOs are proven spent as agreed, not
proven to exist or be unspent.

The finalized CET now has the same pre-broadcast gate, 2026-12-13
(`tx.rs::verify_completed_cet`, 1 test — 79 Rust total):
`complete_cet` gates the CET it completes itself, but the
settlement transaction may arrive as raw hex from the counterparty
or another machine, and nothing checked that return path — a
neighbouring step's CET, a one-satoshi fee shave, a redirected
payout, or a 65-byte witness with an explicit sighash byte would
surface only as a consensus rejection, or as a settlement at a
price the oracle never attested. With no secrets, the agreed CET
is re-derived from the terms, the attested grid step, the funding
outpoint, and the agreed fee (capped at the HP share; a zero
effective fee refused as non-relaying, mirroring `complete_cet`'s
floor guard); the received transaction with its witness stripped
must equal it exactly, and the witness must be exactly one 64-byte
`SIGHASH_DEFAULT` signature verifying over the BIP-341 sighash
under the tweaked aggregate key. Refused by test: neighbouring
step claim, wrong or zero agreed fee, another vault's terms, wrong
funding outpoint, fee shave, redirected payout, unsigned return,
corrupted signature, explicit-sighash witness. Same honest limit
as the other received-transaction gates: the transaction is proven
to be the agreed CET for the claimed step, not that the oracle
attested that step or that the funding output is still unspent.

The finalized refund now has the same gate, 2026-12-13
(`tx.rs::verify_completed_refund`, 1 test — 80 Rust total): it was
the last broadcast-ready artifact without a secret-free receiving
check — `complete_signed_refund` gates the refund it completes and
`verify_signed_refund` gates the unsigned transaction plus detached
signature at setup, but the completed refund is the artifact meant
to survive storage and cross machines, broadcast precisely when the
oracle has gone silent and it is the only exit. A stored copy with
an earlier locktime, the final sequence that disables `nLockTime`,
a redirected output, or a shaved satoshi would surface only as a
consensus rejection — or as an early unwind. With no secrets, the
agreed refund is re-derived from the terms, funding outpoint,
agreed locktime and fee shares (zero total fee refused as
non-relaying); the received transaction with its witness stripped
must equal it exactly, and the witness must be exactly one 64-byte
`SIGHASH_DEFAULT` signature verifying over the BIP-341 sighash
under the tweaked aggregate key. Refused by test, both vaults:
different claimed locktime or fee split, zero fee, wrong funding
outpoint, earlier locktime or final sequence baked in, fee shave,
redirected payout, unsigned return, corrupted signature,
explicit-sighash witness, another vault's terms. Same honest
limit: the transaction is proven to be the agreed refund, not that
the funding output is still unspent or the locktime has passed.

The two funding legs now also have pair gates, 2026-12-13
(`tx.rs::verify_funding_psbt_pair` + `verify_final_funding_tx_pair`
over a bundled `VaultFundingPlan`, 1 test — 81 Rust total): WP5
funds both vaults from the same two wallets, but each single-vault
gate judged its leg in isolation, so the same wallet UTXO offered
to both vaults passed every gate twice (different change, fee, and
txid) yet only one funding transaction could ever confirm — the
other vault's whole pre-signed CET grid and refund would spend an
outpoint that never exists, discovered only when the second
broadcast fails as a double-spend, with the stranded side's
collateral locked in the confirmed vault until its refund
locktime. Each leg must still pass its own gate (PSBT before
signing, finalized transaction before broadcast), and the pair
must be two distinct vaults in two distinct transactions, with no
input spent by both legs and neither leg chained on the other's
outputs (a chained leg dies if its sibling never confirms, while
its CETs were pre-signed against its txid). Refused by test: the
shared-UTXO pair at both gates with each leg verifying alone, the
same vault named twice, and a leg spending its sibling's change
output; a clean pair passes both gates.

The two pre-signed setups now have the same pair treatment,
2026-12-13 (`tx.rs::verify_presigned_setup_pair`, 1 test — 82 Rust
total): each setup was gated in isolation, so a pair that is fatal
together verified twice. The fatal sharing is the oracle nonce:
the outcome message binds the vault id, so settling both vaults
under one announced nonce reveals two attestation secrets
`s_1 = k + e_1*x` and `s_2 = k + e_2*x` with different challenges,
and `x = (s_1 - s_2) / (e_1 - e_2)` recovers the oracle key —
anyone holding it can attest any outcome for either vault; the
WP3 used-nonce registry refusing the second reveal instead would
strand that vault on its refund timelock. Also refused: both
setups spending the same funding outpoint (one vault's collateral
exists, the other grid is dead on arrival — the same funding
transaction at two vouts stays legitimate batched funding), two
different oracle keys (Phase 1 is one oracle announcing a fresh
nonce per vault; a second key is an attester nobody pinned), and
the same vault named twice. Each leg is re-verified against its
own terms, so a setup hand-edited after decoding is refused too.
Run after both setups are held, before either funding broadcast.

The terms themselves are now re-derived at every builder, signer,
and gate, 2026-12-13 (`terms.rs::VaultTerms::validate`, 3 tests —
85 Rust total): `VaultTerms` fields are public, so terms can arrive
cloned-and-edited or deserialized from a counterparty, and before
this check the agreed SATUSD economics with `collateral_sats`
doubled passed funding, refund, and the CET grid — the funding
output carried 444,444 sats instead of 222,222, the user's +10%
share stayed 101,010 (`M / P1` does not read the collateral
field), and the HP's grew 121,212 → 343,434, so whoever proposed
the edited terms kept the invented excess at settlement. A fake
`vault_id` likewise passed, binding the oracle outcome message and
the nonce-seed derivation to a vault the oracle never announced,
and a moved `maturity` passed with it. `validate` rebuilds the
terms from the defining fields (parties, currency, `P0`, mint,
creation) and refuses any derived field that does not re-derive —
collateral `floor(M / P0 * 1e8)`, maturity `created_at + 7 days`,
the vault-id hash — and every entry point reaches it through its
chokepoints (`terms_party_keys`, `check_signers_match_terms`, the
refund/roll builders, the setup-message encoders, the adaptor
outcome points). `VaultTerms::new` also refuses what it used to
wrap: collateral past half the 21M BTC money cap (a huge mint at a
1-cent price truncated into a plausible `u64` collateral) and a
creation time whose maturity overflows.

The round-1 nonce sets of the two vaults are now judged together
before either session signs, 2026-12-13
(`tx.rs::verify_pubnonce_pair`, 1 test — 86 Rust total): every
nonce check stopped at one vault (repeated inside a set, copied
from the counterparty, shared between the parties at aggregation),
so the HP's SATUSD public-nonce set handed verbatim to the user's
SATEUR session was partial-signed without refusal (reproduced).
WP5 runs both setups with the same two party keys, and signing
both legs under one secret MuSig2 nonce with different aggregate
nonces and sighashes solves for that party's secret key — whoever
recovers it can co-sign any CET, refund, or roll for either vault
alone. The setup-pair gate runs too late to stop that (the
partials are already exchanged), so all four round-1 sets (user
and HP, both vaults, CET steps and refunds) must now be pairwise
distinct, each set valid on its own, the pair two distinct
vaults, checked before `sign` is called on either session.

Every pair gate now also requires the pair to be the WP5 pair
itself, 2026-12-13 (`tx.rs::check_wp5_pair`, shared by the
funding, setup, and pubnonce pair gates, 1 test — 87 Rust
total): the gates checked only that the vault ids differ, so a
second SATUSD vault (same parties, created one second later)
paired with the first and passed (reproduced) — both dollar legs
would be pre-signed and funded, SATEUR never built, and the WP6
cross would have no euro leg while looking complete. A SATEUR
leg naming a different HP, or the parties swapped, passed too,
although WP5 funds both vaults from the same two wallets. The
pair must now be one USD vault and one EUR vault naming the
same user key and the same HP key, in either order.

The WP6 roll pair is now gated together, 2026-12-13
(`tx.rs::verify_signed_roll_pair` over `VaultRollPlan`, 1 test —
88 Rust total): the received-roll gates judged each leg alone,
so the same HP top-up UTXO offered to both vaults' rolls passed
both (reproduced) — the legs need different top-up amounts, but
a different stated roll fee absorbs the difference exactly (the
103,256-sat SATEUR top-up at roll fee 200 is also the exact
SATUSD top-up at roll fee 7,818), and only one roll could ever
confirm. Both legs naming one CET txid, and one leg's top-up
chained on its sibling roll, passed the same way. Each leg must
now pass its own secret-free gate (top-up or withdrawal shape,
mixed pairs included), the pair must be the WP5 pair itself,
the roll transactions must be distinct, share no input outpoint,
and neither may spend an output of the other.

The two broadcast-ready exits are now gated as pairs too,
2026-12-14 (`tx.rs::verify_completed_cet_pair` over `VaultCetPlan`
and `verify_completed_refund_pair` over `VaultRefundPlan`, 1 test
— 89 Rust total): the completed-CET and completed-refund gates
judged each leg alone, and each re-derives its leg from a claimed
funding outpoint and output it cannot prove exist on chain, so
the same outpoint offered to both vaults passed twice, once under
each vault's own funding value (reproduced: both +10% CETs and
both refunds spending one shared outpoint verified clean). Only
one leg of each pair could ever confirm; the other vault would
stay unsettled — or, on the refund path, locked past its
locktime — while both parties believed the pair had exited, and
the WP6 roll built on the phantom settlement would spend payout
outpoints that never exist. Each leg must now pass its own
secret-free gate, the pair must be the WP5 pair itself, the
transactions must be distinct, share no input outpoint, and
neither may spend an output of the other; the same funding
transaction at two different vouts stays legitimate.

The network reads are now bounded and pinned, 2026-12-14
(`prototype/chainview.py`, `prototype/oracle/oracle.py`,
`scripts/check_signet_env.py`; 70 WP4 + 36 oracle tests): all
three fetchers followed redirects and read bodies unbounded, so
a 30x to another host serving a plausible funded payload or
price print answered under the named endpoint or venue, and a
5 MiB body buffered whole before any content gate ran (both
reproduced). Live bodies measured that day are tiny — 272 bytes
for an address payload from both Signet endpoints, 57,176 bytes
for the largest oracle feed (venue C 1-minute OHLC), 6 bytes for a
tip height — and no venue or endpoint redirects. Redirects now
refuse, the final URL must be the URL asked, and bodies are
chunk-read under caps (64 KiB chain view, 1 MiB oracle, 64 bytes
tip) with a total deadline, since the socket timeout alone is
per-recv and a slow-drip could hold the funding gate or the
oracle round open indefinitely. Invalid UTF-8 refuses instead of
replacement-decoding. Live re-check after the change: both
endpoints still corroborate both wallets at 0 confirmed sats,
shortfall 241,111 each.

Funding and exits are now gated together, 2026-12-14
(`tx.rs::verify_funding_psbt_setup_pair` and
`verify_final_funding_setup_pair`, 1 test — 90 Rust total): the
funding pair gate never saw the setups and the setup pair gate
accepted any distinct outpoints it cannot prove exist, so a
SATUSD grid pre-signed against the SATEUR funding output (and
vice versa), or against an outpoint no funding transaction
creates, passed every gate (reproduced: both pair gates pass on
the swapped binding). Both vaults share one aggregate key, so
the swapped output even carries the right script — only the
amount differs (222,222 vs 240,000 sats) — and the BIP 341
sighash commits to the prevout amount, so every CET and the
refund would fail at consensus and the collateral would sit in
the funding output with no protocol exit, only a cooperative
re-sign either party could refuse. The combined gates run the
funding pair gate, bind each setup to output 0 of its own leg's
funding transaction (the output `funding_psbt` fixes), and run
the setup pair gate against the funding plans' terms, so terms,
funding transaction, and pre-signed exits cannot be cross-wired
between legs — checked before either wallet signs and again
before either funding transaction is broadcast.

Settlement and rolls are now gated together too, 2026-12-14
(`tx.rs::verify_completed_cet_roll_pair`, 1 test — 91 Rust
total): the completed-CET pair gate never saw the rolls and the
roll pair gate accepted any distinct CET txids it cannot prove
exist, so rolls naming each other's CET (the SATUSD roll
spending the SATEUR CET's payouts and vice versa), a roll built
for a different grid step than the CET that will confirm, or a
roll assuming a different CET fee than the completed CET took,
passed every gate (reproduced: both pair gates pass on the
swapped binding). Both vaults pay the same two payout scripts,
so the swapped roll even names spendable-looking outputs — only
the amounts differ, and the BIP 341 sighash commits to the
prevout amounts, so the roll would fail at consensus after the
CETs confirmed, leaving both payout pairs unrolled while the
pair looked reopened. The combined gate runs the completed-CET
pair gate, binds each roll leg to its own leg's completed CET
(same vault, step, and CET fee, `cet_txid` exactly that CET's
txid), and runs the roll pair gate, returning both reopened
terms — checked before either CET is broadcast.

Rolls and the reopened vaults' exits are gated together too,
2026-12-14 (`tx.rs::verify_signed_roll_setup_pair`, 1 test — 92
Rust total): a roll is the reopened vault's funding transaction
(output 0 is the new `2 * C` aggregate output), so the funding
invariant — never fund the 2-of-2 without its exits pre-signed
against that exact outpoint — applies again at the roll. The
roll pair gate returned the reopened terms but never saw their
setups, and the setup pair gate accepted any distinct
outpoints, so reopened grids pre-signed against each other's
roll output, or against the withdrawal output instead of the
reopened vault, passed every gate (reproduced: both pair gates
pass on the swapped binding). Both reopened vaults share one
aggregate key — only the amount differs (202,020 vs 218,180
sats at the +10% step) — and the BIP 341 sighash commits to
the prevout amount, so every reopened CET and refund would
fail at consensus with the rolled collateral locked and no
protocol exit. The combined gate runs the roll pair gate,
binds each reopened setup to output 0 of its own leg's roll
transaction, and runs the setup pair gate against the reopened
terms the rolls re-derive, returning both reopened terms —
checked before either roll is broadcast.

Oracle-nonce freshness across generations is gated too,
2026-12-14 (`tx.rs::verify_signed_roll_setup_pair_fresh`, 1 test
— 93 Rust total): the setup pair gate compares only the two
reopened legs, so a reopened vault re-announcing the settled
generation's oracle nonce point passed every gate (reproduced:
the roll+setup pair verifies with the settled generation's
nonces). Settling the reopened vault would reveal a second
attestation secret under one nonce — the outcome message binds
a different vault id, so the challenges differ — and
`x = (s_1 - s_2) / (e_1 - e_2)` would recover the oracle key,
letting anyone attest any outcome for either reopened vault;
the WP3 used-nonce registry would instead refuse the second
reveal and strand the reopened vault on its refund timelock.
The fresh gate takes every earlier generation's announced nonce
points (both legs, every roll so far), refuses any repeat in
either reopened leg — conservatively, even under a different
oracle key, since a fresh nonce is always available — and then
runs the roll+setup pair gate, checked before either roll is
broadcast.

Party-pubnonce freshness across generations is gated too,
2026-12-14 (`tx.rs::verify_pubnonce_pair_fresh`, 1 test — 94
Rust total): the pubnonce pair gate compares only the four
sets of one generation, so the settled generation's round-1
message replayed into the reopened setup — a restored backup,
a reused seed, the counterparty handing back the old set —
passed every gate (reproduced in the test: the pair gate alone
passes the replayed set). The reopened CETs bind a different
vault id, funding outpoint, and sighashes, so the second
partial under one secret MuSig2 nonce would solve for that
party's secret key, letting whoever recovers it co-sign any
CET, refund, or roll alone. This is the party-side twin of the
oracle-nonce freshness gate, checked at round 1, before either
reopened session signs — by setup time the partials already
exist and the leak has happened. The fresh gate takes every
earlier generation's round-1 nonces (both parties, both legs,
CET steps and refunds), refuses any repeat whoever used it
before and any malformed registry entry, then runs the
pubnonce pair gate.

Oracle-nonce freshness now also guards opening a fresh pair,
2026-12-14 (`tx.rs::verify_presigned_setup_pair_fresh` +
`verify_funding_psbt_setup_pair_fresh` +
`verify_final_funding_setup_pair_fresh`, 1 test — 95 Rust
total): the freshness gate above sat only on the WP6 roll path,
so a brand-new pair opened after the previous one settled
without rolling, re-announcing the settled vault's oracle
nonce — a restored oracle backup, a reused announcement, an
operator handing back the old setup — passed the setup pair
gate and both funding+setup pair gates (reproduced in the
test). The key-recovery argument is the roll gate's: the new
vault's outcome message binds a different vault id, so its
attestation would reveal a second secret under one nonce and
recover the oracle key, or the WP3 registry would refuse the
second reveal and strand the vault on its refund timelock. The
fresh gates take every earlier generation's announced nonce
points (both legs, every opening and roll so far), refuse any
repeat in either leg — conservatively, even under a different
oracle key — and then run their stage's pair gate, at setup,
before either wallet signs, and before either funding
transaction is broadcast. The roll gate now shares the same
reuse check.

The refund locktime is now bound to the terms, 2026-12-14
(`tx.rs::refund_tx`, 1 test — 96 Rust total): only a zero
`refund_locktime` was refused, so a locktime at or before
maturity — or a block-height locktime below 500,000,000 that
the chain had already passed — built, co-signed, and verified
(reproduced in the test). The refund was then broadcastable
from the moment of funding, and the party the price had moved
against could unwind at par and race the attested CET instead
of settling. dlcspecs puts the refund well after the expected
attestation, and the expected attestation here is maturity, so
the locktime must be a Unix timestamp strictly after
`terms.maturity`; height locktimes refuse outright, because
this crate is offline and no height can be proven to sit after
maturity, while a timestamp compares directly against the
terms. The gate sits in `refund_tx`, which every signing,
received-refund verification, completion, and setup-storage
path rebuilds through. The regtest rehearsal moved with it:
mocktime anchored at the terms' `created_at`, refund locktime
at maturity plus one hour, clock advanced past it for the
refund leg, 36/36 checks.

The reopened vault's creation time is now bound to the roll,
2026-12-14 (`tx.rs::reopened_terms`, 1 test — 97 Rust total):
`reopened_created_at` is not committed in the roll transaction
and was checked only for a fresh vault id, so a roll could
reopen the vault in 1985 (`created_at` 500,000,000, reproduced
in the test). Its maturity and a refund locktime one second
after it both sit decades in the past yet pass the refund gate
above, so the reopened refund was broadcastable the moment the
roll confirmed and the losing party could unwind at par. The
Python ledger already refuses a successor predating the
attestation and a roll that is not due; the Rust builders,
signers, and receiving gates now refuse the same shapes from
the terms alone (whitepaper sections 3.2/9): the successor
cannot predate the settled vault's creation, and inside the
+-30% band, where a roll is due only at maturity, it cannot be
created before maturity either. Trigger steps (-30% top-up,
+30% withdrawal) stay early-rollable. Honest limit: the crate
has no attestation time, so a trigger successor dated at the
settled vault's creation but executed at maturity still passes
here — the ledger's signed-at gate remains authoritative for
that gap.

The refund locktime window now has a ceiling as well,
2026-12-14 (`tx.rs::refund_tx`, same test extended — 97 Rust
total): the maturity gate above bounded the locktime only from
below, so a locktime ten years past maturity built, co-signed,
and verified (reproduced in the test). The refund is the only
exit when the oracle goes silent, so that shape locked both
collaterals for a decade with no protocol exit in between. The
locktime must now sit in (maturity, maturity + 7 days] — one
more vault cycle (`REFUND_LOCKTIME_MAX_DELAY_SECONDS` in
`terms.rs`); the natural maturity-plus-a-grace-day locktime and
the regtest maturity-plus-one-hour shape stay legal. The gate
sits in `refund_tx`, which every signing, receiving, and
completion path rebuilds through.

The whole on-chain leg is now rehearsed on regtest, 2026-12-13
(`prototype/regtest/rehearse_wp5.py` + the `regtest_cet` example,
25 checks with the WP6 roll leg): a throwaway regtest bitcoind
funds the SATUSD vault
(222,222 sats), consensus itself rejects the step-120 (+10%) CET
adapted with the neighbouring step-121 attestation secret
(`mempool-script-verify-flag-failed`, invalid Schnorr signature),
and the correctly attested CET confirms paying user 101,010 /
HP 121,012 sats. The SATEUR vault (240,000 sats) then exercises
the refund path: non-final before its locktime, accepted at it,
confirmed returning 119,900 sats to each side with no oracle
attestation. A third leg rehearses the WP6 roll (see WP6 status
below). Both vaults share the test party keys, so both
funding outputs pay the same Taproot address — the Phase 1
shape; fresh keys per vault are a Phase 2 privacy question.
Regtest proves the shapes and witnesses under real consensus
rules; it proves nothing about Signet, which still waits for
faucet coins.

1. Fund both vaults from the two wallets (0.00231111 BTC per wallet
   collateral + fees) by signing the funding PSBTs above.
2. Let the oracle attest a settlement price; settle both vaults.
3. Compare on-chain payouts with `simulate.py` rows: user receives
   exactly the mint value in BTC at the attested price; HP receives
   the remainder. Tolerance: 1 satoshi, plus documented on-chain fees.
4. Record every transaction id in the ledger and verify each one
   through the public API (the local node cannot see them while
   unsynced).

**Acceptance:** both vaults settle on Signet; payouts match the
simulation within 1 satoshi; every tx is inspectable via the public
API. This is the ROADMAP success criterion: every row in
WHITEPAPER.md §3.3 and §4.2 reproduces on Signet.

### WP6 — Cross-rate and roll demonstration

**Status: cross leg done on Signet 2026-12-15 (0.66 bps,
inside 0.5%); roll not due yet -- both vaults settled inside
the +-30% band (SATEUR step 100 par, SATUSD step 103), so
their rolls are due only at maturity (SATEUR epoch
1797938074, SATUSD 1797918628). The operator path now exists
2026-12-15: `wp5.py roll-plan` derives the exact HP top-up
(SATEUR: 500 sats = reopened 239,966 + 300 roll fee - user
119,984 - HP net 119,782; SATUSD is the withdrawal shape,
HP excess 2,784 sats) and `wp5.py roll-setup` (Rust
`wp5_setup roll-setup`) builds the signed roll plus the
reopened vault's pre-signed CET grid/refund under a fresh
oracle announcement, due-gated, top-up verified on chain
before any file exists (22 WP5 tests). Funding that exact
top-up is operator code too, 2026-12-15: `wp5.py
topup-setup` verifies the HP change UTXO on chain and builds
the PSBT paying exactly the planned amount to the HP payout
script (change back to the HP wallet), `record-topup` checks
the finalized tx against the plan satoshi for satoshi,
`broadcast --what topup` posts it, and `confirm-topup`
records it on the bound corroborated read, storing the UTXO
spec `roll-setup` then consumes by default (25 WP5 tests).
Live: the SATEUR 500-sat top-up was built from the HP change
of the EUR funding tx (9,632 sats), signed by the sfd-hp
wallet, recorded and broadcast via explorer A (txid
1096648d46e2bd131da24b3f6f04cd01a4395a18afc0725321704f2900e6b7e2,
fee 200 sats, change 8,932 sats back to the HP wallet;
corroborated in the mempool; `confirm-topup` recorded it
confirmed in Signet block 335277, 3 confirmations, three
sources agreeing). The withdrawal leg is operator code too,
2026-12-15: `roll-setup` used to refuse the SATUSD shape by
name, which would have stranded its maturity roll -- the
Rust driver gained `roll-withdraw-setup` (no top-up input,
exact HP excess back as output 1, secret-free verify gate),
`roll-setup` builds either shape and first proves both CET
payout outputs confirmed and unspent on chain, and
`broadcast --what roll` + `confirm-roll` close the path
(bound read: exact inputs/outputs per shape, reopened vault
output unspent; 26 WP5 tests). Only the maturity rolls
themselves remain (2026-12-22); the roll
leg is rehearsed on regtest 2026-12-13** (`prototype/regtest/
rehearse_wp5.py` leg 3, 25 checks total): SATEUR settles at grid
step 40 (−30%, P1 = €58,333.33) paying user 171,429 / HP 68,371
sats net of the 200-sat CET fee, and the roll transaction spends
both payout outputs plus an HP top-up UTXO into the reopened
vault's funding output (2 × 171,428 = 342,856 sats, confirmed).
Gross top-up is exactly 102,857 sats; the HP wallet outlay is
103,256 = 102,857 + 200 CET fee + 200 roll fee − the user's 1-sat
rounding excess (share 171,429 vs floor collateral 171,428, below
dust as change, so it rides into the roll fee). The cross-rate leg
still needs both vaults settled from one oracle round on Signet.
The roll transaction is now library code, 2026-12-13
(`tx.rs::roll_tx`/`sign_roll_tx`, 2 tests — 61 Rust total): until
then it existed only hand-built and hand-signed in the regtest
example, with the fee implicit in whatever top-up amount the
driver funded and a panic when the top-up came up short. The
builder re-derives the payout row and the reopened terms (same
parties/currency/mint, entry price the settled grid price), and
the top-up UTXO must carry exactly the satoshis still needed
after both payout inputs and the explicit roll fee — one satoshi
short or over, a top-up paying another script, a reused CET
outpoint, a zero roll fee, a reopened vault id equal to the
settled one, and the no-top-up withdrawal shape are all refused
by name; signing verifies each input's witness against its
sighash and refuses swapped/foreign secrets. The regtest example
now rolls through the library (25 checks still pass).
`funding_psbt`/`FundingInput` are also exported from the crate
root, like the verification gates before them. The withdrawal
shape that builder refused is now library code too, 2026-12-13
(`tx.rs::roll_withdraw_tx`/`sign_roll_withdraw_tx`, 2 tests — 63
Rust total): at the +30% trigger (step 160) the two payout outputs
(user 92,308, HP 147,492 net of the 200-sat CET fee) fund the
reopened vault (2 x 92,307 = 184,614) plus one HP withdrawal
output of exactly 54,986 sats = gross HP excess 55,385 + the
user's 1-sat rounding excess - 200 CET fee - 200 roll fee, the
same rounding treatment as the top-up shape. The withdrawal is
derived, never caller-supplied; the top-up shape, a zero roll
fee, a dust withdrawal, a CET fee above the HP share, an off-grid
step, and swapped/foreign signer secrets are refused by name.
Received-roll verification is library code too, 2026-12-13
(`tx.rs::verify_signed_roll`/`verify_signed_roll_withdraw`, 2
tests — 65 Rust total): the signers hold both secrets, so a party
handed a signed roll had no secret-free gate before broadcast,
unlike the CET set and the refund. The verifier re-derives the
agreed shape (terms, step, CET txid, fees, top-up or withdrawal)
and requires the witness-stripped transaction to equal the rebuilt
roll and every witness to be exactly one 64-byte
`SIGHASH_DEFAULT` signature verifying against that input's party
payout key; a one-satoshi shave folded into the fee, a redirected
reopened/withdrawal output, swapped user/HP witnesses, an unsigned
input, an extra witness item, and a 65-byte sighash-typed
signature are refused. One honest limit, pinned by test:
`reopened_created_at` is not committed in the transaction, so the
parties must agree it out of band, as the ledger does.
The withdrawal shape is now rehearsed on regtest too,
2026-12-13 (`rehearse_wp5.py` leg 4, 36 checks total): until
then it was library-tested only and consensus had never seen
it. SATEUR settles at grid step 160 (+30%, P1 = €108,333.33)
paying user 92,308 / HP 147,492 sats net of the 200-sat CET
fee; the two payout outputs alone fund the reopened vault
(2 × 92,307 = 184,614 sats) and the HP excess leaves as a
withdrawal output of exactly 54,986 sats = gross HP excess
55,385 + the user's 1-sat rounding excess − 200 CET fee
− 200 roll fee, confirmed paying the HP payout address. The
example runs the secret-free `verify_signed_roll_withdraw`
gate before emitting the hex, as a receiving party would
before broadcast. Both roll shapes are now consensus-proven
on regtest; Signet still waits for faucet coins.
Each party can now sign only its own roll inputs, 2026-12-13
(`tx.rs::sign_roll_as_party` / `sign_roll_withdraw_as_party`,
2 tests — 70 Rust total): the roll signers held both secrets,
so the real two-party exchange had no code path — a party
handed a half-signed roll could only trust it or refuse it.
The received transaction is re-derived from the agreed terms
and shape before anything is signed (a shaved or redirected
reopened/withdrawal output is refused, mirroring the funding
PSBT gate), the secret must match the terms' key for the
claimed role, own inputs must arrive unsigned (never signed
over), and a counterparty witness already present must verify
before this party adds its own next to it. Either order works
in both shapes, and the completed transaction passes the
secret-free `verify_signed_roll` /
`verify_signed_roll_withdraw` gate.

1. Settle SATEUR and SATUSD on attestations from the same oracle
   round; compute the implied cross (BTC/USD) / (BTC/EUR) and compare
   with the oracle's EUR/USD. Pass: within 0.5% (§5 threshold).
2. Execute one manual roll on the SATEUR vault at the −30%
   early-roll trigger (or at 7 days, whichever comes first): close at
   P1 = 58,333.33, user keeps €100 (0.00171429 BTC), HP keeps €40
   (0.00068571 BTC, −60.0%), reopen at P1 with 0.00171429 BTC per
   side, HP tops up **0.00102857 BTC** from its own wallet. Verify the
   top-up amount on chain.

**Acceptance:** cross within 0.5%; roll executed with the exact
top-up the simulation predicts; no funds lost to rounding beyond 1
satoshi per leg.

### WP7 — Runbook, handover, and Phase 2 notes

**Status: runbook drafted 2026-12-12 (`prototype/runbook.md`) with
an executable preflight (`prototype/preflight.py`, 10 offline
tests); acceptance not claimed.** The runbook covers every command
that exists today (environment, funding gate, oracle round,
dry-run mint/settle/roll/cross-check, test suite) and marks the
on-chain WP5/WP6 steps PENDING with their exact blocker (faucet
coins; the funding PSBT builder is done 2026-12-13; signing and
broadcast are the first steps once coins arrive). `preflight.py` answers "can WP5 start?" in one command —
tools, funding gate, ledger replay, oracle-key presence (mode
0600, secret never read) — fail-closed, exit 0 only when ready,
3 when not. First live run 2026-12-12: not ready for exactly one
reason, both wallets at 0 confirmed sats (shortfall 241,111 each);
tools, ledger, and oracle key green. WP7 acceptance still needs
WP5/WP6 on chain plus a second operator repeating them.

- Runbook (`prototype/runbook.md`): every command, every address,
  every transaction id, the faucet procedure, the failure modes met
  and what fixed them — written so a second operator can repeat the
  run from scratch.
- Phase 2 notes: what the FROST 5-of-7 oracle must preserve from the
  single-oracle flow (attestation format, TWAP windows, outlier
  rule), the AMM first pool (SATEUR/SATUSD, hybrid design), SATBRL
  as the next currency — all as notes, not decisions. Rollup choice,
  BULL2, and the oracle-lag rule were decided by delegation on
  2026-12-15 (DECISIONS.md, reversible by the project owner); launch
  order stays open.
- Phase 2 stress-TWAP selection (2026-12-15, DECISIONS.md section 3):
  `prototype/oracle/stress_twap.py` is the pure selection engine —
  1-hour TWAP normally, last-15-minute TWAP when the within-hour
  BTC/USD move exceeds 20% (strict; exactly ±20% does not fire),
  circuit breaker read hour-over-hour on plain 1-hour TWAPs
  (whitepaper section 5: minting pauses 1 hour, settlement 6-of-7;
  the module only reports the flag). Integer-cents trigger
  arithmetic, fail-closed (`StressWindowDataMissing`, never a
  silent fallback to the 1-hour TWAP in a stress hour), EUR/USD leg
  and the 0.5% cross halt unchanged, 20 offline tests
  (`prototype/oracle/tests/test_stress_twap.py`; worked example:
  linear -30% hour $90,000 → $63,000 attests $66,375 over 900s,
  breaker not tripped until a second such hour). Not wired into
  signing: Phase 1 keeps the plain 1-hour TWAP, and wiring waits
  for the Phase 2 threshold oracle (the attestation format below
  now exists; `verify_round` still rejects any window but 3600s).
- Phase 2 attestation format v2 (2026-12-15):
  `prototype/oracle/attestation_v2.py` is the pure builder +
  validator for the threshold-oracle round. Premise: the v1 round
  cannot carry the decided Phase 2 rules — a signed 900-second
  stress window is rejected by v1, and a FROST aggregate under one
  group key proves nothing about signer count, so the whitepaper
  section 5 breaker rule (6-of-7 settlement) was unverifiable
  text. Each tier therefore gets its own FROST group key (normal
  5-of-7, stress 6-of-7, pinned in the vault terms under
  `oracle_set_id`, each with its own CET grid and outcome nonce);
  the tier is proven by which pinned key verifies, the label must
  match it, and a claimed `signer_count` is rejected. The window
  is judged against the keeper's own stress reading (900s exactly
  when stress fired, 3600s exactly when it did not — neither a
  calm-hour 900s nor a stress-hour 3600s books), the breaker
  pauses minting at any tier and requires the stress tier for
  settlement/roll-check, and the EUR/USD leg, derived cross, ECB
  anchor, source minimums and 0.5% halt carry over from Phase 1.
  Honest limits: the stress tier is a booking rule, not an L1
  lock (the normal grid stays spendable by five colluding
  oracles); no fallback 4-of-7 tier is defined for SFD — the
  whitepaper does not specify one, so adopting it stays an
  explicit design decision. A v2 round fails v1 verification and
  the reverse. Not wired into Phase 1 signing; per-tier CET grids
  are the remaining wiring.
- Phase 2 FROST DKG/signing (2026-12-15): `prototype/oracle/frost.py`
  is the signing half of the v2 wiring — a Feldman-VSS DKG (every
  participant deals, no trusted dealer, nobody holds the group
  secret; a bad deal aborts, there is no complaint round yet) and
  two-round signing with binding factors whose aggregate is an
  ordinary BIP340 signature under the tier's x-only group key over
  the SHA-256 of the round bytes, so v2 round verification needs
  no threshold-aware code. (Correction, same day: it does not
  complete a pre-signed CET — see the threshold DLC bullet below.)
  Per-share verification
  gives identifiable abort; nonce pairs are single-use and burned
  after round two (reuse across challenges would leak the share).
  Any 5 of the normal tier and any 6 of the stress tier sign; the
  two tiers hold distinct keys and a stress aggregate proves
  nothing under the normal key; below-threshold shares cannot
  aggregate into a verifying signature. In-process prototype only:
  no network transport between oracle operators yet.
- Phase 2 threshold DLC attestation / per-tier CET grids
  (2026-12-15): `prototype/oracle/threshold_dlc.py`. Premise, and a
  correction: a FROST aggregate signature cannot complete a
  pre-signed CET, because its binding factors make the aggregate
  nonce depend on the message and the signer subset, so it can
  never be the nonce point R announced before funding from which
  every adaptor point T_m = R + e_m*P is derived. The fix
  threshold-shares both secrets: per tier, one DKG for the tier
  key and a second, fresh per vault event, for the event nonce k
  (nobody holds either). The announcement publishes both even-y
  points, so each tier derives its own 301-point CET grid for the
  same vault (normal and stress grids are disjoint; four distinct
  key/nonce points, pinned together under `oracle_set_id`), and
  attestation shares z_i = lambda_i*(k_i + e_m*x_i) sum to
  s_m = k + e_m*x, which completes exactly that tier's CET for
  that outcome and also verifies as a BIP340 signature under the
  tier key. Per-share verification gives identifiable abort;
  each signer's nonce share burns on first use (a second share
  under one event nonce leaks the key share, so the one-shot
  discipline is load-bearing); below-threshold sets refuse before
  the burn; a normal attestation completes no stress CET and vice
  versa; a FROST round signature over the outcome message is
  tested to complete no CET. Honest limits: in-process only, no
  operator transport or DKG complaint round, announcement
  unsigned (parties pin it in the vault terms) and the stress
  tier is still a booking rule rather than an L1 lock. 8 offline
  tests (`prototype/oracle/tests/test_threshold_dlc.py`).
- Phase 2 two tier grids in the Rust crate (2026-12-15):
  `prototype/sfd-vault/src/oracle_set.rs` carries the pinned
  announcement pair for one vault event (normal 5-of-7, stress
  6-of-7; four distinct even-y key/nonce points, bound to the
  vault id, currency and maturity in the terms), derives each
  tier's 301-point adaptor grid, refuses non-disjoint grids, and
  computes `oracle_set_id` over canonical JSON byte-identical to
  the Python module (including Python `ensure_ascii` escaping),
  so the v2 price round and the vault terms pin the same bytes;
  a cross-language vector pins the set id and both step-100
  points in both test suites. `presign_oracle_set_cets` /
  `verify_presigned_oracle_set_cets` pre-sign and gate both
  grids over the same funding output; each tier signs from a
  domain-separated MuSig2 master seed (bound to the set id and
  tier), because the grids share vault, steps and CET
  transactions -- signing both from the raw master seeds would
  reuse every secret nonce across two adaptor signatures and
  leak both party keys. Each tier's attestation secret completes
  only its own grid's CET, and the receiving gate refuses the
  grids swapped, so the stress threshold cannot be downgraded at
  setup. Honest limits unchanged: announcement unsigned, stress
  tier a booking rule not an L1 lock, no operator transport or
  DKG complaint round, and the two-party session/setup wire
  formats still carry one grid (Phase 1 shape).

- Phase 2 two-party oracle-set setup / wire formats (2026-12-15):
  the two tier grids can now be co-signed the way the real setup
  runs -- each party holds only its own secret and the pinned
  oracle set. `begin_oracle_set_signing` /
  `OracleSetSigningSession::sign` /
  `aggregate_oracle_set_signatures` compose two Phase 1 sessions,
  one per tier, each begun from the domain-separated tier seed
  bound to the oracle set id and tier (signing both grids from
  the raw master seed would reuse every MuSig2 secret nonce
  across adaptor signatures and leak the party key); the refund
  is signed exactly once (the normal session's refund nonce and
  partial, the stress session's bundled refund partial dropped
  unpublished), counterparty nonce copies or repeats across
  either grid or the refund are refused at sign and aggregation,
  and swapped normal/stress counterparty sets or partials fail
  aggregation instead of producing a valid aggregate for the
  claimed tiers. The aggregated grids are byte-identical to
  `presign_oracle_set_cets` for the same master seeds, and
  aggregation returns only after
  `verify_presigned_oracle_set_cets` and `verify_signed_refund`
  accept. Wire/storage kinds 4-6 under the existing SFD1 magic
  (public nonces, partial signatures, pre-signed setup carrying
  both grids) bind vault id and `oracle_set_id` in the header
  (plus party role for kinds 4-5), decode exact-length and
  fail-closed (wrong magic/kind/vault/set id/role, truncated or
  over-long, invalid or cross-tier repeated nonce, bad scalar,
  swapped grids or tier keys, corrupted signature), and Phase 1
  kinds 1-3 bytes are refused by the new decoders and vice
  versa. 4 new Rust tests (108 Rust total). Honest limits
  updated: the two-party session/setup wire formats now carry
  both grids; remaining are operator transport and the DKG
  complaint round, the unsigned announcement, and the stress
  tier as a booking rule rather than an L1 lock.
- Phase 2 DKG complaint round (2026-12-15):
  `prototype/oracle/frost.py` now runs the DKG in explicit
  rounds instead of deriving every share inside one process,
  where a bad deal could not even be represented. Round 1
  broadcasts Feldman commitments plus a Schnorr proof of
  knowledge of the constant term (bound to dealer, threshold,
  participants and the commitment point); an invalid proof,
  identity commitment or wrong commitment count disqualifies
  the dealer publicly, no complaint needed. Round 2 shares are
  Feldman-verified by each recipient; an invalid or missing
  share becomes a public complaint carrying the received
  share. A complaint whose share verifies is provably false:
  the complainer is disqualified as dealer and keeps the valid
  share. Otherwise the dealer must broadcast the correct
  share; a verifying broadcast repairs the complaint and keeps
  the dealer qualified, an invalid or absent response
  disqualifies the dealer and excludes its whole contribution.
  The group key and every secret share sum qualified dealers
  only, and the DKG aborts when fewer than `threshold` dealers
  qualify -- under the fewer-than-threshold-corrupt assumption
  that guarantees at least one honest qualified dealer, so the
  stress tier (6-of-7) tolerates at most one disqualification.
  `dkg_with_transcript` returns the qualified set,
  disqualification reasons and complaint outcomes; both
  threshold-DLC DKGs (tier key and event nonce) inherit the
  round through `frost.dkg`. 12 new tests (18 FROST total).
  Honest limits: still in-process, no operator transport, and a
  missing-share claim cannot be proven without transport
  evidence (dealer broadcast repair or disqualification is the
  bound); this is Joint-Feldman, not GJKR -- the proof of
  knowledge blocks rogue-key cancellation, but a rushing
  dealer can still selective-abort and bias the group key, so
  key uniformity is not claimed; complaint reveals are bounded
  at one share per complainer per dealer, so an honest dealer
  leaks fewer than `threshold` shares. Remaining: operator
  transport, the unsigned announcement, and the stress tier as
  a booking rule rather than an L1 lock.
- Phase 2 signed announcement (2026-12-15): the announcement was
  the last unsigned Phase 2 object -- parties pinned both tier
  keys and event nonces in the vault terms, but nothing proved a
  tier's operators had endorsed the pinned points, so a substituted
  announcement was indistinguishable from a real one until
  attestation failed. Each tier now FROST-signs its own
  announcement in `prototype/oracle/threshold_dlc.py`
  (`sign_announcement` / `sign_oracle_set`,
  `verify_signed_announcement` / `verify_signed_oracle_set`):
  domain-separated canonical JSON (same canonicalisation as
  `oracle_set_id`), fresh signing nonces only -- the event nonce
  shares stay unburned and the one attestation still works after
  signing, tested -- per-share verification with identifiable
  abort, below-threshold/malformed signer sets refused before any
  session opens, and signing closed once any participant has
  attested. The wrapper carries no signer list, because an
  aggregate cannot prove one (the v2 round rejects `signer_count`
  for the same reason); it proves at least `threshold` operators
  endorsed exactly these points and terms. A signature whose R
  equals a pinned key/nonce point is refused on both sides
  (R == event nonce would leak the tier key against the
  attestation, R == tier key directly), and the set gate also
  refuses cross-tier R collisions and shared signature R.
  Tampered terms, swapped signatures or announcements between
  tiers, unsigned announcements and claimed signer lists all fail
  verification. Honest limits: in-process, no operator transport;
  the signature makes the announcement self-certifying but does
  not replace pinning in the vault terms (a threshold could sign
  two announcements for one event; only the pinned one funds);
  the stress tier remains a booking rule, not an L1 lock.
  Remaining: operator transport and the stress-tier booking rule.
  4 new tests (13 threshold-DLC total).
- Phase 2 operator transport (2026-12-15): RFC 9591 assumes FROST
  runs over authenticated channels and the DKG needs an
  authenticated, confidential channel per operator pair plus a
  broadcast channel, but every Phase 2 object still moved inside
  one process, so none of those assumptions existed in code. New
  `prototype/oracle/transport.py` is the envelope layer over an
  untrusted relay: a pinned roster maps operator ids to BIP340
  identity keys (`roster_id` hashes the whole roster), a session
  binds one protocol run to roster + purpose + context (for
  example the `oracle_set_id`), and every envelope is signed by
  the sender identity key over domain-separated canonical JSON
  covering roster, session, kind, phase, sender, recipient,
  sequence number, previous-envelope hash and payload -- a relay
  can delay, duplicate, reorder or drop, but cannot forge,
  retarget or alter, and a share cannot be attributed to an
  operator who did not send it. Identical redelivery is an
  idempotent duplicate; the same (sender, seq) or chain slot with
  different bytes is equivocation, recorded with both envelope
  hashes as evidence and refused. Confidential kinds (DKG
  private shares) must be encrypted to exactly one recipient --
  ephemeral secp256k1 ECDH, tagged-hash key derivation bound to
  the header, ChaCha20 (RFC 8439 block vector pinned in tests),
  encrypt-then-MAC HMAC-SHA256 verified before decryption -- and
  are refused in plaintext or as broadcast; broadcast kinds (DKG
  commitments, complaints, responses) are refused addressed to
  one recipient, so a dealer cannot show different commitments
  to different operators through this layer. End to end in tests:
  five operators broadcast FROST nonce commitments, collect them
  through their inboxes, send signature shares to the
  coordinator, and the aggregate verifies as BIP340. Honest
  limits: an envelope layer, not a network -- no sockets, relay,
  liveness or drop defence (FROST is not robust against
  non-cooperation anyway); identity keys are long-term with no
  rotation/revocation defined; the encryption composition is
  prototype-grade pure Python, not an audited Noise/TLS stack,
  which production should substitute as carrier while keeping
  the envelope binding; broadcast means addressed-to-all, not
  Byzantine agreement, with equivocation evidence as the
  complaint material. Remaining: wiring the DKG rounds
  themselves onto per-operator state (today the DKG still runs
  in-process and only signing is exercised over transport), a
  real carrier, and the stress-tier booking rule. 10 new tests.
- Phase 2 DKG over transport (2026-12-15): the DKG rounds now
  run on per-operator state over the transport envelopes (new
  `prototype/oracle/dkg_transport.py`), closing the previous
  bullet's remaining wiring item. Each operator holds only its
  own polynomial, its identity secret and the shares addressed
  to it; everything else arrives through its inbox: phase 1
  broadcast Feldman commitments plus the proof of knowledge,
  phase 2 one confidential share envelope per recipient,
  phase 3 broadcast complaints carrying the received share (or
  none for a missing, malformed or misdirected share), phase 4
  broadcast dealer responses. Phase closes are local deadlines,
  and finalization mirrors `frost.py` exactly from the messages
  that operator actually received: invalid proof of knowledge,
  identity/invalid commitment or wrong commitment count
  disqualifies the dealer publicly, a complaint whose carried
  share verifies is provably false and disqualifies the
  complainer as dealer, an unrepaired complaint disqualifies
  the dealer with its whole contribution excluded, fewer than
  `threshold` qualified dealers aborts, and a disqualified
  dealer stays a participant signer. Conflicting broadcasts --
  including a dealer equivocating commitments, caught as
  transport sequence/chain evidence -- disqualify the sender on
  signed evidence. Equivalence is pinned in tests: the same
  polynomials through the in-process DKG and through transport
  give the same group key and the same secret shares, and the
  resulting shares sign as ordinary BIP340. Adversarial tests
  cover bad-share repair, invalid and absent responses, false
  versus forged complaints, tampered and misdirected share
  envelopes, replay across tier sessions and into the wrong
  inbox, duplicate redelivery, and abort below threshold.
  Honest limits: absence cannot be proven -- a missing
  commitment, share, complaint or response at a deadline is
  indistinguishable from a relay drop, so repair and
  no-response disqualification are deadline rules, not proof of
  who lied, and a complaint carrying an invalid share is not
  proof the dealer sent it (the broadcast repair, with revealed
  shares bounded as before, is the bound). Broadcast is still
  addressed-to-all, not reliable broadcast or Byzantine
  agreement: a broadcast dropped to a subset makes operator
  views diverge (tested: a dropped complaint splits the
  qualified set) rather than silently agreeing on a wrong key,
  equivocation only disqualifies for operators who receive
  both envelopes, and an operator that never complains about a
  bad share cannot finalize instead of deriving a wrong share.
  Joint-Feldman selective-abort key bias remains, and there is
  still no carrier, relay or liveness. Enabling change:
  `bip340.py` scalar multiplication moved to Jacobian
  coordinates (as in `frost.py`, identical results, pinned by
  the BIP340 vector test), because affine inversion per step
  made one envelope verification take over a second and a
  DKG-over-transport run impractical to test. Remaining: a real
  carrier with phase timing/liveness, wiring the tier-key and
  event-nonce DKGs plus announcement signing onto this
  per-operator state end to end, and the stress-tier booking
  rule. 15 new tests.
- Phase 2 tier operator end to end (2026-12-15): the wiring
  item above is done (new `prototype/oracle/tier_operator.py`),
  so no object holds another operator's secret anywhere in the
  tier lifecycle. Each operator runs the tier-key DKG once per
  key epoch over transport and reuses that key share across
  events; per event it runs a fresh event-nonce DKG whose
  session context binds the full event terms and its finalized
  tier pubkey, then builds the announcement locally from its
  own two group keys -- identical announcements are the
  agreement check, and a dropped broadcast makes announcements
  (and therefore signing sessions) diverge visibly instead of
  silently agreeing (tested). Announcement signing is FROST
  over broadcast envelopes bound to announcement hash, signer
  set and attempt number: any operator aggregates with
  per-share verification against the DKG transcripts' public
  verification shares (now exposed by `dkg_transport.py`
  finalization, derivable from broadcasts alone), a bad share
  aborts identifiably, a failed attempt retries under a new
  attempt number with fresh nonces and dead shares replay into
  nothing, and conflicting payloads from one signer poison the
  session with the sender named rather than picking a winner.
  Attestation is one session per event bound to the signed
  announcement, outcome and signer set before anyone reveals;
  attesting before the announcement is signed locally, or with
  a below-threshold set, is refused without burning the nonce
  share, shares are broadcast so any operator aggregates the
  secret (a coordinator cannot withhold it), and an event_id
  is used at most once per operator. Both tiers run the full
  lifecycle in tests (normal 5-of-7, stress 6-of-7), including
  key reuse across two events with distinct event nonces.
  Honest limits: still no carrier/relay/liveness (envelopes go
  to the caller), broadcast is addressed-to-all not Byzantine
  agreement, and operator state is in-memory only -- nothing
  persists a key share, a burned nonce or a used event id
  across restarts, so persistence with burn-before-reveal
  ordering is required before any real deployment and is not
  claimed. Remaining: a real carrier with phase
  timing/liveness, operator-state persistence, and the
  stress-tier booking rule. 8 new tests.
- Phase 2 operator-state persistence (2026-12-15): the
  persistence item above is done (new
  `prototype/oracle/operator_state.py`, wired into
  `tier_operator.py` as `state_path`/`TierOperator.restore`).
  With a state path, the operator's one-shot state -- key
  share, used event ids and signing attempts, finalized event
  nonce share and announcement, signed announcement, and the
  burned attestation binding with the exact envelope revealed
  -- is one snapshot encrypted at rest under a key derived
  from the identity secret (never stored; ChaCha20 +
  encrypt-then-MAC, header bound as associated data), saved
  atomically at mode 0600 with file+directory fsync BEFORE the
  reveal it burns leaves the process (burn-before-reveal: a
  crash can lose a reveal, never un-burn it). A restarted
  operator cannot re-run a used event_id or signing attempt
  or reveal a second attestation outcome under one event
  nonce; re-opening the same binding re-issues the identical
  envelope bytes, and aggregation works after peers re-deliver
  their broadcast envelopes. What is deliberately not
  persisted dies on restart instead of resuming: an unfinished
  key/event DKG (that epoch/event is dead; new epoch/event_id)
  and an open announcement-signing attempt (retry under a new
  attempt with fresh nonces). One live operator per state file
  is enforced by a lifetime flock on a sidecar lock file;
  loading is fail-closed (symlink, non-0600 mode, tampering,
  wrong identity, relabelled header all refuse), and ceremony
  methods refuse to re-run after finalization. Honest limits:
  prototype-grade pure-Python crypto composition, no key
  rotation, and snapshot rollback to a backup copy revives
  whatever that snapshot had not burned (a monotonic
  generation counter is recorded for forensics; real
  deployment needs an external anchor or no backups), received
  envelopes are not persisted, and without `state_path` the
  operator remains in-memory only. Remaining: a real carrier
  with phase timing/liveness and the stress-tier booking
  rule. 3 new tests.
- Phase 2 emulated carrier with phase timing/liveness
  (2026-12-15): the carrier item above is done as emulated code
  (new `prototype/oracle/carrier.py`), per the only-us-and-code
  rule -- seven independent operators on a real network are a
  post-v1.0 deployment limit, never a v1.0 gate. Until now the
  only carrier was test-harness code delivering instantly, in
  order, exactly once. The emulated carrier routes the signed
  envelopes on a deterministic virtual clock (forward only):
  `run_phase` opens a deadline window, routes everything the
  operators produce, advances to the deadline, then runs the
  protocol phase closes, and reports who submitted, who stayed
  silent, what was dropped, and what is still in flight past
  the deadline. Fault injection is deterministic: per-link
  delay (reordering falls out of unequal delays), dropped
  links, duplicated deliveries, and partitions held until a
  heal time or an explicit heal. A delivery past its window is
  logged late and lands on an operator that already closed the
  phase, so a slow commitment disqualifies its dealer in that
  view and the announcement diverges visibly instead of
  silently agreeing (tested); a refused delivery is logged
  with its error and blocks nobody; per-operator liveness
  counters (submissions, deliveries, refusals, last-seen)
  report silence as evidence, never as a verdict. The full
  tier lifecycle -- key ceremony, event DKG, announcement
  signing with two operators silent in the share phase,
  attestation -- runs over it under delay/duplicate/reorder.
  Honest limits: one process, one shared virtual clock (no
  clock skew between operators), no sockets or TLS/Noise, no
  bandwidth limits, fault parameters chosen by the test rather
  than measured; a production carrier substitutes sockets and
  an audited secure channel under the same envelope binding
  and deadline contract. Remaining: the stress-tier booking
  rule. 5 new tests.
- Phase 2 stress-tier booking rule (2026-12-15): the booking
  item above is done (new `prototype/oracle/booking.py`).
  Until now `attestation_v2.validate_round_v2` could judge a
  signed v2 round, but nothing booked against the verdict.
  The keeper ledger pins each vault's oracle set first (both
  tier public keys under `oracle_set_id`; identical re-pin
  idempotent, different terms refused, booking against an
  unpinned vault raises and records nothing), then judges
  every attempt against the pinned keys -- never
  caller-supplied keys -- and appends it hash-chained, booked
  or rejected, so a normal-tier settlement presented during a
  breaker is preserved as audit evidence with the keeper's
  stress/breaker readings and failure list, not silently
  dropped. Rules enforced: the round's `oracle_set_id` must
  match the pin; during a breaker, normal-tier
  settlement/roll-check is rejected, minting is rejected at
  either tier, and a stress-tier settlement books; a round
  books once ledger-wide (replay across vault or purpose
  refused; a rejected attempt does not burn the round); mint
  and settlement each book at most once per vault, while
  roll_check repeats with distinct rounds. Entries store the
  full round, and `from_dict` re-derives the chain hashes,
  pin uniqueness and the whole booking evaluation per entry,
  so a forged "booked"/"rejected" label fails to load even
  with recomputed hashes. Honest limits: a policy rule for
  honest keepers, not an L1 lock (the normal CET grid stays
  spendable by five colluding oracles); stress/breaker
  readings are keeper-supplied context recorded for audit,
  not proven by the ledger; single-keeper in-memory ledger
  with no consensus, replication or persistence discipline,
  and the pin is not checked against on-chain vault terms;
  not yet wired into a mint/redeem engine. Remaining: that
  wiring (next Phase 2 slice). 13 new tests.
- Phase 2 emulated mint/redeem engine (2026-12-15): the
  wiring above is done (new `prototype/engine.py`). The
  engine owns one booking ledger plus its own hash-chained
  journal, and a transition applies if and only if its
  booking booked, priced by the booked round and nothing
  else: mint issues SATX supply against
  floor(mint * 1e8 / P0) collateral per side with the 0.10%
  mint fee recorded, redeem pays the nearest CET split with
  the 0.10% redeem fee off the user's leg and burns the
  supply, roll_check records price and roll-due and moves
  nothing. A rejected attempt (normal tier during a breaker,
  mint during the pause, replayed round) changes no balance;
  the booking entry is the audit evidence. Two pre-checks run
  before booking so a round is never burned by an attempt the
  engine cannot apply: redeem/roll-check of a non-open vault
  and a settlement price outside the CET range raise and book
  nothing. The journal stores the booking seq and round hash
  each transition consumed; `from_dict` re-judges the booking
  ledger, replays the journal recomputing every amount from
  the consumed round and pinned terms, and requires every
  booked booking entry to be consumed exactly once, so a
  booking made by bypassing the engine or a forged payout
  fails to load even with both hash chains recomputed.
  Honest limits: emulation in one process (balances are
  ledger numbers, no CET completed, nothing broadcast),
  booking remains policy not an L1 lock, one keeper with no
  consensus or persistence discipline, fees accrue with no
  recipient split (open Phase 2 decision), roll execution,
  forwards and the AMM not yet wired. Remaining: roll
  execution against the booked roll_check (next Phase 2
  slice). 12 new tests.
- Phase 2 emulated roll execution (2026-12-15): the engine
  now rolls. `Engine.roll` books purpose "settlement" against
  the old vault (it settles once, so single-use fits) and, iff
  booked, closes it at the nearest CET split and reopens a
  successor vault -- same currency, mint size, parties and
  pinned oracle set, fresh id and 7-day maturity -- at the
  attested price with floor(mint * 1e8 / P1) collateral per
  side, mirroring lifecycle.roll/WP6. Each side's CET share
  funds its new side: shortfall is that side's top-up (the HP
  top-up WP6 verifies on chain), surplus is excess credited
  back, so old total + top-ups = new total + excesses exactly.
  Supply is unchanged (continuation, no burn/reissue); both
  legs' would-be redeem/mint fees are recorded and neither is
  charged, because whether a roll charges them is still the
  open Phase 2 decision. During a breaker the roll follows
  the settlement rule (stress tier required, normal tier
  refused and recorded, no successor or pin created); it
  issues no new supply, so the mint pause is not applied to
  the reopening leg -- the emulation's recorded policy, not a
  whitepaper quote. Pre-checks before booking (non-open vault,
  existing successor id, price outside the CET range, roll
  not due at the +-30% trigger or maturity, zero reopening
  collateral) raise and burn neither the round nor the
  settlement single-use. `from_dict` replays rolls recomputing
  every amount and requires the successor pin to match the old
  vault's pinned oracle set. Honest limits: top-ups/excesses
  are ledger numbers (no party is proven to have paid, no
  CET/roll transaction built -- WP6 on chain stays Phase 1),
  booking stays policy not an L1 lock, one keeper, forwards
  and the AMM still not wired. Remaining: forwards/AMM slices
  and the fee-recipient/roll-fee decisions. 6 new tests.
- Phase 2 emulated hybrid AMM (2026-12-15): the section 4.5
  hybrid decided 2026-12-07 now exists as code (new
  `prototype/amm.py`), while WP6 on-chain rolls wait for the
  2026-12-22 maturity. One pool per pair, integer cents only,
  oracle rate an exact rational (quote cents per base cent).
  The CL sub-pool -- one a concentrated-liquidity AMM design-v3-style position over
  [centre / (1 + r), centre * (1 + r)] -- fills first, up to
  the range edge and no further (the hard stop against toxic
  flow); the remainder routes to the stableswap-style stableswap
  sub-pool (price-scaled balances, Decimal Newton, as in
  simulate.py). A swap is quoted whole first and is atomic:
  if the combined pools cannot fill it or the net output is
  below the caller's minimum, it raises and mutates nothing
  -- that refusal is the handoff to the mint/redeem backstop,
  which is not wired into the AMM in this slice. The 0.05%
  fee comes off the gross output, floored, into a recorded
  fee balance per currency with no recipient split (open
  Phase 2 decision). The stableswap amplification A and the
  CL range in bps are required constructor parameters with
  no defaults: A=100/A=1000 and 10 bps are shoot-out values,
  not adopted ones. `recentre(new rate)` rebalances the CL
  reserves to the new centre preserving pool value at the
  new rate, rounding dust floored into the quote fee balance
  so value is never created; the real withdraw/redeposit
  fees-exceed-cost guard (a crypto-swap precedent) is not
  decided and none is invented. Cross-check against
  section 4.5, replicating the shoot-out pool per sub-pool:
  CL slippage 0.111 bp at 10,000 EUR and 1.080 bp at
  100,000 EUR; stableswap 1.083 bp at A=100 and 0.111 bp at
  A=1000 (table: 0.11 / 1.08 / 1.08 / 0.11 bp). The journal
  records genesis terms plus hash-chained swaps/recentres;
  `from_dict` replays recomputing every amount, so a forged
  amount or fee fails to load even with hashes recomputed.
  Honest limits: one-process ledger balances, no rollup,
  token or real funds; a single CL position (real fragmented
  liquidity is worse, section 4.5); the oracle rate is
  caller-supplied, not yet bound to booked attestation
  rounds; LP shares and deposit/withdraw do not exist yet;
  the mint/redeem backstop is not wired. Remaining: bind the
  rate to booked rounds, wire the backstop, forwards, and
  the fee-split/A/range decisions. 18 new tests.

- Phase 2 bound AMM rate (2026-12-15): the pool centre is no
  longer caller-asserted. New `prototype/bound_amm.py` owns
  one booking ledger plus one hybrid pool, and genesis and
  every re-centring take their rate from a round booked for
  the new attestation purpose `amm_rate` -- during a breaker
  that purpose requires the stress (6-of-7) tier like
  settlement/roll_check, so the centre cannot move on the
  weaker attestation exactly when the breaker distrusts it.
  The rate is the exact rational of the round's settlement
  prices (EUR/USD: `btc_usd_twap_cents` /
  `btc_eur_derived_cents`, inverse pair swapped), so the AMM
  centre is consistent with CET settlement by construction;
  only EUR/USD and USD/EUR pools exist (a v2 round prices
  nothing else, width stays frozen). A rejected booking --
  normal tier during a breaker, replayed/stale round, wrong
  oracle set, bad signature -- leaves the pool completely
  unchanged and stays recorded as evidence; `amm_rate` is
  not single-use but a round still books once ledger-wide.
  Reserves, A and the CL range remain required with no
  defaults. `from_dict` re-judges the booking ledger,
  replays the journal recomputing the rate from each
  consumed round and every amount, and requires every booked
  `amm_rate` entry consumed exactly once, so a forged
  rate/amount fails to load even with hash chains recomputed.
  Honest limits: one-process emulation, booking is keeper
  policy not an L1 lock, single keeper, no rollup/token/real
  funds; the mint/redeem backstop is still not wired, and
  whether swaps pause during a breaker is undecided (swaps
  continue at the last booked centre; no pause invented).
  Remaining: wire the backstop, forwards, and the
  fee-split/A/range decisions. 15 new bound-AMM tests plus 1
  attestation-purpose test.

**Acceptance:** a reader who did not build the prototype can fund,
settle, and roll a vault by following the runbook alone.

## 6. Sequencing and effort

WP1 (faucet first — everything else waits for coins) → WP2 (CETs +
library evaluation) → WP3 (oracle) → WP4 (CLI + ledger) → WP5
(acceptance run) → WP6 (cross + roll) → WP7 (runbook). WP2's library
evaluation is the first real risk gate: if the library fails the
§3.3 vectors, WP2 expands before WP3 starts. WP3 and WP4 can overlap
once the CET format is fixed. No step needs the project owner except the gates
listed in §2 — and the faucet, which needs a browser, not a decision.

## 7. Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Faucet drought / per-request caps (25 requests per wallet at 10k sats) | Medium | Accumulate over days; a staking-protocol candidate alternative (3 requests per wallet); fallback scale US$ 10 / €10 (4 requests per wallet); never use mainnet funds or anyone else's coins |
| Local node never syncs (P2P egress blocked) | Certain on this VM | Public API for chain view + broadcast; node kept as wallet/signer; if egress policy changes, re-test sync before relying on it |
| Public API flakiness (explorer B timed out twice in one morning) | Medium | Two endpoints, both probed by the env check; never depend on one; record which endpoint verified each tx |
| Single-oracle trust (one key attests both legs) | High by design (prototype) | Stated as prototype-only everywhere; 5-of-7 FROST in Phase 2; divergence beyond 0.5% halts settlement |
| DLC library stale or wrong (`rust-dlc` unproven for SFD) | Medium | WP2 evaluates against §3.3 vectors first; go/no-go recorded before building on it |
| Manual-roll operator error (wrong P1, wrong top-up) | Medium | CLI computes the top-up and shows it before signing; ledger records every input; WP6 verifies the exact amount |
| Oracle price-feed error on one leg | Low–medium | Independent cross-check per leg (exchange median / ECB reference); 0.5% outlier rule; settlement halts on divergence |
| Scope creep into new currencies | Blocked by the 2026-12-09 bottleneck plan | Width frozen: no SATZAR or any other currency design until the Signet prototype runs |

## 8. Exit criteria (Phase 1 is done when all of these hold)

- [x] Both wallets funded from the faucet; test payment confirmed
      (241,111 confirmed sats each, distribution confirmed in Signet
      block 335210, 2026-12-14/15).
- [x] CET tables for SATUSD + SATEUR generated, matching `simulate.py`
      rows within 1 satoshi (WP2 crate, 2026-12-10 — 35 Rust tests
      after the CET builder landed 2026-12-11).
- [x] Single-oracle attestation service signs and verifies; attested
      prices match independent checks within 0.5% (WP3, 2026-12-11:
      cross divergence 0.11 bps on the first live round).
- [x] Both vaults funded and settled on Signet; payouts match the
      simulation within 1 satoshi (WP5 closed 2026-12-15: SATUSD and
      SATEUR settled on one oracle round, both CETs confirmed in
      Signet block 335268).
- [x] Implied SATEUR/SATUSD cross within 0.5% of the oracle EUR/USD
      (WP6 cross leg, 2026-12-15: 0.66 bps divergence).
- [ ] One manual roll executed with the exact HP top-up — **not due
      yet**: both vaults settled inside the ±30% band, so the WP6
      rolls fall due at maturity on 2026-12-22 (SATUSD epoch
      1797918628, SATEUR epoch 1797938074; SATEUR exact top-up
      500 sats, SATUSD withdrawal shape, DECISIONS.md §4).
- [ ] Runbook complete; a second operator can repeat the run
      (runbook drafted; second-operator repetition not yet done).
- [x] No mainnet transaction, no real funds, no private key material
      in the repo, in chat, or in any log (holds as of 2026-12-17;
      Signet test coins only).

## 9. Verification note

The numbers in this plan are verified, not asserted: `simulate.py`
exit 0 (149 asserts, including the prototype section),
`scripts/audit_currency_math.py` passes 167 independent Decimal
checks on the currency designs, and `prototype/sfd-vault` passes 35
Rust tests (CET tables for both vaults within 1 satoshi of
`simulate.py`, roll top-up within 1 sat, adaptor signatures
round-tripping on the +10% CET of both vaults, and the hand-rolled
CET builder signing the real BIP-341 sighash — sighash verified two
ways and pinned to the BIP 341 test vector, CET size measured 137 /
154 vB), `prototype/oracle` passes 30 offline tests (23 round service + 7 DLC announcement/attestation) with a first
live signed round verified 2026-12-11 (cross divergence 0.11 bps),
the WP5 funding PSBT builder passes 5 offline tests and the
refund transaction builder + setup co-signing pass 4, whole-grid CET pre-signing passes 2, odd-y oracle/nonce refusal and the Python-oracle pinned vector pass 2, CET completion passes 2, received-set verification passes 2, received-refund verification passes 2, refund completion passes 2, terms binding of builders/signers passes 2, roll builder/signer passes 2, withdrawal-roll builder/signer passes 2, received-roll verification passes 2, received funding-PSBT verification passes 2, terms-bound CET completion passes 1, per-party roll signing passes 2, two-party setup co-signing passes 3, setup wire/storage encoding passes 3, final funding-transaction verification passes 2, completed-CET verification passes 1, completed-refund verification passes 1, funding-pair gates pass 1, setup-pair gate passes 1, terms self-consistency passes 3, pubnonce-pair gate passes 1, WP5 pair-identity gate passes 1, roll-pair gate passes 1, completed-pair gates pass 1, funding+setup pair gates pass 1, completed-CET+roll pair gate passes 1, signed-roll+reopened-setup pair gate passes 1, cross-generation oracle-nonce freshness gate passes 1, cross-generation party-pubnonce freshness gate passes 1, fresh-pair oracle-nonce freshness gates pass 1, refund-locktime maturity+ceiling gate passes 1, backdated-reopened-vault gate passes 1 (97 Rust
total: per-side collateral + explicit fee shares, duplicate-UTXO
and dust-change refusals, output 0 fixed as the funding outpoint;
refund returns exactly `C` per side under an enforced locktime,
zero-locktime and dust refusals, locktime committed by the
signature),
and the WP4 lifecycle driver passes 67 offline tests (10 dry-run
mint/settle/roll, forged and stale rounds refused, ledger replay
and tamper detection, WP6 top-up exact; 14 read-only chain-view
funding-gate checks; 7 attested-mint, fee-accounting, roll-up
withdraw and WP6 cross-check tests, 2026-12-12; 4 oracle-pinning
tests, 2026-12-12; 1 spot-window-round refusal, 2026-12-12; 1
party-key validation test, 2026-12-12; 8 WP7 preflight tests; 2
mint-record re-derivation tests, 2026-12-13; 2 close-record
re-derivation tests, 2026-12-13; 2 pin-record/mint-provenance
re-derivation tests, 2026-12-13; 2 unknown-record/malformed-
shape tests, 2026-12-13; 2 exact-shape/unaudited-field tests,
2026-12-13; 2 roll-trigger/maturity-gate tests, 2026-12-13;
2 preflight ledger-soundness tests, 2026-12-13;
1 funding-gate identity test, 2026-12-13;
2 funding-payload consistency tests and 1 preflight
funding-identity test, 2026-12-13; 2 cross-endpoint corroboration
tests and 1 preflight cross-endpoint re-derivation test,
2026-12-13; 2 lone-endpoint corroboration tests and 1
preflight lone-source test, 2026-12-13).
Status synchronization (2026-12-17): funding and settlement on
Signet are **done** (WP5 closed 2026-12-15, both CETs confirmed in
block 335268) and the WP6 cross leg is done (0.66 bps); what Phase 1
has not done is the WP6 rolls at maturity (due 2026-12-22) and the
second-operator runbook repetition. Current counts, measured
2026-12-17 in this tree (historical counts above are dated records
of their day, not current totals): `scripts/audit_currency_math.py`
167 checks, 0 failures (run, exit 0); `simulate.py` exit 0 (run);
Python test discovery from the repo root counts 1115 tests in
`prototype/tests` and 501 tests in `prototype/oracle/tests`
(`prototype/tests` run in full 2026-12-17 at the hard-mode
integration 3: 984 ran, OK, 24 skipped; the 33 tests added since (A12 fee market 21 + B8 who-pays 12) run OK at hard-mode integration 5, no full re-run of all claimed here; integration 6 added the WP5 binary gate test and ran the touched oracle suites targeted, 24 OK; integration 7 added the 20 B10 capacity/pass-through tests (1018 + 20 = 1038; an import defect that made the new module fail only in full discovery was found and fixed there) and ran root 93 OK plus B10/funding/insurance-claim/who-pays targeted, 54 OK; integration 8 added A13 keeper-chain 13 + B10 wiring 15 (1038 + 28 = 1066, re-measured by discovery, both suites run targeted 28 OK) and the A15 cohort oracle tests (461 + 22 = 483, run targeted 22 OK; Rust 113 + 3 = 116 counted in source), no full heavy suite or regtest re-run claimed here; the B10 1.5x front then added 23 tests (1066 + 23 = 1089), run targeted with the economics wiring 38 OK, the touched engine/lifecycle/keeper/insurance/router/WP5 suites 248 OK (25 skipped) and oracle DLC 11 OK, no full Python re-run claimed; integration 9 then merged A8 (7 regtest-chain tests, 1089 + 7 = 1096, re-measured by discovery), B10 and the C4 manual, and ran targeted at integration: regtest-chain + 1.5x + economics wiring 45 OK, engine/lifecycle/keeper-chain/insurance/router/autoroll 190 OK, docs-sync re-run after the count fix, no full heavy Python or regtest re-run claimed; the oracle count is discovery,
with the touched threshold suites run targeted, 20 OK, and no full
oracle re-run claimed here; integration 10 then merged A15
(1096 + 19 = 1115 prototype, 483 + 18 = 501 oracle, re-measured by
discovery) with C6/C4 and ran targeted: oracle cohort 33 OK,
prototype cohort 19 OK, WP5 38 OK with the binary gate, root 93 OK,
docs-sync after the count fix; no full heavy Python suite or regtest
rehearsal re-run claimed); the Rust crate carries 138 `#[test]`
functions (131 + 7 A15 cohort; full `cargo test --offline` run
2026-12-17 on the merged integration tree: 137 lib + 1 bin passed,
0 failed). Nothing in this plan upgrades a
target to a result.

Count note, 2026-12-17 (tail fronts, DECISIONS 37-38; supersedes the
current totals above, which stand as their day's record): discovery
from the repo root on the merged tree counts 1128 tests in
`prototype/tests` and 507 tests in `prototype/oracle/tests`, the Rust
crate carries 142 `#[test]` functions, and the root suite is 98 tests.
Counts are not runs: at integration the root 98 ran OK, targeted
tail/lifecycle/engine 76 OK and cohort Python 26 OK; the complete
1128/507 suites and the regtest rehearsals were not re-run complete
on the new head, and the oracle's complete 501/501 run was on the
pre-tail head `c65e835` (`GATES_C7_C8.md`). Cohort-heavy suites belong
in release (about 293 debug CPU-seconds a full cohort setup against
38.5 in release).

Count note, 2026-12-17 (hard14/15 integration; supersedes the totals
above, which stand as their day's record): discovery from the repo
root on the merged tree counts 1132 tests in `prototype/tests` and
525 tests in `prototype/oracle/tests` (+6 threshold-tail attestation,
+12 early settlement), the Rust crate carries 146 `#[test]` functions
(+4 early settlement), the root suite is 107 tests, and
`prototype/regtest` carries 6 offline tests. Docs-sync is 123 checks.
Counts are not runs: the exact runs of this integration, and what was
not run complete on this head, are recorded in the dated addendum of
`GATES_C7_C8.md`. Design version stays 0.10.0; 35/37 = 94.6% beside
40.8% full vision, C7/C8 still open.

Count note, 2026-12-17 (hard16 cycle-2 integration; supersedes the totals
above, which stand as their day's record -- a parallel front had edited
the hard14/15 note in place to its own tree's 1145, restored here to the
merged 1132): discovery from the repo root on the merged tree counts 1201 tests in
`prototype/tests` (+9 router quote v2, +4 funding SSOT, +5 early keeper,
+36 fund L1, +14 grid v2, +1 grid-v2/quote-v2 seam test at integration)
and 525 tests in `prototype/oracle/tests`, the Rust crate carries 153 `#[test]` functions,
the root suite is 111 tests, and `prototype/regtest` carries 6 offline
tests. Docs-sync is 133 checks. Counts are not runs: the exact runs of
this integration, and what was not run complete on this head, are in the
cycle-2 addendum of `GATES_C7_C8.md`. Design version stays 0.10.0;
35/37 = 94.6% beside 40.8% full vision, C7/C8 still open.

Count note, 2026-12-17 (hard17 cycle-3 integration; supersedes the totals
above, which stand as their day's record): discovery from the repo root on
the merged tree counts 1237 tests in `prototype/tests` (+11 exit-only 301
route, +6 board keeper, +12 grid v2 early, +5 fund fee wiring, +2 seam
tests at integration) and 535 tests in `prototype/oracle/tests` (+10 early
transport), the Rust crate carries 163 `#[test]` functions, the root suite
is 111 tests, and `prototype/regtest` carries 6 offline tests. Docs-sync is
133 checks; fifteen regtest rehearsals plus one probe in the CI matrix (fund dispatch-only).
Counts are not runs: the exact runs of this integration, and what was not
run complete on this head, are in the cycle-3 addendum of `GATES_C7_C8.md`.
Design version stays 0.10.0; 35/37 = 94.6% beside 40.8% full vision,
C7/C8 still open.

Count note, 2026-12-18 (hidden-clients surface fixes plus M5;
supersedes the totals above): discovery counts 1250 tests in
`prototype/tests` (final adversarial +10, M5 cliff/band +2, missing
ledger +1), 535 tests in `prototype/oracle/tests`, 163 Rust
`#[test]` functions, root suite 113 tests. Parallel fronts may move
these again; the integrator re-measures. Design version bump is the
closing integrator's, not this slice's.

Count note, 2026-12-18 (final-corrections integration, DECISIONS 50-52;
supersedes the totals above): discovery from the repo root on the merged
tree counts 1265 tests in `prototype/tests` (the surface tree's 1250,
+14 fund final fixes, +1 malformed-entry isolation; all seven
reproduced-defect markers retired, zero remaining) and 538 tests in
`prototype/oracle/tests` (+3 early transport), the Rust crate carries
165 `#[test]` functions (+2 fund script derivation), the root suite is
113 tests, and `prototype/regtest` carries 6 offline tests. Docs-sync is
133 checks. Counts are not runs: the exact targeted runs, and the
complete suites still ahead on this head, are in the final-corrections
addendum of `GATES_C7_C8.md`. No version bump and no gate closure here;
35/37 = 94.6% beside 40.8% full vision, C7/C8 still open.

Count note, 2026-12-18 (hosted dispatches, design 0.11.1; supersedes
the totals above, which stand as their day's record): discovery from
the repo root counts 1266 tests in `prototype/tests` (+1 WP5
partial-recording refusal regression, the one real minor defect the
first properties dispatch caught) and 538 tests in
`prototype/oracle/tests`; Rust, root, regtest-offline and docs-sync
counts are unchanged. The dispatches themselves -- fund 24/24 hosted,
14/18 full grids green in seconds, four reds fixed, both workflows on
push now -- are in `docs/ci-and-verification.md` section 3. 37/37 of
the laboratory, beside 40.8% full vision, NOT a product; 0.11.x on
purpose, 1.0.0 reserved for independent operators, WP6 observed, and
real liquidity.

Count note, 2026-12-18 (speed round, design 0.11.2; supersedes the
totals above, which stand as their day's record): discovery from the
repo root counts 1269 tests in `prototype/tests` (+3 speed-round
regressions: deep-nesting refusal, rolled_from outcomes, _short
equivalence) and 539 tests in `prototype/oracle/tests` (+1
deep-nesting boundary regression); Rust, root, regtest-offline and
docs-sync counts are unchanged. Numbers, conditions and honest
limits in `docs/speed-round-2026-12-18.md`. 37/37 of the laboratory,
beside 40.8% full vision, NOT a product; 0.11.x on purpose.

Count note, 2026-12-18 (speed queue, design 0.11.3; supersedes the
totals above, which stand as their day's record): discovery from the
repo root counts 1280 tests in `prototype/tests` (+7 ledger
streaming/fail-fast regressions, +4 cap-ladder progress) and 539
tests in `prototype/oracle/tests` (unchanged); Rust, root,
regtest-offline and docs-sync counts are unchanged. The previous
head `ebe9502` passed all three hosted workflows (CI 50358861873,
Properties 50358861869, Regtest 50358861774), claimed for that head
only. Numbers and limits in the dated amendment of
`docs/speed-round-2026-12-18.md`. 37/37 of the laboratory, beside
40.8% full vision, NOT a product; 0.11.x on purpose; WP6 Signet
2026-12-22 dated observation unchanged.
