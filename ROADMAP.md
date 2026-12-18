# Satoshi Forex DEX — Roadmap (proposed)

## Phase 0 — Spec + simulation (now)

- Manifesto, whitepaper (EN + PT), architecture, risks, roadmap.
- `simulate.py`: multi-currency DLC vault + cross swaps + cost
  comparison. No funds, no testnet.
- `scripts/audit_currency_math.py`: independent Decimal cross-check of
  every derived number in WHITEPAPER.md §§3.5–3.14 (167 checks, 0
  failures, run 2026-12-17) — closes the divide/multiply error class
  that forced the SATSEK rate correction (BTC/SEK 4,586.98 → 491,881.50).

## Phase 1 — DLC prototype on Signet

- SATUSD + SATEUR vaults, single-oracle DLC, manual roll, 1 vault per
  currency, no real value.
- Prove the payout math and the cross-rate arithmetic on Bitcoin
  testnet.
- Success criterion: every row in WHITEPAPER.md §3.3 and §4.2
  reproduces on Signet.
- Status December 2026 (PHASE1_PLAN.md): WP1 environment green —
  tools installed (Bitcoin Core 32.1.0, Rust 1.100.1), node running at
  block 0 (P2P egress blocked on this VM; public Signet API is the
  chain view), wallets `sfd-user` / `sfd-hp` created and unfunded.
  Faucet coins are the immediate blocker (needs a browser). WP2 vault
  crate done (`prototype/sfd-vault`, 45 Rust tests incl. the WP5 funding PSBT builder and the timelocked refund transaction, 2026-12-13): CET tables for
  both vaults reproduce the §3.3 rows within 1 satoshi of
  `simulate.py`, manual-roll top-up 102,857 sats on the SATEUR vault;
  rust-dlc 0.8 evaluated (shared with SATD) — not a go — and the
  Schnorr adaptor-signature prototype is done 2026-12-10 (7 tests:
  both parties adaptor-sign the +10% CET of each vault, adapt with
  the oracle secret into a valid BIP-340 signature; the SATUSD
  signature does not verify on the SATEUR message). The hand-rolled
  CET builder is done 2026-12-11 (12 tests): funding output and CETs
  built on `rust-bitcoin`, the real BIP-341 sighash verified two ways
  and pinned to the BIP 341 test vector, adaptor-signed under the
  Taproot-tweaked aggregate key; CET size measured 137 vB unsigned /
  154 vB signed. WP3 oracle service done 2026-12-11
  (`prototype/oracle`, 23 tests): BTC/USD 1-hour TWAP, EUR/USD median
  of ECB daily reference + venue C/venue D live feeds, BTC/EUR
  derived with a 0.5% cross-divergence halt; first live round signed
  and verified (divergence 0.11 bps). WP4 lifecycle driver first slice done 2026-12-11 (`prototype/cli.py` + `lifecycle.py`, 10 tests): mint/status/settle/roll over a hash-chained append-only ledger, dry-run only — no transaction built or broadcast; WP5 funding/settlement still gated on faucet coins. Prototype scale US$ 100 /
  €100, funding need 0.00241111 BTC per wallet, all verified in
  `simulate.py` (149 asserts, exit 0). [Historical status at that
  date; superseded below.] Status update 2026-12-17: both wallets
  were funded (241,111 confirmed sats each, block 335210) and WP5
  closed on Signet 2026-12-15 — SATUSD and SATEUR funded, settled on
  one oracle round, both CETs confirmed in block 335268; the WP6
  cross leg is done (0.66 bps divergence) and the WP6 rolls wait for
  maturity on 2026-12-22 (DECISIONS.md §4). Current counts measured
  2026-12-17: audit_currency_math 167 checks / 0 failures (run);
  Python discovery 945 tests (`prototype/tests`) + 438
  (`prototype/oracle/tests`); the last full run, 2026-12-17 after the
  loop-branch integration, was 935 OK (24 skipped) and 431 OK, with
  later tests passed in their affected suites, no full re-run
  claimed here; Rust 113
  `#[test]` functions,
  counted in source. Dated counts elsewhere in this file are records
  of their day.

## Phase 2 — Threshold oracle + rollup testnet

- 5-of-7 FROST oracle with BTC/USD and EUR/USD crosses, auto-roll,
  mint/redeem on a ZK rollup testnet.
- First AMM pool: SATEUR/SATUSD. Public testnet, bug bounty.
- Add SATBRL next — the currency where the bank cost is highest and
  the advantage is easiest to measure. Design complete December 2026
  (WHITEPAPER.md §3.5, verified in `simulate.py`): PTAX settlement
  fix per BCB Resolution 45/2020, vault math at BTC/BRL 511,200,
  cost proof at USD/BRL 5.68 (bank R$ 53,676 vs AMM R$ 56,771.60).
  Oracle leg prototype done 2026-12-17
  (`prototype/oracle/brl_leg.py`, 18 offline tests, measured in
  `simulate.py`): PTAX-derived settlement/roll price (attested
  BTC/USD x PTAX USD/BRL, exact integer centavos -- R$ 511,200
  at the design rates) kept apart from the live BTC/BRL spot
  median that mint/redeem executes at, minimum 3 spot venues
  with the 1% median discard, PTAX reference leg required with
  a freshness bound, and the 0.5% cross-divergence halt between
  the derived fix and live spot. The oracle diversity review is
  recorded in the module header (PTAX dealer poll vs exchange
  venues, why PTAX alone cannot execute mint/redeem, residual
  lag/weekend/single-fix risks). Wiring into the attestation
  round done 2026-12-17: `oracle.build_round` takes optional
  PTAX (buy + sell micro rates + date; the leg binds to the
  exact midpoint, DECISIONS.md §20) and live BTC/BRL spot
  inputs and
  carries the leg as the round's `brl_leg` field, signed and
  verified field by field (`sign_round`/`verify_round`); a BRL
  halt (stale PTAX, fewer than 3 spot venues, divergence over
  50 bps) halts the round like a EUR halt, and a round without
  BRL inputs is byte-identical to the Phase 1 shape (13 new
  tests, `prototype/oracle/tests/test_brl_round_wiring.py`).
  Engine consumption done 2026-12-17: the v2 round
  (`attestation_v2.build_round_v2`/`validate_round_v2`) carries
  and judges the optional leg the same way, and the emulated
  engine (`prototype/engine.py`) opens BRL vaults and prices
  each transition off the booked round's leg -- mint/redeem at
  the live spot median (a mint's P0 is live), gap-settle,
  roll (closing CET and successor reopening) and roll-check
  at the PTAX-derived settlement price -- refusing a leg-less
  or malformed-leg BRL round before booking so it is not
  burned (9 new tests, `prototype/tests/test_engine_brl.py`,
  hand-computed literals at the design rates).
  Lifecycle/Rust widening done 2026-12-17: BRL joins
  `lifecycle.CURRENCIES` and the Rust currency set
  (`Currency::Brl`, tag byte 0x42 on both sides, vault-id
  cross-language literal pinned in both test suites), the
  dry-run lifecycle ledger mints SATBRL at the leg's live spot
  median and settles/rolls at the PTAX-derived fix (successor
  reopening at the fix), refusing a leg-less or malformed-leg
  BRL round before journaling, never falling back to the
  USD/EUR price; the WP6 cross-check stays USD/EUR-only
  explicitly and the WP5 pair gate refuses a BRL leg by name
  (10 new Python tests, `prototype/tests/test_lifecycle_brl.py`,
  plus Rust terms/oracle-set/pair tests). PTAX feed adapter
  done 2026-12-17 (`prototype/oracle/ptax_feed.py`, 20
  offline tests): parses the BCB Olinda OData
  `CotacaoDolarDia` response with Decimal (no float ever
  decides), converts both sides to exact micro-units
  (sub-micro precision refuses by name, never rounds),
  counts only the "Fechamento" (closing) bulletin when
  `tipoBoletim` tags are present, refuses disagreeing
  duplicate fixes and empty weekend/holiday payloads as a
  named no-fix, and returns exactly the
  `ptax_buy_usd_brl_micro` / `ptax_sell_usd_brl_micro` /
  `ptax_date` inputs `build_brl_leg`/`build_round` take;
  fetch is injectable-opener, and the Olinda contract
  was live-verified 2026-12-17 (2026-12-16 fix:
  cotacaoCompra 5.76850 / cotacaoVenda 5.76910, in the
  researched shape). Live BTC/BRL spot feed + attest
  wiring done 2026-12-17
  (`prototype/oracle/btc_brl_feed.py`,
  `attest --with-brl`, 26 new offline tests; fourth
  venue added same day, 33 tests in the file after the
  venue F swap below): four venues (venue E v4
  tickers, venue A market-data ticker/price, venue F v5
  market ticker -- `code` exactly the string "0",
  exactly one `data` row, `instId` BTC-BRL with
  `instType` SPOT, `last` decimal string -- and venue G
  REST v3 ticker/24hr -- public endpoint, `data`
  envelope with exactly one `btcbrl` row and nested
  `last_trade.price` string; venue I considered and
  rejected, winding down its Brazil exchange
  operations). venue H v3 was the third venue until the
  2026-12-17 live check answered HTTP 400 "Unknown
  OrderBook btc_brl" -- the book no longer exists
  there, leaving only three live venues, exactly the
  leg minimum with no redundancy -- so venue F, verified
  live the same day, replaced it. All four venue
  contracts and PTAX were live-verified 2026-12-17
  (venue prices around R$ 259.5k-260.6k, each in the
  fixture shape). Strict
  parsers (exact symbol/instrument, plain decimal-string
  price via Decimal, positive and below a plausible
  bound, duplicate rows and error envelopes refuse),
  `(prices, errors)` aggregation mirroring the BTC/USD
  spot fetch, and the PTAX adapter wired in with a
  bounded walk back over weekend/holiday no-fix days
  only (any other PTAX error propagates; a PTAX fetch
  failure halts the attest run with halt evidence and
  no signature, fewer than 3 spot venues halts inside
  `build_round`). Without `--with-brl` the attest CLI
  is unchanged. Honest limits: four venues against the
  leg minimum of three -- one venue failure still meets
  the minimum, two halt the BRL leg -- the venue and
  PTAX contracts were live-verified once, on
  2026-12-17, which is not a guarantee they stay as
  verified (the venue H removal is the proof), and
  counting venue names does not by itself verify
  operator independence. Signet SATBRL vault path prepared
  offline 2026-12-17 (`prototype/wp5.py` +
  `wp5_setup`): BRL joins the scaled-mint caps at the
  prototype scale (R$ 100 mint at the R$ 511,200 design
  rate = 19,561 sats/side), `plan` takes an optional BRL
  leg priced at the live spot median and reports the exact
  per-wallet shortfall against the funded USD/EUR wallets
  (11,061 sats at the design rates -- the BRL cap was not
  in the faucet sizing), every `wp5.py` subcommand and the
  Rust `wp5_setup` currency parser accept BRL as a
  separate vault (the WP5 pair gate still requires one
  SATUSD + one SATEUR and refuses a BRL leg), and the
  setup/complete records label the section 3.5 price
  sources (P0 live spot median, P1 PTAX-derived fix,
  operator-supplied -- this driver verifies neither feed).
  Still pending, honestly: actually funding and
  broadcasting a SATBRL vault on Signet (faucet coins plus
  the operator steps; no SATBRL vault has run on Signet),
  and the lifecycle ledger remains dry-run only. PTAX side decided
  2026-12-17 (DECISIONS.md §20, internal council): the leg
  binds to the exact midpoint of the PTAX buy and sell
  sides -- both required and named separately, a missing
  side or an inverted pair (buy above sell) halts/refuses
  by name, and a legacy leg carrying one ambiguous micro
  value refuses instead of being reinterpreted. At the
  design pair (buy 5.679660 / sell 5.680340, midpoint 5.68)
  the R$ 511,200 fix stands; either side alone would move
  it R$ 30.60 (0.60 bps) toward one vault party at every
  settle/roll.
- AMM shoot-out simulation complete (Dec 2026, WHITEPAPER §4.5,
  `simulate.py`): no design dominates — CL cheapest in-range but
  hard-caps, high-A stableswap drains at near-peg prices; hybrid
  (CL primary + stableswap fallback + mint/redeem backstop) DECIDED
  by the project lead 2026-12-07. First AMM pool will be built as the hybrid.

## Phase 3 — Audit + guarded mainnet

- 2 independent audits + formal verification of the payout and
  cross-rate formulas.
- Local preparation ahead of this phase (2026-12-16,
  `scripts/verify_payout_properties.py`): exhaustive property
  verification of the vault payout math (`prototype/lifecycle.py`)
  against the whitepaper section 3.2 specification computed
  independently in exact rational arithmetic -- 243,105 checks, 0
  failures, over entry prices from 1 cent to 10^15 cents/BTC,
  mints from 1 cent up, every CET step, and settlement prices
  across and beyond the [0.5x, 2.0x] range. Measured worst cases:
  peg error 0.5 sat when unclamped, exact-claim shortfall at the
  0.5x floor 1.98 sats (the collateral-floor bound is <2 sats),
  nearest-CET selection error 23.53 bps (half a step is 25 bps).
  Honest limit: property verification over a grid is not a formal
  proof and not an independent audit; both audits and any mainnet
  step remain future and owner-gated.
- Local preparation ahead of this phase, second part (2026-12-16,
  `scripts/verify_amm_properties.py`): exhaustive property
  verification of the hybrid AMM swap math (`prototype/amm.py`,
  CL + stableswap legs, 5 bp fee) as spec-level invariants from
  whitepaper sections 4.2/4.5 and DECISIONS.md sections 8-10, in
  exact rational arithmetic, with no AMM formula reimplemented as
  its own oracle -- 202,619 checks, 0 failures, over 20 pool
  configurations (balanced genesis-like at rate 1.08, imbalanced
  and one-sided reserves, tiny to large pools, rates 0.85-160.00,
  A 5-1000, CL range 10-200 bps) and amounts from 1 cent to 4x
  reserves, both directions; refusals counted separately.
  Measured worst cases: from a balanced pool gross output value
  at the oracle rate never exceeds input value (worst measured
  gain -0.04 cents), round trips from balanced and reachable
  post-whale/post-re-centring states never profit (best measured
  outcome -1 cent), splitting a swap gains at most 2 cents of
  flooring (bound attained), and pool oracle value never falls
  below genesis along swap sequences. Findings measured, not
  asserted away: an artificially imbalanced genesis pool (centred
  CL leg beside a heavily imbalanced stableswap leg, a state swaps
  alone cannot reach from balanced genesis) quotes the
  rebalancing direction up to 66.88 bps better than the oracle
  rate and a round trip there profits 262,344 cents -- cross-leg
  arbitrage, the known centre-lag/LVR exposure; and average price
  can improve with size by up to 4.59 bps when a growing trade
  exhausts the CL leg at its edge and routes to a stableswap leg
  still quoting near the peg. Honest limit: grid property
  verification is not a formal proof and not an independent
  audit; both audits and any mainnet step remain future and
  owner-gated.
- Local preparation ahead of this phase, third part (2026-12-17,
  `scripts/verify_insurance_properties.py`): exhaustive property
  verification of the insurance math (`prototype/insurance.py`:
  protocol roll fee, stability fee, gap-settlement obligation,
  per-holder haircut allocation, in-kind credit) as spec-level
  invariants from whitepaper sections 7/8 and DECISIONS.md
  sections 5, 12, 18, 19, in exact rational arithmetic, with no
  insurance formula reimplemented as its own oracle -- 240,372
  checks, 0 failures, over collateral from 0 to the whole BTC
  supply, stability rates across and beyond the 1-8% band,
  burned faces and attested prices over many orders of magnitude,
  and holder snapshots from 1 to 100,000 holders; refusals
  counted separately. Measured worst cases: every floor/ceiling
  rounding under 1 sat (haircut allocation within 0.99999 sat of
  the exact pro-rata share), deductible never above 50 bps of
  owed, haircut exact-sum with residual under the holder count
  (up to 50/51 of holders rounded up), splitting a holder gains
  at most 1 sat, in-kind credits conserve exactly, stay
  segregated per currency, move no sats and count zero.
  Findings measured, not asserted away: a lineage charged weekly
  is charged 53 times inside the first 365-day window (53 bps of
  a constant collateral in year one, settling to the long-run
  365/7 = 52.14 charges/year; DECISIONS.md section 5 states a
  52 bps/year ceiling); hourly stability accrual floors to zero
  on small vaults (100,000 sats of collateral at 3% collects 0
  over a year of hourly accrual vs 3,000 sats accrued annually;
  even at 1 BTC hourly accrual loses 4,080 sats/year to
  flooring); and at exactly p1 = 0.4975 x P0, where the exact
  arithmetic cancels, the three floorings leave a 2-sat gap
  shortfall on a 100,000,000-cent mint. Honest limits: grid
  property verification is not a formal proof and not an
  independent audit; both audits and any mainnet step remain
  future and owner-gated; a successful `draw_in_kind` needs a
  journaled gap obligation and is not exercised here (credit
  conservation and refusal atomicity are).
- Local preparation ahead of this phase, fourth part (2026-12-17,
  `scripts/verify_forwards_properties.py`): exhaustive property
  verification of the forwards math (`prototype/forwards.py`:
  required collateral, bounded cash settlement, +-30% roll
  trigger, open-terms validation) as spec-level invariants from
  whitepaper section 4.4 and the module's documented design, in
  exact rational arithmetic, with no forwards formula
  reimplemented as its own oracle -- 277,027 checks, 0 failures,
  over notionals from 1 cent to 10^12 cents, strikes across the
  [0.5, 2.0] attestation sanity range including odd micro
  values, inception BTC prices from 3 cents to 10^12 cents, and
  settlement spot/BTC legs inside, on and far beyond the
  [0.5x, 2.0x] DLC range; refusals counted separately. Measured
  worst cases: every ceiling/floor rounding under 1 sat, payouts
  never negative at exactly required collateral (the
  no-margin-call claim; the zero bound is attained at the
  spot-doubles/BTC-halves corner), conservation exact, the
  section 4.4 guaranteed amount exact inside the range,
  splitting a notional costs at most 1 sat per side of extra
  ceiling collateral. Findings measured, not asserted away: the
  capped guarantee is asymmetric -- as spot falls to zero the
  hedger keeps only ~half the locked amount, while at 10x the
  strike its total is 9x locked (the cap bounds the HP's loss,
  not the hedger's windfall); the pnl floor systematically
  favours the HP by up to <1 sat per settlement, which on a
  1-cent dust forward is half the total collateral changing
  hands on a 1-micro move (dust collateral is also up to
  40,000x the locked amount in sats at the 1-sat minimums);
  rolling through a combined move (spot 2.00, BTC halved)
  demands a hedger top-up of 853,333,334 sats, 3.56x its
  original posting on the EUR 100,000 example; and the pure
  math assumes validated inputs (zero inception price raises
  ZeroDivisionError, negative notional returns negative
  collateral, zero settlement BTC price is silently clamped).
  Honest limits: grid property verification is not a formal
  proof and not an independent audit; both audits and any
  mainnet step remain future and owner-gated; forwards launch
  in Phase 4, after spot is proven.
- Local preparation ahead of this phase, fifth part (2026-12-17,
  `scripts/verify_cap_ladder_properties.py`): exhaustive property
  verification of the per-currency supply-cap ladder
  (`prototype/cap_ladder.py`, the Phase 3 cap and Phase 4
  evidence scaling below) as spec-level relations between
  observed pre/post state from this roadmap and the module's
  documented design, with no transition function reimplemented
  as its own oracle -- 1,614,044 checks, 0 failures, over
  advance timing around both clean-period boundaries and the
  top tier for every currency, a depeg magnitude x duration
  grid around the >100 bps / >3600 s thresholds from fresh,
  promoted and draw-paused states, draw/post-mortem at every
  tier, `check_mint` supplies/mints around and far beyond every
  cap, all 8^5 length-5 event sequences (advance/draw/
  post-mortem/clean/boundary/disqualifying depeg) plus
  two-currency interleavings with replay of every reached
  journal, the malformed/non-monotonic refusal matrix, and
  single-field journal forgeries with the hash chain
  recomputed; 60,267 refusals counted separately. Measured:
  minimum genesis-to-top-tier time is exactly two clean
  periods (31,536,000 s = 365 days); the cap never decreases
  and promotion is exactly one tier only after a full clean
  period; exactly 100 bps or exactly 3600 s never
  disqualifies. Findings measured, not asserted away: a late
  advance discards clean time beyond one period instead of
  banking it, delaying the top tier second-for-second (a full
  period late, top at genesis + 3 periods); 182 daily near-miss
  depegs at exactly 100 bps lasting a day each never reset the
  clock (the threshold is a cliff, nothing accumulates below
  it), while one disqualifying depeg 1 s before promotion
  delays it by a full period minus 1 s; a draw pauses scaling
  but not minting (mints up to the cap still check true while
  paused, at the top tier too), a second draw while paused
  needs no second post-mortem, and a disqualifying depeg's
  duration is not added to the restarted clock; rechained
  derived-field forgeries (tier/clock/pause/cap/disqualifying,
  90 cases) all fail replay, but 8 of 64 rechained single-field
  input forgeries and rule-consistent structural alternatives
  (dropped middle depeg, duplicated clean depeg, cross-currency
  reorder) load as alternative histories, and a truncated
  prefix journal loads as the earlier state -- the hash chain
  anchors consistency, not history or length, against an
  external copy. One real defect found and fixed with a
  regression test: `from_dict` accepted `version=1.0` and the
  constructor accepted `genesis_at=True`/`1.0` beside a journal
  (Python equality), against the exact writer shape; both now
  require a true int. Honest limits: grid/sequence property
  verification is not a formal proof and not an independent
  audit; both audits, the immutable mainnet cap and any
  mainnet step remain future and owner-gated; draw/depeg/
  post-mortem facts and USD-equivalent supply are caller
  assertions.
- Local preparation ahead of this phase, sixth part (2026-12-17,
  `scripts/verify_cadence_properties.py`): exhaustive property
  verification of the three pure cadence judges
  (`prototype/recentre_policy.py`,
  `prototype/insurance_claim_policy.py`,
  `prototype/attributed_claim_policy.py`) as spec-level
  relations from DECISIONS.md sections 11, 15, 16 and 17 --
  monotonicity of due-ness in deviation, age, fees and
  claimable amounts, exact one-step flips at every boundary,
  reason precedence, zero never due, direction/scale
  invariance -- with no judge formula reimplemented as its
  own oracle: 523,381 checks, 0 failures, over every legal
  CL half-width, a deviation x centre-age x breaker grid at
  named half-widths, the fees-guard grid, and amount x rate x
  age grids for both claim shapes; 187 malformed-input
  refusals counted separately. Findings measured, not
  asserted away: at the narrowest half-widths the hard
  override sits below the floored soft trigger (19 widths,
  worst gap 14.25 bps, hard override at 0.75 bps), so a
  small drift is a hard override in normal operation yet a
  breaker hold inside a breaker, whose refresh keys on the
  soft trigger; at wide half-widths trigger and hard
  coincide (9,901 widths) and the soft reason never fires;
  the fees guard can defer a soft trigger for at most
  84,600 s, bounded by the max-age deadline; the roughly
  600 s age fuzz of section 15 moves each age boundary's
  step without softening it; a sub-cent claimable value
  (1/1,000,000 of a quote cent measured) reports a floored
  claimable of 0 yet is not "zero" and is due by asserted
  age; and the sats judge accepts any positive caller
  maximum age (1 s measured), so the cadence is exactly as
  strong as the caller's parameter. No defect found. Honest
  limits: grid property verification is not a formal proof
  and not an independent audit; both audits and any mainnet
  step remain future and owner-gated; the judges' inputs are
  caller assertions, the claim judges are advisory and gate
  nothing, and destination binding, keeper pay and the bound
  layer's partial enforcement are outside these modules.
- Local preparation ahead of this phase, seventh part (2026-12-17,
  `scripts/verify_router_properties.py`): exhaustive property
  verification of the swap router (`prototype/router.py`, the
  bound-AMM plus mint/redeem-backstop layer of whitepaper
  sections 4.1/4.2/4.5 and the section 10 breaker pause) as
  spec-level relations -- route choice (better net wins, tie
  to the AMM, caller minimum inclusive, no candidate means no
  route), backstop accounting identities with exact rational
  bounds on the 0.10% fees, the collateral floor and the CET
  range, monotonicity in redeem price, mint price, output
  mint size, caller minimum and hook-mode stability payable,
  exact one-step flips at the fundability, minimum, CET-range
  and zero-collateral boundaries, every pre-check refusal
  class, quote purity against a full state snapshot, and
  execution applying exactly the quoted route atomically --
  with no router formula reimplemented as its own oracle:
  212,804 checks, 0 failures, over the exhaustive route-choice
  grid, a redeem x mint price grid plus fine one-dimensional
  sweeps in both directions, an output-mint-size sweep, the
  stability-payable sweep and the malformed-input matrix;
  5,127 refusals counted separately. Findings measured, not
  asserted away: the backstop net is the output vault's fixed
  mint size at every presented cross (prices move only the
  leftover and fundability), and the leftover is not counted
  in route choice (87,363 sats, 0.74% of the redeem proceeds,
  at the base cross); raising the caller minimum can never
  promote the worse route (the choice flips AMM to none, or
  backstop to none, never between routes); quoting judges no
  signature, tier or freshness -- five mutated round fields
  price identically, and the booking judge at execution is
  what refuses them; hook fundability flips exactly at a
  payable equal to the plain leftover, one sat more refusing;
  and the price reader treats every non-USD currency as EUR,
  unreachable through the EUR/USD pool. No defect found.
  Honest limits: grid property verification is not a formal
  proof and not an independent audit; both audits and any
  mainnet step remain future and owner-gated; the booking
  rule, AMM swap math and CET split belong to their own
  modules and are checked here only through the relations
  the router's specification states about their outputs;
  balances are ledger numbers in one process, with no rollup,
  token, real funds or user wallet balances.
- Local preparation ahead of this phase, eighth part (2026-12-17,
  `scripts/verify_engine_properties.py`): exhaustive property
  verification of the mint/redeem engine (`prototype/engine.py`,
  the booking-wired open/mint/redeem/gap_settle/roll_check/roll
  layer of whitepaper sections 3.2/4 and DECISIONS.md sections
  5/10/19) as spec-level relations -- accounting identities
  (CET user + HP = vault total, gap whole collateral to the
  user with HP 0 and no fee, roll old total + top-ups = new
  total + excesses with supply unchanged and would-be fees
  recorded not charged, supply = sum of open vaults' mint
  sizes), exact rational floor bounds on collateral and the
  0.10% fees, CET grid relations (step 0..300, peg error
  within half a satoshi unless clamped, nearest CET within
  half a grid step), monotonicity in price and mint size,
  exact one-cent flips at the CET floor and cap (odd P0
  included: gap and redeem partition the prices), the +-30%
  roll triggers, maturity and the zero-collateral mint
  boundary, refusal atomicity (pre-check refusals book and
  journal nothing and burn no round; booking refusals are
  recorded and move no balance), the breaker/replay/
  single-use booking gates, BRL live-vs-settlement price
  selection, and journal replay with rechained single-field
  forgeries -- with no engine formula reimplemented as its
  own oracle: 49,562 checks, 0 failures, over mint
  price x size x currency grids, a redeem price sweep across
  [0.5x, 2.0x] of P0, gap/roll/roll-check grids, the full
  action x vault-status matrix, malformed-round and BRL-leg
  matrices, dense pre-check price grids, and 62 rechained
  journal forgeries; 47,080 refusals counted separately.
  Findings measured, not asserted away: gap recovery is
  always strictly below the peg face at the attested price
  (99.9999% of face one cent below the floor, 2% of face at
  1% of P0); the roll's would-be redeem+mint fees are about
  10x the 1 bp protocol roll fee, and the largest roll
  top-up is half the new total (at the CET floor, where the
  HP share is 0); roll-due is judged on the round's
  signed_at, not presentation time; pre-checks trust the
  presented price only to refuse early, never to apply, and
  a negative/zero price refuses pre-booking on redeem/roll
  but is a recorded booking refusal on mint/gap/roll-check;
  rechained derived-field journal forgeries all fail replay,
  but substituting another valid party key in the open entry
  (2 cases) loads as an alternative history -- the booking
  pin anchors the oracle set, not the party keys -- and a
  consistently truncated journal+booking prefix loads as
  the earlier state. One real defect found and fixed with
  regression tests: mint had no state guard, so a roll
  successor (open by continuation, its own mint single-use
  unconsumed) could mint a second time, doubling supply and
  producing a journal `from_dict` itself refused to reload;
  minting a non-unminted vault now refuses before booking.
  Two smaller defects fixed with it: the idempotent re-open
  path leaked `booking.BookingError` instead of
  `EngineError` (and a non-bytes party key leaked
  `TypeError`), and `from_dict` accepted `version=1.0`.
  Honest limits: grid property verification is not a formal
  proof and not an independent audit; both audits and any
  mainnet step remain future and owner-gated; balances are
  ledger numbers in one process, with no CET completed, no
  transaction built, no rollup, token or real funds; the
  booking rule is policy for honest keepers, not an L1 lock;
  fees accrue with no recipient split and top-ups are
  ledger numbers nobody is proven to have paid.
- Local preparation ahead of this phase, ninth part (2026-12-17,
  `scripts/verify_bound_amm_properties.py`): exhaustive property
  verification of the bound AMM (`prototype/bound_amm.py`, the
  layer binding the hybrid pool's oracle centre to booked
  `amm_rate` attestation rounds, whitepaper sections 4.5/5 and
  DECISIONS.md sections 8/10/11/14/15/16/17) as spec-level
  relations -- the centre rate as the exact rational of the
  round's settlement prices (reciprocal for the inverse pair),
  per-currency conservation across swaps, deposits,
  withdrawals, claims and re-centring conversions, fee
  decomposition into the decided split's outstanding slices
  plus keeper bucket/claimable plus re-centring dust, exact
  rational floor bounds on the 5 bp swap fee and the
  fees-accrued valuation, monotonicity of quote output,
  deposit shares and centre trust, exact boundary flips (the
  one-hour breaker centre age, the 30-minute minimum interval,
  the 24-hour maximum centre age, the 30-day claim age),
  refusal atomicity and classification (pre-check refusals
  book and journal nothing and burn no round; booking
  refusals are recorded and change nothing), and journal
  replay with rechained single-field forgeries -- with no
  bound-AMM formula reimplemented as its own oracle: 9,800
  checks, 0 failures, over genesis pair x scale x holder x
  keeper-term grids, a deviation x age re-centring grid,
  cadence and breaker boundary sweeps, quote amount sweeps in
  both directions, malformed-input matrices, a 120-step
  deterministic mixed sequence with invariants after every
  step, and 148 rechained journal forgeries; 478 refusals
  counted separately. Findings measured, not asserted away: a
  one-sided CL genesis applies; a spaces-only LP holder is a
  valid distinct identity (keeper_id validation is stricter);
  the largest keeper bounty on the grid is worth about 83.7
  quote cents against the 200 cap, bounded by the accrued
  bucket; the unattributed LP slice after claims is 1 quote
  cent of accumulator rounding; and inside the minimum
  interval at a 60 bp half-width the hard-override flip sits
  at EUR/USD 1.0851 against the 1.0801 centre. Four defects
  found and fixed with regression tests: `quote()` and
  `lp_shares()` leaked the pool's `AmmError` where every other
  bound-layer refusal is `BoundAmmError`, `from_dict` accepted
  `version=1.0`, and a float inside the stored pool label
  equalled the replayed int label so a non-writer shape
  loaded. Honest limits: grid property verification is not a
  formal proof and not an independent audit; both audits and
  any mainnet step remain future and owner-gated; balances are
  ledger numbers in one process, with no rollup, token or
  real funds; booking is keeper policy, not an L1 lock; keeper
  identity and breaker context are caller assertions, recorded
  rather than authenticated.
- Local preparation ahead of this phase, twelfth part
  (2026-12-17, `scripts/verify_policy_properties.py`):
  exhaustive property verification of the three policy-judge
  modules (`prototype/recentre_policy.py`,
  `prototype/insurance_claim_policy.py`,
  `prototype/attributed_claim_policy.py`, DECISIONS.md
  sections 11/15/16/17) on the angles the sixth part's
  decision grid does not reach -- adversarial malformed input
  at every parameter position (equal-valued type flips,
  bool for int, hostile `__repr__`/`__eq__`, 100,000-character
  strings, 5,000-digit ints) refusing whole with exactly the
  module's error type and a bounded message, judgement
  integrity (forged or type-flipped construction refusing,
  frozen/hashable/asdict round trip), exact rational floor
  intervals for the reported claimable and the
  cross-multiplied deviation identity, every legal CL
  half-width, exact one-step boundary flips, cross-judge
  relations, purity/refusal atomicity and huge-but-valid
  inputs -- with no judge formula reimplemented as its own
  oracle: 14,365 checks, 0 failures; 568 refusals counted
  separately. Findings measured, not asserted away: the
  section 16 threshold is exactly twice the section 17
  keeper threshold at the same shape; a narrow-pool breaker
  hold can sit 9.25 bps above the hard override (breaker
  branch precedes the hard check); the insurance judge's age
  is positional where the attributed judge's is keyword-only;
  a sub-cent claimable (1/1,000,000 of a quote cent) reports
  0 yet is due by asserted age; and 10**100000 sats is judged
  exactly with a bounded repr. Two defects found and fixed
  with regression tests: error messages rendered malformed
  values with a bare repr, leaking a hostile `__repr__`'s
  exception and ValueError on ints past the 4,300-digit
  string limit instead of the module's error (messages are
  now bounded and failure-proof, longest measured 116
  characters); and the judgement dataclasses accepted any
  field values, so a forged judgement travelled as if judged
  (construction now validates the spec shape, including a
  reason its own claimable/deviation contradicts, and repr
  is bounded). Honest limits: property verification is not a
  formal proof and not an independent audit; both audits and
  any mainnet step remain future and owner-gated; the
  judges' inputs are caller assertions, the claim judges are
  advisory and gate nothing, and destination binding, keeper
  pay and the bound layer's partial enforcement are outside
  these modules. Dated update, 2026-12-18: the entry above stands
  as its day's record, and the grid has since caught up to the
  audit P3 floor it helped find (the first hosted dispatch came
  back red on the stale script; `docs/ci-and-verification.md`
  section 3). Current grid: 14,376 checks, 571 refusals, 0
  failures; current finding in place of the old 9.25 bp one --
  with the 25 bp effective half-width floor the breaker hold ends
  at the 15 bp trigger and the hard override never falls below
  18.75 bp, so no hold sits trapped above the hard check.
- Supply cap US$ 100,000 equivalent per currency, in immutable code.
- Real BTC, real users, limited. SATUSD and SATEUR first.

## Phase 4 — Scale only on evidence

- Per currency: 6 months with no insurance-fund draw and no depeg
  >1% for >1 hour → cap US$ 1,000,000 for that currency. Another
  6 months clean → cap US$ 10,000,000.
- Any insurance draw pauses scaling for that currency until a public
  post-mortem.
- Forwards launch in this phase (7 / 30 / 90 days), after spot is
  proven.
- Cap-ladder evidence engine implemented locally ahead of this
  phase (2026-12-16, `prototype/cap_ladder.py`, 24 tests): the
  per-currency ladder above (US$ 100,000 → 1,000,000 → 10,000,000)
  as a standalone, journaled, replay-verified module. Labelled
  design choices where this roadmap is silent: "6 months"
  operationalised as half a 365-day year, the clean clock
  restarts at the post-mortem, one tier per promotion, and no
  demotion (none is specified, so none is invented).
- Cap ladder wired opt-in into the composed mint path ahead of
  Phase 3 (2026-12-16, `prototype/composed.py`, 15 tests): a
  handed-in clean-start ladder gates mint and the backstop mint
  leg on caller-supplied USD-equivalent figures, journaled and
  re-judged on replay against the ladder journal. This is
  prototype wiring only -- not the immutable mainnet cap of
  Phase 3, and neither audits nor mainnet are done or implied;
  both remain future and owner-gated.

## Phase 5 — Long tail

- SATJPY, SATGBP, SATCHF, SATCAD, SATAUD, SATNZD, SATSEK, SATNOK, SATMXN, then SATZAR,
  SATKRW, SATINR — in liquidity order, each with its own cap ladder
  and its own oracle diversity review.
- SATJPY design complete December 2026 (WHITEPAPER.md §3.6, verified
  in `simulate.py`): WMR 4pm London fix settlement, vault math at
  BTC/JPY 14,458,500, cost proof at USD/JPY 160.65 (bank ¥ 1,592,500
  = US$ 10,000 × TTB 159.40 − ¥ 1,500 fee, recalculated 2026-12-17 on
  the quoted board, vs AMM ¥ 1,605,696.75 — saving +¥ 13,196.75, kept
  visible on purpose). Prototype and oracle diversity review still
  pending.
- SATGBP design complete December 2026 (WHITEPAPER.md §3.7, verified
  in `simulate.py`): Bank of England daily spot rate settlement,
  vault math at BTC/GBP 36,538.46 on the live BTC level
  (US$ 47,500), cost proof at GBP/USD 1.30 (bank £ 7,453.26 vs AMM
  £ 7,688.46 — saving +£ 235.20, mid-range of the paper). First
  section priced at the live BTC level, not the US$ 90,000 design
  base used in §3.3–§3.6. Prototype and oracle diversity review
  still pending.
- SATCHF design complete December 2026 (WHITEPAPER.md §3.8, verified
  in `simulate.py`): SNB 11am rates settlement (computed from
  a commercial FX fix (BFIX)), vault math at BTC/CHF 40,660 on the live BTC
  level (US$ 47,500), cost proof at USD/CHF 0.856 (bank CHF 8,409.48
  vs AMM CHF 8,555.72 — saving +CHF 146.24). The franc is the
  currency that once moved ~30% in a day (15 January 2015 floor
  removal), the honest stress test of the ±30% roll band. Prototype
  and oracle diversity review still pending.
- SATAUD design complete December 2026 (WHITEPAPER.md §3.9, verified
  in `simulate.py`): RBA daily exchange rates settlement (4pm Sydney,
  table F11.1), vault math at BTC/AUD 72,232.36 on the live BTC
  level (US$ 47,500), cost proof at AUD/USD 0.6576 (bank
  AUD 14,826.64 vs AMM AUD 15,199.21 — saving +AUD 372.57, about
  US$ 245.00, the fifth-largest in the paper). First section priced
  at the bottom of its own 30-day range, falling 5% in a month while
  the RBA held its cash rate at an 18-year high of 4.85%. Prototype
  and oracle diversity review still pending.
- SATCAD design complete December 2026 (WHITEPAPER.md §3.10,
  verified in `simulate.py`): Bank of Canada daily exchange rate
  settlement (daily average, truncated mean of LSEG quotes 8:00–
  16:00 ET, published by 16:30 ET), vault math at BTC/CAD 67,716.00
  on the live BTC level (US$ 47,500), cost proof at USD/CAD 1.4256
  (bank C$ 13,771.00 vs AMM C$ 14,248.87 — saving +C$ 477.87, about
  US$ 335.21, the third-largest in the paper). First section settled
  on a daily average rather than a point-in-time fix, and the calmest
  month in the paper: a 30-day range of −1.06% to +0.90%. Prototype
  and oracle diversity review still pending.
- SATNZD design complete December 2026 (WHITEPAPER.md §3.11,
  verified in `simulate.py`): Reserve Bank of New Zealand B1 table
  settlement (WM/LSEG 2pm fix, published ~3pm NZ time), vault math
  at BTC/NZD 87,946.68 on the live BTC level (US$ 47,500), cost proof
  at NZD/USD 0.5401 (bank NZ$ 18,200.33 vs AMM NZ$ 18,505.83 —
  saving +NZ$ 305.50, about US$ 165.00, the seventh-largest in the
  paper). First section priced at its own 52-week low, 0.74% above
  the year's low, and the last of the G10 set designed before SEK and NOK.
  Prototype and oracle diversity review still pending.
- SATSEK design complete December 2026 (WHITEPAPER.md §3.12,
  verified in `simulate.py`): Riksbank/ECB rate settlement (ECB
  daily concertation ~14:10 CET, published by the Riksbank at
  16:15 — the Riksbank produces no fixing of its own, it
  republishes Frankfurt's), vault math at BTC/SEK 491,881.50 on the
  live BTC level (US$ 47,500), cost proof at USD/SEK 10.3554 (bank
  kr 102,664.00 vs AMM kr 103,502.22 — saving +kr 838.22, about
  US$ 80.95, the eighth-largest in the paper). The krona is the
  first section settled on a rate its own central bank does not
  produce, the only top-20 currency whose turnover fell in the BIS
  survey, and the second-widest 30-day range width in the paper at
  the time, behind the real (−5.73% to
  +0.80%). All ten G10 currencies are now designed (§3.13 SATNOK
  completes the set). Prototype and oracle
  diversity review still pending.
- SATNOK design complete December 2026 (WHITEPAPER.md §3.13,
  verified in `simulate.py`): Norges Bank rate settlement (daily
  middle rates based on market rates around 14:15 CET, published
  ~16:00 CET — the USD figure itself derived from the ECB
  concertation, EUR/NOK / EUR/USD, the same derivation as SEK),
  vault math at BTC/NOK 468,407.00 on the live BTC level
  (US$ 47,500), cost proof at USD/NOK 9.8612 (bank kr 98,340.00 vs
  AMM kr 98,562.69 — saving +kr 222.69, about US$ 22.58, the
  smallest in the paper). The krone is the first section where the
  bank beats the best fintech route (DNB's 0.28% margin is thinner
  than a consumer FX transfer service's 0.39% fee), and the last of the G10 set: all ten G10
  currencies are now designed. Prototype and oracle diversity review
  still pending.
- SATMXN design complete December 2026 (WHITEPAPER.md §3.14,
  verified in `simulate.py`): Banxico FIX settlement (average of
  wholesale quotes for settlement in 48 hours, announced from 12:00
  Mexico City time — the FIX determined 9 December is 19.7590 but
  settles obligations on 11 December, the slowest fix in the paper),
  vault math at BTC/MXN 974,951.15 on the 9 December BTC close
  (US$ 49,342.13), cost proof at USD/MXN 19.7590 (bank
  Mex$ 189,100.00 vs AMM Mex$ 197,491.21 — saving +Mex$ 8,391.21,
  about US$ 424.68, the second-largest in the paper). The peso is the
  first section priced at the day's close rather than a round live
  level, the first whose fix is a legally binding settlement rate
  with a two-day lag, and the second-widest 30-day range width in
  the paper, behind the real
  (−6.78% to +0.47%). Prototype and oracle diversity review still
  pending.
- No further scaling without a second audit after any material change
  to the oracle set, rollup, or DLC library.

## Gates (hard stops)

- No real BTC before 2 audits + formal verification.
- No currency launches without its own oracle diversity review.
- No forwards before spot has 6 clean months.
- Any insurance-fund draw stops scaling for that currency.
