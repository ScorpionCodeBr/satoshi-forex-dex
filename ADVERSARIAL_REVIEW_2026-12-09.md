# Adversarial Review — Satoshi Forex DEX (SFD) v0.1

**Date:** 2026-12-09
**Reviewer role:** adversarial — tasked with breaking the design, not praising it.
**Scope read:** `WHITEPAPER.md` (§§1–12, Appendices A–B), `ARCHITECTURE.md`, `RISKS.md`, `simulate.py` (1,093 lines, run in full, exit 0).
**Method:** every vault table and every cost proof recomputed independently from first principles (not by re-running the paper's own asserts); the AMM shoot-out re-implemented with an independent bisection solver for the StableSwap invariant; BIS and PTAX claims checked against primary sources via web search. Numbers I could not re-verify from primary sources are marked as such, not asserted as false.

## Verdict

The vault payout math is correct, the AMM shoot-out arithmetic is correct, and the cost-proof arithmetic is correct to the cent — and none of that saves the thesis, because the design's load-bearing claims fail one level up. The single most damaging fact is also the most concrete: **§3.12 prices the SATSEK vault with the exchange rate inverted, locking US$ 207,108 of bitcoin to mint kr 10,000 (about US$ 966)** — 214× the mint's value instead of 2× — and that section is already published on GitHub. Beyond that one error, the design has three structural problems the paper never resolves: the hedge provider is a 2x-long bitcoin position paid 3% APY in a market where bitcoin itself fell 47% during the design period; the 0.20% mint/redeem "bound" on the peg is not a bound at all once the 1-hour TWAP lag and DLC settlement time are counted; and the oracle-re-centred AMM — the chosen primary execution path — cannot be re-centred for most pairs, because their price feed is a once-a-day fixing. The paper is unusually honest about many of its weaknesses, which is to its credit; but honesty about a flaw is not a fix for it, and several of the flaws below are marked "Medium" in the risk register when the paper's own numbers make them the central case. **Do not scale this, and do not present the savings claims, until findings C1–C3 are fixed and M4–M5 are repriced.**

---

## Critical findings

### C1. SATSEK vault rate is inverted — 107× over-collateralization, already published (WHITEPAPER.md §3.12, `simulate.py` SATSEK section)

**The error.** §3.12 states `BTC/SEK = 47,500 / 10.3554 = 4,586.98`. That is a division where a multiplication belongs. USD/SEK = 10.3554 means 1 USD = 10.3554 SEK, so 1 BTC = 47,500 USD × 10.3554 SEK/USD = **491,881.50 SEK**. The paper's own text in the same section says so: "SEK is quoted like BRL, JPY and CAD — kronor per dollar… so the vault rate is a multiplication, BTC/SEK = BTC/USD × USD/SEK" — and then it divides. Every other section gets its direction right (BRL ×5.68, JPY ×160.65, CHF ×0.856, CAD ×1.4256, GBP ÷1.30, AUD ÷0.6576, NZD ÷0.5401 — all independently recomputed and correct).

**The consequence.** Minting kr 10,000 at the paper's P0 locks 2.180084 BTC per side, 4.360168 BTC total — US$ 207,108 of bitcoin to back a ~US$ 966 mint, i.e. **214× the mint's value instead of 2×**. The whole settlement table inherits the error (P1 values 4,128.28 / 5,045.68 / 2,293.49 / 9,173.96 are all 107.23× too small; the correct P0 is 491,881.50). As specified, minting SATSEK is economically impossible: nobody locks US$ 103,554 to mint US$ 966.

**Why the simulation did not catch it.** `simulate.py` computes `BTC_SEK = BTC_USD_DEC2026 / USD_SEK_DEC2026` — the same wrong formula — and then asserts the computed values against the whitepaper's wrong table. The asserts pass. "Verified by `simulate.py`" is circular wherever an input is typed in both places; the simulation verifies internal consistency, not rate direction. The cost proof and volatility check in §3.12 are unaffected (they use USD/SEK directly, and recompute exactly: bank kr 102,664.00, AMM kr 103,502.22, saving kr 838.22).

**Corrected SATSEK vault (independent recomputation):** P0 = 491,881.50 SEK/BTC; user and HP each lock **0.020330 BTC**, total 0.040660 BTC. Settlement: −10% P1 = 442,693.35, user 0.022589 BTC, HP 0.018071 BTC; +10% P1 = 541,069.65, user 0.018482 BTC, HP 0.022178 BTC; −50% P1 = 245,940.75, user 0.040660 BTC, HP 0; +100% P1 = 983,763.00, user 0.010165 BTC, HP 0.030495 BTC. HP returns remain −20% / +20% / −100% / +200%.

**Aggravating fact:** this section is already public (uploaded to GitHub, commit `1abcb74`). A correction commit is needed, not just a local fix — and every other rate direction in the paper should be re-audited by someone other than the author of the section, since the review process that produced §3.12 demonstrably does not catch direction errors.

### C2. The hedge provider is ruinous by the paper's own market data — the peg has no supplier (WHITEPAPER.md §§3.2, 7, 9; RISKS.md R4)

**The economics.** The HP is a 2x-long bitcoin position: `HP return = 2 × (P1/P0 − 1)`, paid a stability fee of 3% APY by default, 8% maximum. The paper itself records that bitcoin fell from the US$ 90,000 design base to ~US$ 47,500 live on 8 December 2026 — **−47%** — during the design period. A −30% move triggers an early roll, at which point the HP has lost 60% of that vault's stake; a sustained −47% decline across rolls compounds to roughly a 70–80% loss of HP capital. An 8% APY fee does not compensate a −60%-per-roll exposure. It is not in the same order of magnitude.

**Why this is existential, not incidental.** Minting requires a willing HP on the other side. If HPs will not lock bitcoin 2x-long for 3–8% APY in a falling market, minting stops — and the paper admits this ("mint pauses for that currency, redeem stays open", §9/R4), rating it "Medium" likelihood. But the paper's own numbers show the condition for it has *already occurred*: bitcoin halved while the paper was being written. There is no HP return distribution anywhere in the paper, no stress test of HP capital across BTC regimes, no answer to the only question that matters for launch: who locks US$ 100M of bitcoin (the HP half of US$ 100M of SATX supply at the US$ 10M-per-currency cap × 10 currencies) into a 2x-long position for 3% APY? "The stability fee rises to 8% automatically" is not an answer; it is a 5-point move against a 60-point loss.

**The knock-on.** Every other mechanism in the paper assumes HPs exist: the mint/redeem backstop (C3), the roll (a roll needs a *new* HP lock at the new P0 — a wiped-out HP does not re-lock), the forwards (§4.4, where the HP is the counterparty). If HPs exit, the system degrades to redeem-only, and redeem-only at a stale TWAP is not a peg.

### C3. The 0.20% mint/redeem "bound" is not a bound under stress (WHITEPAPER.md §4.1; ARCHITECTURE.md §4)

Three separate reasons, each sufficient:

1. **TWAP lag.** Mint/redeem settles at the **1-hour TWAP**. In a fast bitcoin move the TWAP lags spot by several percent — far more than the 0.20% fee. Redeeming during a crash settles at a TWAP above spot (the redeemer is overpaid in BTC, the HP absorbs the difference and is wiped out faster); minting during a spike settles at a TWAP below spot. The 0.20% fee bounds the peg only when the TWAP ≈ spot, i.e. in calm markets, where the AMM pool already holds the peg. The paper never quantifies the lag bound. A bound that fails exactly when it is needed is not a backstop.
2. **Settlement is not instant.** The paper describes the path as "two vault operations, one rollup round each" (§4.1). A DLC vault close is a Bitcoin L1 settlement with oracle signatures — blocks, not rollup rounds. An arbitrageur closing a vault bears L1 confirmation time, oracle-round time, and the TWAP window. The arbitrage that "keeps every pool honest" cannot operate at the speed the paper implies, and its cost is unpriced.
3. **The backstop needs an HP.** Minting requires a counterparty willing to take the 2x-long side (see C2). In the bear market where pools break, minting is paused and the backstop is gone. The paper's claim that the path is "always available" (§4.1) is true only of the *redeem* leg, and only inside the DLC range.

---

## Major findings

### M1. The AMM cannot be re-centred for most pairs — the primary path fails daily, not exceptionally (WHITEPAPER.md §§4.2, 4.5, 5)

The hybrid design's primary path is "oracle-re-centred concentrated liquidity". Re-centring uses a 5-minute TWAP (§5). But for every cross-derived pair — which is most SATX pairs — the FX leg of the oracle is a **once-a-day fixing** (PTAX, Bank of England table, SNB 11am, RBA 4pm, Bank of Canada daily average, RBNZ B1, ECB concertation). A 5-minute TWAP of a daily fixing is constant all day: the pool centre is stale for up to 24 hours. Normal intraday FX moves are 0.5–1% (the paper's own 30-day ranges: SEK −5.73%/+0.80%, CHF −5.05%/+0.02%, AUD up to +5.28%). The CL range is **±0.1%**. So on an ordinary day the live rate walks out of the range, the pool exhausts, and the "primary" path stops quoting until the next fixing — daily, routinely. Only the direct BTC/X pairs (BTC/USD, BTC/EUR, BTC/BRL on local exchanges) have a genuinely live feed. The paper never states which feed re-centres which pool, and never simulates a stale-centre day. The hybrid's primary path works for the liquid majors and degrades to stableswap/mint-redeem for everything else — the opposite of the paper's framing.

Relatedly, the re-centring *mechanism* is unspecified: who calls it, what triggers it, what it costs, who pays, and what happens to LPs whose liquidity is left out of range. The a crypto-swap precedent cited (§4.5) re-centres on an *internal* EMA with a fees-cover-cost guard; SFD proposes an *external* oracle with "the same guard" — but no trigger, no guard threshold, and no simulation of re-centring frequency under FX volatility are given anywhere.

### M2. The CL-primary decision rests on a simulation the paper itself contradicts (WHITEPAPER.md §4.5, §12.5)

The shoot-out is honest arithmetic (I reproduced every slippage number with an independent bisection solver — see "Attacks that fail"). But §4.5 then admits the decisive caveat: real a concentrated-liquidity AMM design v3 liquidity is fragmented across ranges, so real CL slippage is worse than the idealized table, and cited on-chain comparisons put the stableswap design ahead of v3 at US$ 100,000+ (≈0.01% vs 0.03–0.05%) — *the reverse of the idealized CL edge*. The hybrid decision (CL primary, stableswap fallback, adopted 2026-12-07) is justified by numbers the same section says do not hold in reality. On the paper's own evidence, the stableswap pool is the de-facto primary for large trades and the CL pool is a narrow retail window. The decision should be re-taken on realistic (fragmented) CL, or the rationale rewritten to admit that the primary path is stableswap for anything above retail size.

### M3. Liquidity providers are the exit liquidity in a depeg run — the paper's own table proves it (WHITEPAPER.md §§4.2, 4.5)

§4.2 claims an LP "is not taking directional FX risk beyond the peg risk of the two tokens, which is the same risk as holding either token". False, and the paper's own stress table disproves it: after a €400,000 one-sided flow, StableSwap A=1000 holds only US$ 68,726 of its original US$ 500,000 — the pool ends up nearly 100% in the token everyone is selling. An LP who held 50/50 ends up holding ~100% of the depreciating token: strictly worse than holding either token alone. In a depeg run, LPs *are* the exit liquidity. There is no LP return model anywhere (no volume/TVL assumption, no expected fee yield, no impermanent-loss analysis for a pegged pair under stress), and no bootstrapping plan for the US$ 1,000,000-per-pool TVL the shoot-out assumes. The shoot-out assumes the liquidity; nothing in the paper explains who provides it or why they would stay after the first depeg run. Note also that the CL exhaustion the paper praises as "a feature when the flow is toxic" is paid for by LPs who cannot exit a range that no longer contains the good token.

### M4. The savings comparisons exclude the costs that determine whether the saving exists (WHITEPAPER.md §§3.5–3.12, 6)

Every "saving" in the paper compares SFD's *marginal swap fee* (0.05% AMM / 0.20% mint-redeem) against a bank's *all-in* cost — and excludes the rest of the journey:

- **On/off-ramp:** to use SFD you must first acquire BTC (exchange spread + fees, typically 0.1–0.5%), mint SATX (0.10% + L1 DLC transaction fees + rollup gas), and to realize fiat you must redeem to BTC and sell BTC for fiat (spread + fees + possibly IOF on the bank leg — which the paper concedes "may apply", §6.4, while the savings tables count the full 3.5% IOF as saved). For JPY the claimed saving is US$ 66.58 and for SEK US$ 80.95 on US$ 10,000; the excluded on-ramp spread alone (0.1% = US$ 10, plus exchange fees, plus gas, plus roll costs) consumes a large share of it, and the full round trip plausibly erases it.
- **IOF (the largest claimed saving):** the BRL saving of R$ 3,095.60 — the largest in the paper — counts the full 3.5% IOF as avoided, with no legal analysis of whether a BTC→BRL sale is an FX operation for tax purposes. If it is (and economically it is a currency conversion), most of that saving evaporates and the BRL advantage falls to roughly the 2% spread alone, minus on-ramp costs.
- **Versus the real competitor:** against the best fintech route the money gap is tiny — GBP £29.00, CAD C$30.21, CHF CHF 35.70, AUD AUD 35.77, NZD NZ$61.73, SEK kr 337.59 (~US$ 32.60) on US$ 10,000 (all recomputed). The paper's framing ("roughly eight times the SFD AMM fee", "five times the fee") is fee-ratio language that hides a ~US$ 30–60 difference against a service that requires no bitcoin, no DLC, no oracle, and no 2x-long counterparty. The honest comparison is money, not fee ratios — and on money, SFD beats the best fintech by 0.3–0.6% while adding oracle risk, HP risk, roll risk, and tax uncertainty.

### M5. Forwards do not guarantee the rate — the DLC range voids the hedge exactly when it matters (WHITEPAPER.md §4.4)

The worked example promises an exporter "a guaranteed R$ 583,200" for €100,000 in 90 days. But a forward's payoff is linear in the FX rate and the DLC range is [0.5x, 2.0x] with rolls at ±30%: beyond the band the forward must be **re-struck at the new rate**. The guarantee holds only inside ±30%; outside it — the stress case in which the hedge is the whole point — the exporter is no longer hedged at 5.832. The paper mentions rolls in one subordinate clause ("with rolls if the move exceeds ±30% before maturity") without stating that a roll reprices the hedge. Three further gaps: (a) the hedger's collateral is unspecified — "both sides fully collateralized at inception" for a €100,000 forward would mean the exporter locks the full notional in bitcoin, which no exporter will do, and if it means something smaller, the paper never says what; (b) the premium is "set by HP competition per maturity" — no model, no numbers, no indication it is affordable; (c) settlement needs the FX cross at maturity from two oracles, with weekend/holiday gaps unaddressed. Forwards are presented as a treasury tool; as specified, they are a spot swap plus an unpriced option on the HP's willingness to roll.

### M6. "24/7 at the same fee" ignores that FX data does not exist on weekends (WHITEPAPER.md §§2.1, 5, 6.1)

FX fixings are business-day only. Weekend live FX spot is indicative, wide, and not firm. The pool quoting Friday's fixing-derived rate all weekend is a free option for anyone trading on weekend news — and the mint/redeem backstop's "live spot" for thin pairs is the same indicative feed. The paper's flagship claim (§6.1: exit or hedge "at 3 a.m. on a Sunday at the same fee as on a Tuesday") is precisely where the oracle is weakest, and the paper never addresses weekend FX data availability, weekend spreads on the FX leg, or what the AMM quotes when the fixing is 48 hours stale. The 24/7 advantage is real for bitcoin; for the fiat leg it is asserted, not designed.

### M7. "One audit covers every currency" and "per-currency isolation" are both overstated (WHITEPAPER.md §§3.1, 3.4, 6.14, 7; ARCHITECTURE.md §1)

- **Audit:** the vault *math* is identical, but each currency has a different oracle/fixing with different manipulation resistance, publication times, and holiday calendars (PTAX's trimmed polls vs the BoE's spot table vs the BoC's daily average vs the ECB concertation). The audit surface is per-currency oracle integration, not one formula. "One audit" audits the mechanism, not the system.
- **Isolation:** insurance funds are per-currency, but every vault shares the same collateral (bitcoin) and the same BTC/USD oracle. A bitcoin crash draws *all* funds simultaneously. The claim "a gap crash in BTC/BRL does not drain the euro fund" (§7) is true only for FX-driven moves — the minor risk. For the dominant risk (bitcoin), the funds are perfectly correlated, and the per-currency structure provides no diversification at all. Similarly, HP capital is fragmented across N currency vaults while total HP capital required scales with total SATX supply (200% collateral overall: US$ 10M cap × 10 currencies = US$ 200M locked, US$ 100M of it HP capital). No capital plan exists for this.

### M8. The insurance fund cannot cover its named tail event, and scaling ignores it (WHITEPAPER.md §§7, 9, 10)

A gap move to P1 = 0.4×P0 leaves collateral worth 0.8M against M owed — a 20% shortfall, **4× the 5% fund target**. The fund is funded at 50% of mint/redeem fees (0.10% of volume) plus 20% of the 3% stability fee (0.6% APY) — reaching a 5% target takes roughly 8 years of full supply with no draws. At launch the fund is ~0. The Phase 4 scaling gates (6 months with no draw and no depeg >1% for >1 hour → cap ×10) contain **no fund-adequacy criterion**: a currency can scale to US$ 1M and then US$ 10M while its fund is still a fraction of a percent of supply. The real backstop is the pro-rata haircut, which the paper states — but the 5% target is presented as if it covered gap risk, and it does not, by a factor of four, for the paper's own named scenario.

**Also unpriced: the roll.** Every vault rolls weekly (or at ±30%), and each roll closes and opens DLCs on Bitcoin L1 — on-chain fees, paid by whom, at what cost during congestion, are nowhere in the fee table (§7). At thousands of vaults per currency, weekly rolls are thousands of L1 transactions per week. Relatedly, the roll requires the user's co-signature on a new 2-of-2 DLC every 7 days (or pre-signed adaptors — unspecified). Either the user must be online weekly, or the security model quietly changes; the paper specifies neither.

### M9. Micro-FX and the FROST threshold switch (WHITEPAPER.md §§5, 6.8)

- **Micro-FX:** "A US$ 50 remittance pays 0.05% (US$ 0.03)" counts only the protocol fee. Rollup gas, L1 anchoring, and mint/redeem fees are excluded; on any EVM rollup a swap costs cents to dollars in gas alone. The US$ 0.03 claim is false as an all-in cost.
- **FROST:** "5-of-7 FROST, 6-of-7 in stress" is not implementable with a single FROST key — a threshold signature key is generated for a fixed threshold; switching thresholds requires a new key-generation ceremony (or a second key set, which the paper never mentions). The aggregation rule is also underspecified ("median, 1-hour TWAP, 1% outlier rejection" — median of what, across oracles each reporting their own TWAP?).

---

## Minor findings

- **Cross rates are systematically ~0.4–0.8% stale.** Every EUR cross is computed from the design EUR/USD 1.08 while the paper's own live references are ~1.0846–1.0863 (SEK: official EUR/SEK 11.2315 implies 1.0846; AUD: 1.0863; CHF: 1.0849). A user executing at live rates receives ~0.5% less than the paper's cross numbers. The paper records the gaps honestly (SEK −0.42%, AUD −0.81%, CHF −0.39%) but never corrects the convention.
- **JPY bank net is internally inconsistent** (§3.6): the cited board is TTB ¥159.40/159.55 against mid ¥160.40/160.55, but the bank net uses TTB 159.65 (design mid 160.65 − 1.00). Using the cited board, the bank nets ¥1,592,500 and the saving is ¥13,196.75, not ¥10,696.75. This one runs in SFD's disfavor (the paper understates its own saving by ¥2,500) — a consistency error, not an overclaim.
- **Two BTC bases.** §§3.3–3.6 price vaults at BTC US$ 90,000 while §§3.7–3.12 use the live US$ 47,500 — on the same stated date (8 December 2026). Vault math is scale-invariant, so no arithmetic error follows, but the "savings ranking" (largest/smallest) mixes two price regimes and is not a ranking of currencies.
- **BIS $9.6T needs its caveat.** Verified against the BIS release: $9.6T/day in April 2025, +28% vs $7.5T in 2022 — correct. But the BIS itself notes April 2025 was tariff-shock elevated (about US$ 1.5T of the month's turnover by its estimate), and the December 2025 final review puts it at $9.5T. The paper presents $9.6T as the market size without the caveat.
- **"Direct crosses without a dollar leg" is routing, not pricing.** The cross is computed *from* the dollar leg (BTC/USD × USD/X); if the BTC/USD oracle is corrupted, every cross is corrupted — which §5 admits. The §6.5 framing implies an independence the pricing does not have.
- **ARCHITECTURE.md is stale.** Its "Open decisions" still list the AMM choice as open ("Needs a simulation shoot-out") although the whitepaper §12.5 records the hybrid as decided 2026-12-07. The architecture also still presents the mint/redeem data flow as "2 vault operations" with no L1 timing.
- **Additive vs multiplicative fees (§6 table).** Bank cost computed as (1 − 0.02 − 0.035) rather than 0.98 × 0.965 — a ~R$ 38 difference on US$ 10,000. Negligible; noted for completeness.
- **`simulate.py` is not a test suite.** It has asserts but no test harness; it only runs as `__main__`, and its asserts compare computed values to numbers typed in the same file. "Verified by `simulate.py`" should be replaced by independent recomputation (as done in this review) or a real test file with fixtures the whitepaper does not share.

**Not verified (neither confirmed nor refuted):** the a consumer FX transfer service fee quotes (third-party checks, December 2026 — I could not re-run them), the PTAX buy/sell gap "average 0.012% over July 2026", individual bank board screenshots (six large retail banks), and the "a permissioned stablecoin FX platform live on Arc mainnet 22 September 2026" claim. These are inputs to the savings tables; if any is wrong, the corresponding saving moves with it.

---

## False or overstated claims (summary, with recomputation)

| Claim | Status | Evidence |
|---|---|---|
| SATSEK vault: user locks 2.180084 BTC for kr 10,000 (WHITEPAPER.md §3.12) | **False** — rate inverted | Correct: 0.020330 BTC; paper locks US$ 207,108 for a ~US$ 966 mint (C1) |
| "Verified by `simulate.py`" for §3.12 | **Circular** — same wrong formula in code and paper | `simulate.py` SATSEK section divides where it should multiply |
| HP liquidity risk "Medium" (RISKS.md R4) | **Understated** | BTC −47% during the design period; HP −60% per roll at the trigger (C2) |
| Mint/redeem "always available", 0.20% bound (§4.1) | **Overstated** | TWAP lag + L1 settlement + HP dependence (C3) |
| AMM is oracle-re-centred for all pairs (§§4.2, 5) | **Overstated** | Daily fixings cannot feed a 5-min TWAP (M1) |
| CL is the cheapest design, hence primary (§4.5) | **Contradicted by the paper itself** | Cited on-chain data reverses the idealized edge (M2) |
| LP risk = "same risk as holding either token" (§4.2) | **False** | Own stress table: pool ends ~100% in the sold token (M3) |
| "No IOF levied on the on-chain swap" as a saving (§§3.5, 6) | **Unproven** — counted as saved with no tax analysis | Largest claimed saving (R$ 3,095.60) rests on it (M4) |
| Forward "guaranteed R$ 583,200" (§4.4) | **False outside the band** | ±30% roll re-strikes the hedge (M5) |
| "24/7 at the same fee" (§6.1) | **Overstated** | Weekend FX data is indicative/stale (M6) |
| "One audit, every currency" (§6.14) | **Overstated** | Oracle integration is per-currency (M7) |
| Insurance fund covers gap risk (§§7, 9) | **False by 4×** | 20% shortfall vs 5% target in the named scenario (M8) |
| US$ 50 remittance "pays US$ 0.03" (§6.8) | **False all-in** | Excludes gas and mint/redeem fees (M9) |
| "6-of-7 in stress" FROST (§5) | **Not implementable as stated** | Fixed-threshold keygen (M9) |
| SFD beats the best fintech by "5–9× the fee" (§§3.7–3.12) | **Framing** — true as a ratio, misleading as money | Money gap is ~US$ 29–62 on US$ 10,000 (M4) |

## What I verified as correct (attacks that fail)

- **Vault payout math, 9 of 10 sections:** every settlement table in §§3.3–3.11 recomputed from `C = M/P0`, `user = M/P1`, `HP = 2C − M/P1` — all exact, including the −50%/+100% edge rows. The mechanism is sound; only §3.12's *input rate* is wrong.
- **AMM shoot-out arithmetic:** independently re-implemented StableSwap with a bisection solver on the invariant and CL from the standard formulas. Every slippage number in §4.5 reproduced to the cent (e.g. SS A=100 at €500,000: 948.01 bp; CL max fill 463,194.39 EUR vs paper's 463,194; stress table: SS A=1000 second swap 3,769.97 bp, USD left US$ 68,726). The simulation is honest; the *decision drawn from it* is the problem (M2).
- **Cost-proof arithmetic:** all ten currency cost proofs recomputed independently — bank, AMM, mint/redeem, a consumer FX transfer service, and every cross — and all match to the cent (e.g. NZD bank NZ$ 18,200.33, AMM NZ$ 18,505.83, saving NZ$ 305.50; SEK bank kr 102,664.00, AMM kr 103,502.22, saving kr 838.22). The arithmetic is right; the *inputs excluded* (M4) are the problem.
- **BIS market facts:** $9.6T/day April 2025, +28% vs $7.5T 2022, spot $3.0T (31%), swaps $4.0T (42%), forwards $1.8T (19%), EUR/USD 21.2% (~$2.0T), USD/JPY 14.3% (~$1.4T) — all confirmed against the BIS release.
- **PTAX construction:** four 2-minute polls at random starts in the 10:00/11:00/12:00/13:00 windows, two highest/lowest quotes dropped per side, day's PTAX as the average of the four polls, Resolution BCB 45/2020 — confirmed against the BCB text. The paper's PTAX description is accurate.
- **Oracle diversity logic:** per-currency FX corruption is genuinely contained to that currency (only the BTC/USD leg is systemic). The paper states this correctly, including that a BTC/USD collusion corrupts everything at once.

## Attacks that succeed (concrete scenarios)

1. **Mint SATSEK as specified** — locks 107× too much bitcoin; the vault is unusable as written. (Already public.)
2. **TWAP-lag arbitrage in a BTC crash** — redeem at a 1-hour TWAP above crashing spot; the HP absorbs the lag and the fund pays the rest. Profitable, repeatable, and larger than the 0.20% fee by an order of magnitude.
3. **Stale-centre drain** — on any day the FX fixing moves the cross >0.1% intraday (routine for SEK, CHF, AUD), the CL range empties; an arbitrageur takes the cheap side against the fixing-centred pool and the pool stops quoting.
4. **Depeg run on a stableswap pool** — the paper's own numbers: a €400,000 exit leaves US$ 68,726 in the pool at a near-peg marginal price. The pool sells its good dollars until empty; LPs hold the bad token.
5. **HP wipeout → mint pause → peg break** — a sustained BTC decline (the −47% move the paper itself records) exhausts HP capital across all currencies simultaneously; minting pauses everywhere at once, and redeem-at-stale-TWAP is the only remaining path.
6. **Weekend free option** — Friday's fixing-centred pool quotes through the weekend while news moves the real rate; informed flow takes the stale side.

## What must change before this thesis is credible

1. **Fix §3.12 immediately and publicly** (it is already on GitHub): correct BTC/SEK to 491,881.50 with the corrected settlement table in C1, and re-audit every rate direction in the paper with an independent checker. Add a real test file whose fixtures do not share inputs with the whitepaper.
2. **Solve or honestly restate HP economics:** publish HP return distributions across BTC regimes including the actual −47% move; state the stability fee that would actually compensate a 2x-long position, or redesign the hedge (e.g. HP paid from trading fees, dynamic fee tied to realized volatility, capped HP downside with the insurance fund as first loss — and price that). Until then, do not claim minting is available in a bear market.
3. **Restate the peg bound honestly:** mint/redeem bounds the peg by 0.20% *plus* TWAP lag *plus* DLC settlement time, with a quantified lag bound; specify the DLC close timeline and who bears it.
4. **Specify the oracle per pair for AMM re-centring** (live feed vs daily fixing), the re-centring trigger/keeper/cost, and weekend operation — or demote CL to liquid direct pairs and make stableswap the primary.
5. **Reprice every saving as a full journey** (BTC acquisition, mint, gas, roll, redeem, BTC sale, taxes) and obtain a tax opinion on IOF before counting it as saved. Present the a consumer FX transfer service comparison in money, not fee ratios.
6. **Rewrite §4.4 (forwards) honestly:** the guarantee is band-limited; state the hedger's collateral, a premium model, and maturity settlement mechanics.
7. **Fix the insurance fund:** publish a funding schedule, add fund adequacy to the Phase 4 scaling gates, and quantify the gap shortfall (20% vs 5%) instead of implying coverage. Price the weekly roll (L1 fees, signer availability) in the fee table.
8. **Model LP economics:** volume/TVL assumptions, expected LP yield, bootstrapping plan; correct the "same risk as holding" claim.
9. **Fix the FROST threshold claim** (two key sets or a fixed threshold) and update the stale ARCHITECTURE.md open-decisions section.

## Simulation / test result

`python3 simulate.py` runs clean, exit code 0, all internal asserts pass — which is precisely the problem identified in C1: the asserts compare the code's output to the whitepaper's numbers, and where both share the same wrong input they agree. There is no separate test file. Independent recomputation (this review) is what caught the SATSEK inversion, the AMM table reproduction, and the cost-proof verification.

---

## Resumo em português

O cálculo do cofre está certo em 9 das 10 moedas, a matemática do AMM foi reproduzida por um método independente e todas as provas de custo batem ao centavo — mas a tese falha um nível acima. O achado crítico: **a seção do SATSEK (§3.12) inverte a taxa** — BTC/SEK está como 4.586,98 quando o correto é 491.881,50 — e trava US$ 207 mil em bitcoin para cunhar kr 10.000 (~US$ 966), 214 vezes o valor da cunhagem em vez de 2 vezes; a seção já está publicada no GitHub e precisa de correção pública. Além disso: o provedor de hedge é uma posição 2x comprada em bitcoin paga com 3% ao ano, num mercado em que o próprio bitcoin caiu 47% durante o período do projeto; o "limite" de 0,20% do mint/redeem não vale sob estresse por causa do atraso do TWAP de 1 hora e do tempo de liquidação do DLC; e o AMM de liquidez concentrada não pode ser recentrado na maioria dos pares, porque o preço vem de um fixing diário enquanto o intervalo é de ±0,1%. As economias anunciadas excluem os custos de entrada e saída e contam o IOF de 3,5% como economizado sem análise tributária — contra o melhor fintech, a diferença real é de apenas ~US$ 30–60 em US$ 10.000. Antes de escalar: corrigir o SATSEK, resolver ou declarar honestamente a economia do hedge provider, redefinir o limite do peg, especificar o oráculo por par e reprecificar as economias como jornada completa.
