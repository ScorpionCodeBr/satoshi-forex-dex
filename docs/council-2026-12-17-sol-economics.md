# Council record — SOL economics: SOL-01, SOL-02, SOL-05, SOL-06, SOL-13 (2026-12-17)

Adversarial council verifying Part V of the 2026-12-17 formal-solutions
audit (SOL-01/02/05/06/13) against exact rational arithmetic and the
already-decided audit-economics council
(`docs/council-2026-12-17-audit-economics.md`, ABM in
`scripts/abm_stress_sim.py`): kinked funding with a **hard cap of 12% APY
charged on notional**, 1.5x class adopted, BTC tranche rejected, M8
divergence fee adopted modified, BULL2 gated on the omnibus pool. Nothing
here reopens those decisions in silence and nothing from SOL is adopted in
silence: every conflict is judged with numbers below.

Seats, recorded separately: **Proponent** (mechanism economics),
**Adversary** (risk and game theory), **Market seat** (would HP/LP/oracle
capital show up), **Holder seat** (user cost and peg credibility).
Verdicts: ADOPT / ADOPT MODIFIED / REJECT / POST-V1.0 LIMIT.

Evidence: `prototype/sol_economics.py`, `prototype/forwards_satx.py`
(both `ENABLED_BY_DEFAULT = False`, imported by nothing live) and
`prototype/tests/test_sol_economics.py` — 21 tests, exhaustive
`Fraction` grids, exit 0. Each audit proof is either reproduced exactly or
refuted by a pinned exact counterexample. This file does not edit
`DECISIONS.md` or `WHITEPAPER.md`; section 7 is ready-to-paste text for
the integrator. Nothing here authorises mainnet, real money, or a change
to live Phase-1/2 economics.

**Summary of proof verification.** Correct as stated: the k return
algebra and floor *above* the floor; worst-of arbitrage profit <= -fee;
|payoff| <= Mcol for the collar; the Mmin formula; the 52-charge count for
semi-open windows. Wrong or overclaimed: kappa1 under-compensates by a
factor k on the decided notional base; the return identity is quoted
without its domain; commit-and-settle expected value is not zero under a
martingale; Mmin's printed US$ 104,000 uses the stale BTC price the audit
itself criticises; a closed 365-day interval admits 53 charges;
hysteresis does not eliminate oscillation; "no dependence on the BTC
price" (SOL-05) and "continuous oracle revenue" (SOL-13) are arithmetic
truths sold as economic ones. Under-specified: kappa2, r_base, the fee
base, the auction mechanism, the HP reserve's owner, premium, rate
oracles.

## 1. SOL-01 — k classes, volatility funding, issuance discount

**Verdicts: k classes ADOPT (already decided as the 1.5x class);
full volatility-drag compensation and `rmax >= 35%` REJECT; the
kappa1 sigma^2 term REJECT as a fee component, kept as a disabled
diagnostic; issuance discount delta ADOPT MODIFIED as a Phase-2
candidate.**

### Proof check

`R_HP = (1+1/k)(P1/P0 - 1)`, floor `P0/(1+k)`, k=2 -> 1.5x / -66.67%,
k=3 -> 1.33x / -75%: **exact**, reproduced over the full grid — above the
floor. Below it the identity promises a return below -100% (at P1=0,
-(1+1/k)); limited liability truncates the HP at 0 and the holder takes
the shortfall. The audit never states the domain, and a design that
quotes the identity in the tail is how haircuts get forgotten. The code
returns both legs so the identity cannot be quoted outside its domain.

Volatility drag `1/2 L(L-1) sigma^2 = ((k+1)/(2k^2)) sigma^2`: exact for a
*continuously* rebalanced position. SFD rolls weekly / at +-30%, so this
is a continuous-limit benchmark, not the vault's measured decay; and it is
a log/median quantity — mean P&L under a martingale is untouched by
volatility, which is why the ABM's base-scenario breakeven funding is
0.7% while the drag at sigma=60% is 36%. Compensating the drag means
paying the HP for variance, in full, every year.

**The kappa1 error.** SOL-01 never states what the rate is charged on.
Its `kappa1 >= (k+1)/(2k^2 * 0.80)` compensates the drag only if the fee
is charged on the HP lock kM. The council decided notional (charging the
lock doubles the holder's fee in the 1.5x class and kills the class it
protects). On notional the HP keeps 80% of `kappa1 sigma^2 M` on capital
kM, so full compensation needs `kappa1 = (k+1)/(2k * 0.80)` — exactly
**k times the audit's figure**. At k=1 the two coincide, which is
presumably how the error survived review.

### Does kappa1 sigma^2 fit inside the 12% cap? No.

Volatility term alone, corrected notional base, before r_base and before
any utilisation term:

| sigma | k=1 (2x) | k=2 (1.5x) | k=3 | audit's k=2 figure |
|---|---|---|---|---|
| 30% | 11.25% | 8.44% | 7.50% | 4.22% |
| 40% | 20.00% | 15.00% | 13.33% | 7.50% |
| 60% | 45.00% | 33.75% | 30.00% | 16.88% |
| 80% | 80.00% | 60.00% | 53.33% | 30.00% |

At sigma=60% (the ABM base) the term alone is 2.8-3.8x the whole 12% cap;
even at sigma=40% it busts the cap in every class, and even the audit's
too-small kappa1 busts it at k=2, sigma=60% (16.88% + r_base). This is
precisely why SOL-01 needs `rmax >= 35%`: the formula only closes at
prices no holder pays. The ABM already judged that price: at 30% funding
the holder pays 30.5%/yr all-in and the bear HP still loses 58 per 100 in
mean (breakeven 102.8%); an uncapped curve's median mean rate was 29.0%
even in the base scenario, because capacity falls on ordinary down-rolls
and the emergency rate becomes the normal rate. A sigma^2 term makes that
worse in a specific way: realised 30-day volatility spikes *after* the
crash, so the fee peaks exactly when holders are deciding whether to
leave and HP capacity is already gone — procyclical, lagged, and double
counting the stress the utilisation kink already prices. The utilisation
term as written, `kappa2 * max(0, (u-u*)/(1-u))`, also diverges as
u -> 1 (19*kappa2 at u=0.99) with kappa2 and r_base never specified: a cap
is not optional, and the council's piecewise-linear 3% -> 12% curve is the
same shape with the numbers actually chosen.

Seats: Proponent — the drag is real and the HP is underpaid in median;
concedes the price of paying it in full is the product. Adversary — a fee
indexed to realised volatility is a new oracle surface (which window,
which venues, who attests sigma) bought to price what utilisation already
reveals. Market — HP capital is leveraged BTC equity (ABM section 2); it
comes for the directional view, and 12% vs 35% does not change who that
is, only whether holders exist. Holder — 12.52%/yr at the cap is already
a distress price; 35%+ is an exit notice. **Consensus: the cap stands,
the sigma term stays out of the fee.** It remains in code, disabled, as
the honest diagnostic of how far funding is from drag compensation
(`cap_shortfall` is reported, never hidden), and the docs must say the HP
is not compensated for volatility drag rather than imply a formula does
it. Reopening gate: measured HP capacity response at the 12% cap.

### Issuance discount delta

Conservation is exact: issuer (1+delta)C, HP (k-delta)C, total (1+k)C,
price floor unchanged. The economics the audit omits: delta is an upfront
fee of delta*M for the same M claim, and at an unchanged price the HP's
claim is worth kM against (k-delta)M posted — an instant delta*M profit,
with a larger percentage loss to the same floor. That is a legitimate
scarcity price (better than a paused mint for an issuer who values
immediacy, and one-off rather than a permanent 35% rate), but SOL-01
specifies no auction: no bids, no reserve, no cap, and an HP who can
withhold capacity to extract delta has a hold-up incentive exactly in
stress. **ADOPT MODIFIED, Phase-2 candidate, disabled:** delta only while
mint is paused at the cap, set by competitive HP bids, hard-capped and
time-boxed, parameters to be priced from measured pause frequency — not
invented now. Who pays: the impatient issuer, voluntarily; that is its
virtue over rmax.

## 2. SOL-02 — worst-of-spot-and-TWAP, commit-and-settle, real band

**Verdicts: worst-of as the default instant price REJECT (the decided M8
threshold fee dominates it); commit-and-settle ADOPT MODIFIED; real peg
band ADOPT as disclosure.**

The arbitrage proof is **exact** and reproduced over the full price grid:
at `min(TWAP, spot)` mint profit <= -M*fee, at `max(TWAP, spot)` redeem
profit <= -M*fee. Its hidden premises: spot is executable at size; SATX is
worth exactly face (a secondary premium reopens profitable minting, which
is the peg arbitrage the system wants); the fee comes out of the minted
amount. What the proof does not price is the honest user. Worst-of
charges the **full divergence on every operation** whenever spot != TWAP:
with the ABM's normal-times divergence std of 0.37% at 60% BTC vol, the
expected honest cost is about **14.8 bp per mint or redeem** (sigma/sqrt(2pi)),
roughly 30 bp a round trip on top of 20 bp of fees — against M8's measured
expected honest cost of **0.001%** with its 100 bp threshold, which still
cuts the -30% crash-hour arbitrageur from 17.55 to 0.90 per 100. Worst-of
buys the last 0.90 in the tail by taxing everyone, always, ~150x M8's
normal-times cost. It also selects a single spot print precisely when it
is the extreme: protocol-safe, but a manipulated or stale spot becomes a
user-facing griefing/DoS surface, where a threshold fee bounds the damage
to the excess. Seats agree the decided M8 (100 bp threshold, 100% slope,
2,000 bp cap, >10% divergence mint pause, authenticated inputs) stands;
worst-of stays in code as the labelled upper-bound construction.

**Commit-and-settle: the proof is false.** "Under a local martingale the
expected value is exactly zero" confuses E[P] with E[P_end / TWAP]. Exact
counterexample pinned in the tests: P0=100, end price 50 or 150 with equal
probability (a martingale), future TWAP 75 or 125 — the redeemer expects
**14/15 of face**, a -6.67% expected value in that stylised window, not
zero. The bias is smaller over 15 minutes but it is systematic, sign- and
window-dependent, and an informed committer is not bound by the
martingale at all. SOL-02 also never says the commit is irrevocable; a
revocable commit is a free option. **ADOPT MODIFIED:** optional async
path, burn at commit (irrevocable), future TWAP from authenticated rounds,
the Jensen/covariance bias disclosed in the docs instead of a zero-EV
claim, and never the only exit — redeem still never pauses.

**Real band ADOPT:** fees + divergence + (L1+gas)/size + capital rate x
settlement time, as a cost identity in the docs replacing the theoretical
0.20%. It says where arbitrage stops paying, not where the secondary
price will trade, and must be worded that way.

## 3. SOL-05 — SATX collar forwards, no re-strike

**Verdict: ADOPT MODIFIED as a new disabled module
(`prototype/forwards_satx.py`); the live BTC-collateralised
`forwards.py` is untouched. Sold as a capped forward, never as the
section 4.4 guarantee.**

The solvency proof is **exact**: Mcol = delta*N*K per party,
payoff `N*clamp(K-S_T, -delta*K, +delta*K)`, |payoff| <= Mcol for every
S_T > 0, payouts never negative, no margin calls, no rolls, conservation
exact including integer cents with one half-even rounding. That is a real
improvement in operational risk over 200%-collateralised BTC forwards
with 356% combined top-ups.

Four overclaims, each now stated in the module itself:

1. **"No dependence on the BTC price" is false economically.** Solvency
   is in SATX units. The collateral is the protocol's own BTC-backed
   token: a BTC gap, haircut or depeg of SAT-quote impairs both postings
   at once (perfect wrong-way risk in the tail, the same point
   DECISIONS.md section 12 makes about in-kind fund balances), and the
   stability fee bleeds the collateral over the tenor.
2. **A collar is not the promised forward.** Beyond +-delta the hedger is
   unhedged; the live re-strike at +-30% at least continues a hedge at a
   new strike for whoever can top up. Margin calls are traded for a hard
   cap. `unhedged_beyond_band` is returned so the truncation is told, not
   discovered. For EUR/USD a 30% band is remote; for the BRL pairs this
   project cares about it is a live scenario, and delta must be set per
   pair, not copied from the audit's example.
3. **"200% to 30%" compares one side with one side.** 30% per party is
   60% of notional locked in total, in a token the hedger must first
   acquire (mint fee, stability carry, peg risk).
4. **No premium, and CIP with the wrong rates.** A symmetric collar is
   not zero-premium in general (strike off the forward, skew, unequal
   funding); premium is an explicit input here. And fiat CIP ignores
   SATX carry: holding SAT-quote costs the stability fee (3-12%), which
   dominates most fiat differentials — the tests show a 3% quote-leg
   carry flipping the forward through spot. Interest rates are also a new
   oracle surface the design does not have; S_T must be an authenticated
   TWAP window, not a single print.

Who pays: the hedger, in cap and carry, for never receiving a margin
call. Market seat notes the writer side still needs a reason to exist —
premium and SATX inventory, not protocol subsidy.

## 4. SOL-06 — Mmin, 52-charge window, TCO

**Verdicts: Mmin ADOPT MODIFIED (inception-only, inputs exposed);
sliding window ADOPT with its exact statement; TCO dual already handled
by the docs front, not duplicated here.**

The formula is exact; its headline is not. `Mmin ~ US$ 104,000` at
20 sat/vB and epsilon=0.25% reproduces **only at BTC = US$ 47,500** — the
stale price the audit's own D7 criticises the whitepaper for. At
US$ 90,000 it is **US$ 196,714**; at US$ 100,000, US$ 218,571; at
5 sat/vB and US$ 90,000, US$ 49,178. Every input is a choice: 524 vB is an
unverified composite (measured signed CET 154 vB; DECISIONS.md section 5
estimated ~370 vB for the roll — at 154 vB Mmin falls to US$ 57,813);
52.14 counts scheduled rolls only, not +-30% early rolls, funding or
top-up transactions; epsilon 0.25%/yr is a policy dial, not a derivation.
And Mmin moves linearly with BTC price and fee rate, so as a continuing
covenant a fee spike breaches compliant vaults retroactively.
**Modified:** bind at inception only, with grandfathering, computed from
declared fee/price percentiles and the measured transaction sizes once
the roll composite is actually measured; retail and micro-FX on the
rollup, as SOL-06 says and the omnibus architecture already implies. The
integrator should not print a single dollar Mmin in the whitepaper
without its price, fee rate and date.

The sliding window is **exact for semi-open windows and misstated in the
audit**: charges on days 0, 7, ..., 357, 365 are **53 charges in the
closed interval [0, 365d]**, pinned in the tests; every (t-365d, t]
window holds at most 52. It does fix the live rule (7-day ceiling alone:
53 charges inside 364 days). Each charge is 1 bp of the then-current
successor collateral, so "52 bps/year" is a count ceiling, not an exact
share of a fixed notional. Blocking the fee must never block the roll.
Adopt, with that wording; implementation in the keeper (journal version,
history state) is the integrator's, since this front ships disabled code
only.

## 5. SOL-13 — stratified immutability and oracle revenue

**Verdicts: stratified immutability ADOPT as principle with stated
limits; mint/redeem 50/30/20 REJECT as written, ADOPT MODIFIED 50/25/25
fund/LP/oracles; swap hysteresis ADOPT MODIFIED 80/20 -> 90/5/5.**

First, a correction to the evidence base: the ABM's fund income of
1.86/yr per 100 supply omits the decided 20% of the unallocated
mint/redeem half (0.10/yr at 10x churn). True decided income is
**1.96/yr** (0.60 stability + 0.60 mint/redeem + 0.50 swap + 0.26 roll);
the ABM was conservative, and its conclusions stand.

**Who pays for SOL-13 as written** (per 100 supply/yr at ABM volumes,
mint/redeem fees = 1.00): the fund loses 0.10 (60% -> 50%), the **LP
loses its entire 0.40** mint/redeem slice, oracles gain 0.30, and 0.20
goes to an "HP reserve" whose owner, purpose and draw rules SOL-13 never
defines — a pot without an owner, exactly what DECISIONS.md section 8
refused for the protocol slice. The fund cost is small (target in 2.69
vs 2.55 flat-price years, about 1.6 months); the LP cost is not. The
ABM's LP base margin is +0.34%/yr on swap fees alone; with the decided
mint slice it is roughly +0.74%/yr at 10x churn (0.80% APR of slice at
section 13's 20x flow). SOL-13 halves the margin of the scarcest
voluntary capital in the AMM to pay oracles and an undefined reserve,
while the HP — already taking 80% of funding — is paid twice. Adversary
and Market seats: that trade loses the pool to fund the thermometer.

**Does it even pay the oracles?** 0.30 per 100 supply is 0.30% of supply:
US$ 3,000/yr total at US$ 1M supply (US$ 429 per operator), US$ 30,000 at
US$ 10M, US$ 300,000 at US$ 100M. "Continuous revenue" is true;
sufficient revenue arrives only at a scale the cap ladder does not permit
for years, it is procyclical in churn, and per-signature distribution
without a fixed round schedule and a per-round cap pays for signature
spam and quorum races. DECISIONS.md section 8 already priced this
(10% of fees ~US$ 3,500/yr, reopen at budget order ~US$ 50k/yr with the
recipient named first). The honest reason to route a slice from genesis
is not that it pays operators now; it is that immutable code cannot add
the slice later. That argument supports a slice, not this slice.

**Council modified:** mint/redeem **50% fund / 25% LP / 25% oracles**, no
HP reserve. Fund income 1.86/yr (the same 1.6-month delay SOL-13 itself
imposes — the audit's own number, now honestly derived), LP keeps 0.25
of its 0.40, oracles get 0.25% of supply at 10x churn (US$ 25,000/yr at
US$ 10M) plus the swap slice below, distributed per valid signature under
a fixed schedule with a per-round cap. Dissent (Holder seat): keep the
decided splits until the section 8 budget gate is met; rejected because
under stratified immutability "later" means a new core, and the 1.6-month
fund delay is the cheapest point in the system's life to buy the routing.

**Swap hysteresis:** the mechanism is sound, the proof overclaims.
Hysteresis reduces chatter; it does not "eliminate boundary oscillation"
— coverage is proportional to the BTC price, so a 20% round trip crosses
the whole 400-500 bp band (pinned in the tests), and supply shrinkage
moves the denominator without a sat arriving. Input must be
`decided_coverage_bps` (sats only, section 12), computed on-chain. As
written, the high regime (95/5 LP/oracles) also starves the fund while
coverage slides through 400-500 bp on the way down, and the fund is
BTC-held: at target it has median terminal coverage 3.62 after a bear
year (ABM), so it needs maintenance income, not a holiday. **Modified:
80/20 LP/fund below, 90/5/5 LP/oracles/fund above 500 bp, back below
400 bp.** Note the decided candidate at target was 100/0/0; the council
prefers 90/5/5 in immutable code precisely because nobody can vote the
fund's income back.

**Stratified immutability:** adopt the principle — immutable core
(vaults, peg, payout, haircut, fee routing), no admin keys or proxies,
AMM parameter changes as new PoolV2 instances with voluntary migration —
with limits stated, not waved: a core bug then has no fix except
migration under duress; migration fragments liquidity; and the oracle
roster must rotate (SOL-10), so the *recipient registry* is necessarily
mutable by quorum even when the routing percentages are not. "100%
immutable" must never be printed without that sentence.

## 6. What this front did not do

No live economics changed; no keeper, journal or AMM code touched; the
52-window and the splits need integrator implementation with journal
versioning if adopted. TCO dual tables are the docs front's. Delta
auction parameters, per-pair collar bands, Mmin percentiles and oracle
per-round caps are named gates, not invented numbers. The ABM's limits
(declared scenarios, no demand elasticity, daily steps) bound every
number quoted from it here.

## 7. Ready-to-paste DECISIONS.md text (integrator records; renumber)

> ## 22. SOL economics council: cap stands, no volatility fee, M8 over
> ## worst-of, capped SATX forwards, oracle slice from genesis
>
> Decided 2026-12-17 by the adversarial economics council (proponent /
> adversary / market / holder seats) verifying SOL-01/02/05/06/13 of the
> formal-solutions audit in exact rational arithmetic
> (`prototype/sol_economics.py`, `prototype/forwards_satx.py`, 21 tests,
> both disabled by default; record:
> `docs/council-2026-12-17-sol-economics.md`). Phase 2 parameters;
> nothing here authorises mainnet or changes live economics.
>
> **Decision.** (1) The 12% funding cap stands and SOL-01's
> `rmax >= 35%` and kappa1 sigma^2 fee term are rejected. The audit's
> kappa1 under-compensates volatility drag by a factor k on the decided
> notional base; corrected, the volatility term alone is 45% (k=1) /
> 33.75% (k=2) at 60% BTC volatility and busts the cap in every class
> even at 40%. Full drag compensation only closes at prices no holder
> pays, realised-volatility indexing is lagged and procyclical, and the
> utilisation kink already prices stress. The docs must state the HP is
> not compensated for volatility drag. The k return identity
> `(1+1/k)(P1/P0-1)` is exact only above the floor `P0/(1+k)`; below it
> the holder takes the shortfall. An issuance discount delta (issuer
> (1+delta)C, HP (k-delta)C, collateral unchanged) is a Phase-2
> candidate only while mint is paused at the cap, by competitive bids,
> hard-capped and time-boxed. (2) Worst-of-spot-and-TWAP is rejected as
> the default price: its arbitrage proof is exact, but it charges every
> honest operation the full divergence (~14.8 bp expected at 60% vol,
> against the decided M8 threshold fee's 0.001%) to buy the last 0.90
> per 100 in the tail. M8 stands. Commit-and-settle is adopted modified
> (irrevocable burn at commit, authenticated future TWAP, bias
> disclosed): the audit's zero-expected-value claim is false, with an
> exact martingale counterexample at 14/15 of face. The real peg band
> (fees + divergence + fixed costs/size + capital x time) replaces the
> theoretical 0.20% in the docs, as a cost identity, not a guarantee.
> (3) SATX collar forwards are adopted modified as a disabled new module,
> the live BTC forward untouched: |payoff| <= delta*N*K exactly, no
> margin calls, no re-strike — and a hard cap beyond +-delta, 60% of
> notional locked in total at delta=30%, collateral in the protocol's
> own BTC-backed token (wrong-way risk, stability bleed), explicit
> premium, CIP on effective SATX rates rather than fiat rates. A capped
> forward, never the section 4.4 guarantee; delta per pair. (4) A minimum
> L1 vault size binds at inception only, with grandfathering, from
> declared fee/price percentiles and measured transaction sizes: the
> audit's US$ 104,000 reproduces only at its own criticised stale BTC
> price (US$ 196,714 at US$ 90,000, 20 sat/vB, 524 vB, 0.25%/yr), and no
> single dollar figure may be printed without price, fee rate and date.
> The roll-fee sliding window is adopted with its exact statement: at
> most 52 charges in any semi-open 365-day window (53 in a closed
> interval), 1 bp of then-current collateral each, fee block never a
> roll block. (5) Stratified immutability is adopted (immutable core and
> fee routing, no admin keys, PoolV2 migration; oracle recipient registry
> mutable by quorum, core bugs fixable only by migration — stated, not
> hidden). Mint/redeem fees route 50% fund / 25% LP / 25% oracles from
> genesis, not SOL-13's 50/30/20: as written SOL-13 zeroes the LP's
> 0.40/yr per 100 supply and funds an undefined HP reserve, halving LP
> margin; the modified split costs the fund the same ~1.6 months to
> target (1.96 -> 1.86/yr per 100 at ABM volumes; the ABM's 1.86 omitted
> a decided 0.10) and gives oracles 0.25% of supply at 10x churn — routing
> bought cheaply now, not a claim operators are paid at launch scale.
> Swap fees: 80/20 LP/fund, hysteresis to 90/5/5 LP/oracles/fund at
> >= 500 bp sats coverage, back below 400 bp; hysteresis reduces chatter,
> it does not eliminate oscillation, and the BTC-held fund keeps
> maintenance income.
>
> **Reopening gates.** Measured HP capacity at the 12% cap and mint-pause
> frequency (delta parameters); measured roll transaction composite and
> fee percentiles (Mmin); per-pair FX tails (collar delta); churn, supply
> and operator costs against the oracle slice; any hysteresis crossing in
> production.
