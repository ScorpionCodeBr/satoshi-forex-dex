# Council record — audit economics (2026-12-17)

Adversarial council on the economics findings of the 2026-12-17 audit
(E1–E4, G1, P0-2, M1/M6/M7/M8/M10, TASK-16), held under the owner's
delegation: the council decides and records; prior council parameters
are not untouchable. This file is the economics front's deliverable.
It does **not** edit `WHITEPAPER.md` or `DECISIONS.md`; the integrator
records the ready-to-paste decision text in section 8 below. Live
economics are unchanged by this record: candidate code sits disabled
by default in `prototype/funding_curve.py`
(`ENABLED_BY_DEFAULT = False`), and nothing in `insurance.py` /
`engine.py` imports it.

Seats, recorded separately: **Proponent** (mechanism economics),
**Adversary** (risk and game theory), **Market seat** (would HP/LP
capital actually show up), **Holder seat** (user cost and peg
credibility). Verdicts use the owner's labels: ADOPT / ADOPT MODIFIED
/ REJECT / POST-V1.0 LIMIT.

## 1. Evidence: the ABM (TASK-16 / M10)

`scripts/abm_stress_sim.py`, Merton jump-diffusion daily steps, rolls
at 7 days / ±30%, reacting HP (top-up/ruin), BTC-held insurance fund,
TWAP-lag arbitrageur, LP against the DECISIONS.md §8 LVR anchor.
Deterministic: `python3 scripts/abm_stress_sim.py --seed 20261217`
exit 0, two runs byte-identical (text and `--json`). Seeds 20261217
and 20261218 pooled, 1,000 paths/seed/scenario (2,000 per scenario).
All amounts per 100 SATX supply. Scenarios are declared, not
measured: base μ=0%, σ=60%, jumps 6/yr mean −8%; bear μ=−40%, σ=70%,
jumps 10/yr mean −10%; bull μ=+60%, σ=55%. Conservation asserts run
on every path (HP+user payoff = collateral value; HP net =
Σ(payoff − lock) + funding).

Headline numbers (HP at live 3% funding unless stated):

| Metric (per 100 supply) | Base 2x | Base 1.5x | Bear 2x | Bear 1.5x | Bull 2x |
|---|---|---|---|---|---|
| Ruin (roll payoff 0) | 0.00% | 0.00% | 0.85% | 0.00% | 0.00% |
| Gross top-ups/yr, mean | 382 | 573 | 520 | 780 | 290 |
| Peak capital committed, mean / p95 | 198 / 354 | 347 / 582 | 271 / 505 | 457 / 807 | 145 / 245 |
| Net P&L mean / median / p5 | +1.9 / +2.4 / −221 | +1.6 / +2.4 / −333 | −80 / −82 / −358 | −121 / −124 / −538 | +121 / +120 / −87 |
| P(loss > initial lock) | 22.5% | 16.6% | 45.7% | 37.7% | 4.2% |
| Breakeven funding (mean) | 0.7% | 1.0% | 102.8% | 154.3% | −148.6% |
| Fund draws (start at 5% target) | 0.00% | 0.00% | 0.80% | 0.00% | 0.00% |

Sensitivity: base-scenario mean gross top-ups at 2x run 272 (σ=40%)
to 489 (σ=80%); the audit's cited SATD figures (~430% top-ups, ~35%
losing more than the initial lock) sit inside this model's range
under harsher parameters — directionally confirmed, parameter-
dependent in level. P(at least one −30% down-roll in a year): base
21.1%, bear 64.6%, bull 11.6%. Deterministic crash paths (rolls
protect the peg, HP absorbs): −50% over 7d → HP 2x net −114, top-ups
117, fund residual 0; −70% over 30d → net −209, top-ups 211, fund
residual 0. The fund is only reached by gaps, not by paths.

Instant gap from a fresh vault (fund at 5% target held in BTC, so it
falls with the gap; 50 bp holder deductible):

| Gap | 2x shortfall | 2x residual after fund | 1.5x shortfall | 1.5x residual |
|---|---|---|---|---|
| −50% | 0.0 | 0.0 | 0.0 | 0.0 |
| −55% | 9.5 | 7.3 | 0.0 | 0.0 |
| −60% | 19.5 | 17.5 | 0.0 | 0.0 |
| −65% | 29.5 | 27.8 | 0.0 | 0.0 |
| −70% | 39.5 | 38.0 | 9.5 | 8.0 |

Fund dynamics: decided income at declared churn/volume (10x
mint+redeem churn, 50x swap volume) is 1.86/yr per 100 supply
(0.60 stability share + 0.50 mint/redeem share + 0.50 swap share +
0.26 roll-fee share).
[Integrator correction 2026-12-17: this 1.86 omits the decided 20%
of the unallocated mint/redeem half; decided income is 1.96/yr per
100. The ABM runs below stay at the conservative 1.86. See
DECISIONS.md sections 21-22.] From empty it reaches the 5% target within one
year in only 0.8% of base paths (median coverage after 1y: 1.71);
at a flat BTC price the target takes ~2.7 years. (DECISIONS.md §8's
2.17-year figure implies a churn definition roughly twice ours;
the integrator should pin the definition.) Held in BTC, a fund at
target has median terminal coverage 5.76 base / 3.62 bear / 9.72
bull after one year — the "5% target" is itself a BTC position.

LP (E4): base case (FX vol 8%, volume 50x TVL, 50 bp range, 15-min
lag) LP fee yield 1.90% of TVL/yr after the 5% keeper carve, LVR
upper bound 1.56%, net margin **+0.34%/yr**. Negative at volume 10x
(−1.18%), FX vol 15% (−3.58%), 25 bp range (−1.22%) or 60-min lag
(−4.34%). One 500 bp centre-error event (~1.59% of TVL, audit E4)
erases ~4.7 years of base-case margin. With absolute volume fixed,
LP exit is self-stabilising only by shrinking TVL to the equilibrium
fraction printed by the simulator (0.24x at 10x volume, 0.35x at 15%
vol). No verdict was asked on E4; recorded observation: the
whitepaper claim that the LP bears "the same risk as holding either
token" is false under the project's own stress table and must be
corrected by the integrator; DECISIONS.md §8 reopening gates stand.

## 2. E1 framing — what the HP actually is

**Consensus.** The audit is right on path risk and wrong only in
framing. The HP is not insolvent in mean: at live 3% funding the
base-scenario mean year is +1.9 per 100 notional and the bull year
+121; ruin (payoff exactly 0) is rare (0% base/bull, 0.85% bear at
2x) because ±30% rolls intervene. What is true, and decisive, is
that the HP is **leveraged BTC equity with a liquidity covenant**,
not a yield product: mean gross top-ups of 382% of the initial lock
per year in the base scenario, peak committed capital p95 of 354
against a lock of 100, P(loss > lock) 22.5% base / 45.7% bear, and a
mean return on peak committed capital of ~1% at 3% funding. Funding
at any holder-tolerable rate is a sweetener on a directional BTC
view; it cannot be the compensation. In the bear scenario the
breakeven funding rate is 102.8% — no fee schedule makes a 2x long
whole in a −40% drift year, and pretending otherwise in the design
is how the peg gets promised on capital that will not be there.
Supply of HP capital will be procyclical. The design must price
that honestly (mint pause, supply shrink) instead of promising
continuity. Who pays for honesty: growth, in bear markets. Who pays
for the alternative: holders, in the crash.

## 3. P0-2 / M1 — kinked dynamic funding, weekly settlement

**Verdict: ADOPT MODIFIED.** Adopt the kinked shape and weekly
settlement; reject the audit's 30–50% segment; cap the curve at 12%
and let quantity (mint pause) adjust above the cap.

- **Weekly settlement: adopt.** It barely moves solvency (base mean
  gross top-ups 382.0 → 380.8 at 3%) because one week of funding
  (~0.05 per 100 at 3%) is two orders of magnitude below roll P&L
  swings (±60 at the trigger). Its value is cash-flow visibility and
  removing HP credit exposure to accrued-but-unpaid stability.
  Holder pays the same total, earlier.
- **Kink to 30–50%: reject.** At 30% funding the holder's all-in
  cost is 30.5%/yr (50.5% at the top knot) for a stablecoin — demand
  does not clear there, it leaves; and it still does not save the HP
  (bear net mean −58 at 30%, −42 at 50%; P(loss > lock) 40.4% /
  36.4%). In the endogenous-utilisation illustration the uncapped
  curve's median mean rate is 29.0% even in the *base* scenario
  (elasticity 0.8; 14.3% at elasticity 0.3 — the level is an
  illustration, the direction is not): capacity falls on ordinary
  down-rolls, utilisation pins near 100%, and the "emergency" rate
  becomes the normal rate. A fee nobody pays funds nobody.
- **Capped curve: adopt.** Knots (utilisation → rate on notional):
  3% up to 80%, linear to 12% at 100%, hard cap 12%; above 100%
  demand, mint pauses for the excess. At the cap the holder pays
  12.52%/yr all-in — already a distress price that rations demand —
  HP receives 9.6 (80% split retained), the fund 2.4/yr per 100
  supply, which also quadruples fund income exactly when coverage
  matters. Base-scenario HP net mean at 12% is +9.1, return on peak
  committed ~4.6%: still not a yield product, and must not be
  marketed as one (DECISIONS.md §2 constraint stands).
- **Utilisation must be authenticated, bonded capacity** per
  currency and leverage class (demanded notional / committed HP
  capacity), or the curve is gameable both ways: fake capacity
  suppresses the rate, fake demand inflates it. This ties M1 to the
  P0-4 authenticated-context front; the curve must not go live on
  caller-asserted utilisation.
- Rate is charged **on notional** in both leverage classes (see §4).

Who pays: the holder, up to 12.52%/yr at the cap; beyond that the
protocol pays in paused minting. Dissent (Market seat): cap at 15%
would retain more HP capital in stress; rejected because the holder
seat showed no evidence demand survives even 12%, and an unpayable
rate is not retention.

## 4. M6 — configurable HP leverage (1.5x class)

**Verdict: ADOPT MODIFIED.** Add a 1.5x vault class (HP lock 200 per
100 notional, floor −66.7%); make it the default for new/thin
currencies and whenever fund coverage is below 2.5% of supply; keep
2x available for mature currencies with fund at target. BULL2 is
issued per currency **and** class; classes never mix in one token.

Evidence: bear ruin 0.85% → 0.00% (2,000 paths), bear fund draws
0.80% → 0.00%, gap residual zero through −65% (2x: 27.8 at −65%),
−70% residual 8.0 vs 38.0. The 1.5x class is the only proposal
before the council that actually buys peg tail protection. Its cost
is capital efficiency, paid by HP supply: lock doubles, peak
committed mean 347 vs 198 per 100 supply (base), absolute top-ups
rise (573 vs 382 mean) though relative to lock they fall (286% vs
382%), funding yield on lock halves, and currency losses are larger
in absolute terms (bear net mean −121 on 200 locked vs −80 on 100;
as a fraction of lock, −60% vs −80%). P(loss > lock) improves
(base 16.6% vs 22.5%; bear 37.7% vs 45.7%). Mandatory 1.5x
everywhere was rejected (Proponent dissent recorded): in base/bull
conditions 2x ruin is ~0 in-model, and halving supply capacity per
unit of HP capital everywhere taxes growth for tail insurance that
mature, fund-covered currencies need less. Funding stays charged on
notional: charging it on the HP lock would double the holder's fee
in the 1.5x class and kill the class it is meant to protect.

Who pays: HP capital efficiency and, through thinner supply, holder
availability; holders and the fund collect the tail protection.

## 5. M7 — subordinated insurance tranche

**Verdict: REJECT as specified** (BTC-denominated staking tranche
absorbing gaps −50% to −65%, paid from mint/redeem fees). The
modified alternative is a POST-V1.0 LIMIT, below.

The arithmetic is fatal because the tranche is denominated in the
asset that gaps. To cover the residual after a fund at target, a BTC
tranche must be pre-funded at **43.8% of supply for a −60% gap and
79.3% for −65%** (it falls with the gap, so the requirement divides
by 0.40 / 0.35). Its proposed pay — the unallocated 50% of
mint/redeem fees — is 0.50/yr per 100 supply at 10x churn, a yield
of **1.14%** on the −60% tranche (0.23% at 2x churn) for first-loss
gap risk that loses 40% of tranche value in the event it insures.
No rational staker sells that insurance at that price; if the fee
share were raised to a fair premium, holders would pay it and the
fund/tranche distinction would collapse into a very expensive fund.
A currency-denominated tranche needs "only" 17.5% of supply for
−60% and yields 2.86% at 10x churn — still thin, and it reintroduces
exactly what the design exists to avoid: an issuer/custodian holding
non-BTC assets against the peg. E3's correlation point also stands
and must be corrected in the docs: per-currency funds do not isolate
the dominant risk, because every currency shares the BTC collateral
leg — ten currencies gapping −60% face aggregate shortfall 195
against aggregate post-gap funds of 20, the same ratio as one.

What covers the tail instead, in order: the 1.5x class (§4, zero
residual through −65%), the fund at target (covers a 2x gap only to
≈−51.5%: 99.5 = 205r), and a **stated-in-advance pro-rata haircut**
beyond that, which the whitepaper already promises and must now
quantify. POST-V1.0 LIMIT: revisit a tranche only with a non-BTC
collateral design that answers custody/issuer risk explicitly, or
if fee income grows an order of magnitude. Who would have paid:
tranche stakers, underpaid — which is why they would not come.

## 6. M8 — dynamic anti-TWAP-arbitrage fee (G1)

**Verdict: ADOPT MODIFIED.** Fee on mint and redeem equal to the
oracle-vs-spot divergence beyond a 100 bp threshold, slope 100%,
cap 2,000 bp, proceeds to that currency's insurance fund; plus a
mint pause (queue, not confiscation) while divergence exceeds 10%,
until the stress TWAP catches up. Symmetric in sign.

Evidence (mint-side extraction per 100 minted in the crash hour;
DECISIONS.md §3 divergences reproduced exactly: 17.65% at −30%/1h
TWAP, 5.08% at 15-min stress TWAP): arbitrageur net falls from
17.55 to **0.90** at −30% (1h TWAP) and from 4.98 to 0.90 (stress
TWAP); at −50% with stress TWAP, 11.01 → 0.90. The 20% cap alone is
insufficient at −50% on the 1h TWAP (net 13.23 remains) — hence the
>10% divergence mint pause; note the decided stress TWAP already
fires above a 20% hourly move, so the pause binds only in the
extreme tail or if the stress rule fails. Drain scale without M8:
minting 25% of supply in a −30% crash hour extracts 4.41 per 100
supply, ~the whole fund target. Honest-user cost in normal times is
near zero by construction of the threshold: divergence std 0.37% at
60% BTC vol, P(fee > 0) 0.69%, expected fee 0.001% per mint/redeem;
at 120% vol, 17.67% and 0.060%. Who pays: the stale-price taker;
the honest user in a genuine crash pays the fee or waits out the
pause — an explicit trade, compensated collectively because proceeds
go to the fund that bears the drain. Implementation condition: the
divergence input must be authenticated oracle data (spot leg and
TWAP leg from the threshold oracle), never caller-asserted, or the
fee itself becomes the manipulation surface. Candidate code:
`funding_curve.dynamic_divergence_fee_bps`, disabled by default.

## 7. E2 — BULL2 moral hazard and the omnibus pool (M2)

**Verdict: ADOPT MODIFIED.** Tradability is gated on the omnibus
pool; building the pool is a POST-V1.0 / Phase-2 limit. Until then
BULL2 stays non-tradable accounting (Phase-1 status quo), or
transfers only by novation at a roll boundary where the buyer posts
the lock and becomes HP of record. The current DECISIONS.md §2
wording — tradable claim, obligation stays with the seller — must
not ship as the final design.

The default incentive is exactly the top-up due at the roll, and it
is not exotic: 20 per 100 notional at r=0.90, 60 at the −30%
trigger, approaching 100 near the floor. A seller who has sold the
claim and retained the obligation gains that amount by defaulting
rather than honouring, before reputation. P(at least one −30%
down-roll in a year) is 21.1% base / 64.6% bear, and ordinary
down-weeks present smaller versions of the same choice ~weekly. The
market would price this default option into BULL2, so the token
would raise less capital precisely when HP capital is scarcest —
the opposite of §2's purpose. A bond alternative (seller posts
60–100 per 100 lock against top-ups) doubles capital like the 1.5x
class but buys no peg protection; rejected.

The omnibus pool internalises the obligation: BULL2 is a share of
pool NAV, the pool holds the DLC counterparty keys (threshold
co-signing), pays top-ups from pool assets, and token transfer
transfers the economics and the obligation together because both
live in the pool. Costs, stated plainly: (i) **reserve drag** —
maintaining supply through a simultaneous −30% trigger across all
vaults (the correlated case; diversification does not help) needs
top-ups of 60 per 100 notional; a BTC reserve must be 85.7 pre-crash
to be worth 60 after −30%, a currency reserve 60. But the pool need
not maintain supply: while r > 0.5 it can partially unwind, settling
users at peg from collateral (at the trigger: collateral 140, user
100, HP leg 40) — continuity is a policy choice, solvency is not at
stake above the floor. A continuity reserve target of ~30 per 100
plus a stated supply-shrink rule is the council's candidate, to be
priced in the Phase-2 design. (ii) **Run risk** — share redemption
must queue for at least one roll cycle and exit at post-roll NAV, or
holders front-run top-ups and recreate E2 inside the pool.
(iii) **Custody/governance** — threshold keys, NAV oracle, manager
discretion limits, contract risk: real complexity, real audit
surface, Phase-2 rollup prerequisite. Who pays: HP/token holders via
reserve drag and pool costs; holders gain continuity; the protocol
pays complexity. Adversary dissent recorded: novation-only transfer
might suffice without a pool; rejected as the end state because
novation at roll boundaries is illiquid exactly in stress, but
accepted as the interim rule above.

## 8. Ready-to-paste DECISIONS.md text (integrator records)

> ## 21. Audit economics council: capped kinked funding, 1.5x class,
> ## no BTC tranche, divergence fee, BULL2 gated on omnibus pool
>
> Decided 2026-12-17 by the adversarial economics council
> (proponent / adversary / market / holder seats) on the evidence of
> `scripts/abm_stress_sim.py` (TASK-16; Merton jump-diffusion, seeds
> 20261217/20261218, 2,000 paths/scenario; record:
> `docs/council-2026-12-17-audit-economics.md`). Phase 2 parameters;
> nothing here authorises mainnet or changes live Phase-1 economics.
> Candidate code is disabled by default in
> `prototype/funding_curve.py`.
>
> **Decision.** (1) The stability fee becomes a kinked funding curve
> on HP-liquidity utilisation, charged on notional, split floor-20%
> insurance fund / remainder HP, settled weekly at each roll: 3% APY
> up to 80% utilisation, linear to a hard cap of 12% at 100%; excess
> demand pauses minting instead of raising the fee. The audit's
> 30–50% segment is rejected: at 30% funding the holder pays
> 30.5%/yr and the bear-scenario HP still loses 58 per 100 notional
> in mean (breakeven funding 102.8%); no holder-tolerable fee makes
> a 2x long whole in a bear year, so quantity adjusts, not price
> without bound. Utilisation is authenticated, bonded HP capacity
> per currency and leverage class, never caller-asserted.
> (2) A 1.5x vault class (HP lock 200% of notional, floor −66.7%)
> is added, default for new/thin currencies and whenever fund
> coverage is below 2.5% of supply; 2x remains for mature currencies
> with fund at target. In simulation the 1.5x class takes bear ruin
> 0.85% → 0.00%, bear fund draws 0.80% → 0.00%, and gap residual to
> zero through −65% (2x: 27.8 per 100 supply), at the cost of double
> HP lock and halved funding yield on lock. BULL2 is per currency
> and class. (3) No BTC-denominated subordinated insurance tranche:
> covering a −60% gap residual requires pre-funding 43.8% of supply
> in the asset that gaps, paid 1.14% at 10x churn from the
> unallocated mint/redeem half — insurance nobody will sell at that
> price. Tail cover is the 1.5x class, the 5% fund (which covers a
> 2x gap only to ≈−51.5%), and the stated pro-rata haircut beyond.
> Per-currency funds do not isolate BTC-gap risk and the docs must
> stop implying they do. (4) A divergence fee on mint/redeem claws
> back oracle-vs-spot divergence beyond 100 bp (slope 100%, cap
> 2,000 bp, proceeds to the insurance fund, symmetric), with mint
> paused while divergence exceeds 10%: arbitrageur net in a −30%
> crash hour falls 17.55 → 0.90 per 100 minted, expected honest-user
> cost 0.001% at 60% BTC vol. The divergence input is authenticated
> oracle data. (5) BULL2 tradability is gated on the omnibus HP pool
> (token = pool NAV share, pool holds DLC keys and pays top-ups,
> redemption queued ≥1 roll cycle at post-roll NAV); until the pool
> exists BULL2 is non-tradable accounting or transfers only by
> novation at a roll boundary with the buyer posting the lock. A
> tradable claim whose top-up obligation stays with the seller pays
> the seller exactly the top-up due (60 per 100 at the −30% trigger)
> to default, and must not ship.
>
> **Limits of this evidence.** Daily steps; HP re-enters after ruin
> and funding is paid on constant notional (funding income in ruin
> paths is an upper bound); utilisation elasticity, churn, volume
> and jump parameters are declared scenarios, not measurements; LVR
> is the §8 upper-bound anchor scaled, not a simulated pool; no
> demand elasticity, FX-leg, oracle-failure, L1-fee or tax modelling.
> The simulator prices mechanisms under stated assumptions; it does
> not prove solvency, demand, or that HP/LP capital shows up.
>
> **Reopening gates.** Measured utilisation, churn and centre lag
> from genesis; HP capacity response at the 12% cap; fund coverage
> trajectory vs the 2.5% class-switch threshold; any gap event or
> divergence-fee activation in production. The tranche question
> reopens only with a non-BTC collateral design answering custody.

## 9. What the ABM does not prove

- **Demand.** No holder/HP/LP demand elasticity is modelled; "holder
  pays 12.52% at the cap" is a price, not a prediction anyone pays
  it. The uncapped-curve rejection rests on that judgement, recorded
  as such.
- **Intraday gaps.** Daily steps mean trigger overshoot is one day's
  move; an intraday −50% gap between oracle attestations is worse
  than anything in the path scenarios and is covered only by the
  deterministic gap table.
- **Behavioural equilibrium.** HP re-entry after ruin, constant
  notional, and the utilisation elasticity are assumptions; the
  endogenous-utilisation levels (not directions) move materially
  with elasticity (median mean rate 14.3% vs 29.0% in base).
- **The pool.** LVR is the decided upper-bound anchor scaled by
  vol²/range/lag, not a simulated AMM; realised LVR may be far below
  the bound (DECISIONS.md §8 dissent stands).
- **Everything off-model:** FX-leg fixing risk, oracle failure or
  collusion, L1 fees and roll liveness, tax, regulation, and whether
  any actor shows up at all. Solvency of the *mechanism* under stated
  assumptions is priced; solvency of the *system* is not proven.
