# Satoshi Forex DEX (SFD) — Every Fiat, Backed by Bitcoin, Tradable 24/7

**Protocol:** Satoshi Forex DEX
**Tokens:** SATX — 1 SATX = 1 unit of fiat currency X. SATUSD = US$ 1, SATEUR = € 1, SATBRL = R$ 1, SATJPY = ¥ 1, SATGBP = £ 1, and so on.
**Hedge-provider position:** BULL2 — a 2x long BTC position, per vault.
**Status:** Design v0.3.0 (2026-12-17, `CHANGELOG.md`) — design, motor and simulations on the closed ruler in `V1_RULER.md`, NOT a product: adoption zero, no live liquidity, real stability/peg unproven, not deployed, not audited, no token exists, no real funds. Mainnet only on the owner's new express decision.
**Language:** American English. Portuguese version: [WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md).
**Predecessor:** Satoshi Dollar (SATD) — this paper generalizes SATD from one currency (USD) to every fiat currency, and adds the Forex DEX. SATD becomes SATUSD, one member of the SATX family.

> **Dated superseding note, 2026-12-17 (C7 finding).** The body below
> is v0.3.0 text and is two generations behind the current design: it
> has no cohort buckets, no tail CETs, and does not state the Tier-1
> bilateral v1.0 scope as decided. What governs today is
> `V1_RULER.md` (35/37 slices = 94.6% of v1.0, beside 40.8% of the
> full vision; C7/C8 open, `GATES_C7_C8.md`), `DECISIONS.md` (through
> section 38: per-vault tails, cohort full enumeration) and
> `CHANGELOG.md` (design 0.10.0). Where this body and those files
> disagree, those files win. The full rewrite is a named open C7 item;
> this note is not the rewrite, and the body is deliberately not
> renumbered. Design, motor and simulations, NOT a product — adoption
> zero, no live liquidity, real stability/peg unproven.

## Abstract

Satoshi Forex DEX generalizes the Satoshi Dollar vault to any fiat currency and
turns the family of bitcoin-backed fiat tokens into a foreign-exchange
market that never closes.

Each SATX token is 1 unit of currency X, backed by bitcoin locked in a DLC
vault on Bitcoin L1, with the same rules that backed the dollar: a Taproot
2-of-2 lock (user + hedge provider), a 5-of-7 threshold oracle, a 7-day
roll, an early roll at ±30%, and an insurance fund. Only the price feed
changes per currency.

On top of the tokens, SFD is a DEX with two execution paths:

1. **Mint/redeem arbitrage** — burn SATX for BTC, mint SATY with that BTC,
   at the oracle cross rate. No pool needed, always available, total fee
   0.20%.
2. **AMM pools** — SATX/SATY concentrated-liquidity pools centred on the
   oracle rate, for instant swaps at a 0.05% fee.

The result is a Forex market that is open 24/7/365, settles atomically,
charges no bank spread and no IOF on the on-chain swap itself, offers
direct cross pairs without a forced dollar leg, and lets anyone — not only
banks — hold, hedge, and swap any fiat. The residual trust is the same as
in SATD and is stated plainly: a 5-of-7 oracle set and the correctness of
the DLC / ZK / BitVM code.

This paper is a design document, not an investment offer and not financial,
legal, or tax advice.

---

## 1. The market

The foreign-exchange market is the largest financial market on Earth, by
an order of magnitude.

| Fact (BIS Triennial Central Bank Survey, April 2025) | Value |
|---|---|
| Average daily OTC FX turnover | **US$ 9.6 trillion** (US$ 9.5 trillion in the December 2025 final review) |
| Change vs April 2022 (US$ 7.5 trillion) | **+28%** in three years |
| Implied annual turnover | ~**US$ 3.5 quadrillion** |
| FX turnover vs world GDP | ~**30x** (12x in 1992) |
| Spot turnover | **US$ 3.0 trillion/day, 31%** of total |
| FX swaps | **US$ 4.0 trillion/day, 42%** |
| Outright forwards | **US$ 1.8 trillion/day, 19%** |
| USD share (one side of trades) | **89.2%** |
| EUR share | **28.9%** |
| JPY share | **16.8%** |
| GBP share | **10.2%** |
| CNY share | **8.5%** (up from 7.0% in 2022) |
| Emerging-market currencies, combined | **29%, a record** |
| Most traded pair, EUR/USD | **21.2%, ~US$ 2.0 trillion/day** |
| USD/JPY | **14.3%, ~US$ 1.4 trillion/day** |
| USD/CNY | **8.1%** |
| Reporting dealers / jurisdictions | 1,100+ banks and dealers, 52 jurisdictions |

Sources: BIS, *Triennial Central Bank Survey of Foreign Exchange and OTC
Derivatives Markets in 2025* (September 2025) and *BIS Quarterly Review*,
December 2025, "Global FX markets when hedging takes centre stage".
Shares add to 200% because every trade involves two currencies.

Three facts matter for this design. First, spot — the product ordinary
users need — is US$ 3 trillion a day, so even a tiny on-chain share is a
large market. Second, emerging-market currencies are now 29% of turnover,
yet they are exactly the currencies banks serve worst: wide spreads, poor
weekend liquidity, high fees. Third, the market grew 28% in three years
while its access model did not change at all: banks, brokers, business
hours, two-day settlement.

## 2. The problem: a US$ 9.6 trillion market with opening hours

### 2.1 It closes

FX shuts on Friday evening (about 22:00 UTC) and reopens Sunday night.
Bitcoin does not. A crisis, an election result, a central-bank surprise,
or a war does not wait for Monday — but the price a small holder can
actually trade at does. Weekend gaps are a real, recurring loss for
anyone who cannot trade when news breaks, and spreads widen sharply in
off-hours even on weekdays.

### 2.2 It prices by size

The same EUR/USD trade costs a corporation ~0.05–0.10% in spread and a
retail user 1–3%, plus fees. In Brazil, a foreign purchase on a card
carries IOF of **3.5%** (Decree 6,306/2007, art. 15-B, as amended by
Decree 12,499/2025), on top of the bank's spread. A US$ 10,000
conversion at a 2% spread + 3.5% IOF costs **US$ 550** before any wire
fee — 5.5% to move your own money across a border. The toll is not a
law of nature. It is the price of intermediation.

### 2.3 It settles on trust, in two days

A spot FX trade agreed today typically settles in T+2, through
correspondent banks. One side pays, the other may fail before delivering
— Herstatt risk, named after the 1974 failure of Bankhaus Herstatt.
CLS Bank mitigates it for large members, at a cost, and only for members.
Everyone else bears it, or pays someone who does.

### 2.4 It needs a bank to enter

No account, no trade. No permission, no hedge. An exporter who wants to
lock a rate, a freelancer paid in euros who lives in reais, a family
receiving remittances — all of them must pass a bank's onboarding, fees,
hours, and, in many countries, capital controls. The market is open to
institutions and closed, in practice, to people.

### 2.5 The on-chain alternatives so far are permissioned or unbacked

- **Circle StableFX (Arc, 2026):** 24/7 on-chain FX, RFQ pricing, atomic
  settlement — live on Arc mainnet since 22 September 2026 (Arc mainnet
  16 September 2026) — but for approved institutions, on a company
  chain, swapping fiat-reserve stablecoins (USDC, EURC, and partner
  tokens such as BRLA, JPYC) that an issuer can freeze. Circle's own
  docs list USDC/EURC as the live swap pair; partner tokens are active
  or onboarding. It modernizes FX for banks. It does not remove the
  bank.
- **Synthetix synths (sUSD, sEUR, sJPY…):** proved on-chain forex works,
  with zero-slippage oracle pricing — but backed by a volatile crypto
  debt pool, not by bitcoin in a DLC, and with a history of debt-pool
  and oracle stress.
- **Curve / Stabull AMMs:** efficient stablecoin-to-stablecoin swaps,
  but the tokens themselves are fiat-reserve stablecoins. The FX layer
  is decentralized; the backing is not.

None of them is bitcoin-backed, permissionless, and self-custodied at
once. That gap is this project.

## 3. The generalization: from SATD to SATX

### 3.1 The theorem, in one paragraph

The Satoshi Dollar vault does not depend on the dollar. It depends on
three inputs: a mint amount `M` in currency X, a price `P0` of bitcoin
in currency X, and a hedge provider willing to take the other side.
Replace USD by any X, replace the BTC/USD feed by a BTC/X feed, and the
same vault, the same payout formula, the same roll, and the same
insurance fund produce a token worth exactly 1 unit of X. Nothing else
changes. That is the whole generalization — and it is why one audit of
the vault covers every currency, and one liquidity pool design serves
every pair.

### 3.2 Definition

For each fiat currency X with ISO 4217 code (USD, EUR, BRL, JPY, GBP,
CHF, CNY, AUD, CAD, MXN, ZAR, KRW, INR, …):

- **SATX** is a token on the ZK rollup. **1 SATX = 1 unit of X**, by
  construction of the vault below, not by a promise from an issuer.
- Minting `M` SATX locks `C = M / P0` BTC from the user and the same
  `C` BTC from a hedge provider (HP), where `P0` is BTC/X at mint.
  Total locked `T = 2C` BTC, worth `2M` in currency X at entry.
- At settlement price `P1` (BTC/X), the user receives `M / P1` BTC
  (worth exactly `M` in currency X) and the HP receives the rest.
- The HP payoff is a **2x long BTC position in currency X**:
  `HP return = 2 * (P1 / P0 - 1)`.
- Range `[0.5x, 2.0x] P0`, roll every 7 days, early roll at ±30%,
  1-hour TWAP (15-minute TWAP in a stress hour, DECISIONS.md §3), and a
  threshold oracle with **two distinct FROST group keys** — normal
  5-of-7 and stress 6-of-7, each with its own CET grid — plus a fresh
  per-vault-event nonce DKG per tier, because a FROST aggregate under
  one key proves nothing about signer count and cannot complete a
  pre-signed CET (PHASE1_PLAN.md WP7). The vault math is identical to
  SATD (§4–§6 of the Satoshi Dollar whitepaper, incorporated by
  reference); the two-key oracle construction is this paper's Phase 2
  correction to the older one-key wording.
- **SATUSD is SATD renamed.** No design change; the dollar vault is the
  first SATX vault.

**Price regimes used below (dated, illustrative — read before comparing
sections).** The currency sections were designed on different days and
do **not** share one BTC price: §§3.3–3.6 use the design base
BTC/USD US$ 90,000; §§3.7–3.13 use the then-live level US$ 47,500;
§3.14 uses the 9 December 2026 close, US$ 49,342.13. EUR crosses use
the illustrative EUR/USD 1.08 throughout, while the official tables
quoted in the same sections imply about 1.0846–1.0863, a systematic
0.39%–0.81% difference. Historical numbers are kept as designed and
labelled by regime here rather than silently rewritten; where a
number is recalculated, the arithmetic is shown in place. Current
protocol parameters live in `spec/params.json` (DECISIONS.md §§1–20).

### 3.3 Worked example — SATEUR, verified by simulation

Mint **€ 10,000 SATEUR**. Illustrative rates (not live quotes):
BTC/USD US$ 90,000, EUR/USD 1.08, so BTC/EUR = 90,000 / 1.08 =
**€ 83,333.33**.

User locks 0.120000 BTC, HP locks 0.120000 BTC. Total 0.240000 BTC
(€ 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| € 75,000.00 | -10% | 0.133333 BTC = € 10,000 | 0.106667 BTC = € 8,000 | -20.0% |
| € 91,666.67 | +10% | 0.109091 BTC = € 10,000 | 0.130909 BTC = € 12,000 | +20.0% |
| € 41,666.67 | -50% | 0.240000 BTC = € 10,000 | 0.000000 BTC = € 0 | -100.0% |
| € 166,666.67 | +100% | 0.060000 BTC = € 10,000 | 0.180000 BTC = € 30,000 | +200.0% |

The user stays at € 10,000 inside the range. The HP absorbs all
volatility, leveraged 2x, exactly as in the dollar vault.
Simulation: `simulate.py` reproduces every row above.

### 3.4 Why one collateral for all currencies matters

- **No fragmentation of trust.** A user does not need to learn a new
  custodian, bridge, or issuer per currency. The vault is the same.
- **Capital efficiency.** The HP's BTC can hedge a dollar vault, a euro
  vault, or a real vault; the protocol routes HP liquidity to the
  currency where the stability fee is highest.
- **Cross rates are arithmetic, not a market to bootstrap.** The
  SATEUR/SATUSD rate is `(BTC/USD) / (BTC/EUR)`. If both pegs hold,
  the cross holds. A pool adds speed and depth; it is not what makes
  the cross true.

### 3.5 SATBRL: the first emerging-market currency, designed (December 2026)

SATBRL is the currency where the bank cost is highest and the advantage
is easiest to measure — which is why the roadmap puts it second, right
after SATUSD and SATEUR. This section is its full design: vault math,
price feed, and cost proof. All numbers are verified by `simulate.py`.

**Vault.** Mint **R$ 10,000 SATBRL**. Researched rates, dated 8 December
2026 (not live quotes): BTC/USD US$ 90,000, USD/BRL 5.68, so BTC/BRL =
90,000 × 5.68 = **R$ 511,200**.

User locks 0.019562 BTC, HP locks 0.019562 BTC. Total 0.039124 BTC
(R$ 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| R$ 460,080.00 | -10% | 0.021735 BTC = R$ 10,000 | 0.017388 BTC = R$ 8,000 | -20.0% |
| R$ 562,320.00 | +10% | 0.017783 BTC = R$ 10,000 | 0.021340 BTC = R$ 12,000 | +20.0% |
| R$ 255,600.00 | -50% | 0.039124 BTC = R$ 10,000 | 0.000000 BTC = R$ 0 | -100.0% |
| R$ 1,022,400.00 | +100% | 0.009781 BTC = R$ 10,000 | 0.029343 BTC = R$ 30,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for a third
currency.

**Price feed — PTAX as the settlement fix.** BRL has something most
currencies do not: a central-bank reference rate with a published,
manipulation-resistant construction. The Banco Central do Brasil
publishes PTAX every business day under Resolution BCB 45/2020: four
2-minute polls of accredited dealers at random starts inside the
windows 10:00–10:10, 11:00–11:10, 12:00–12:10 and 13:00–13:10 Brasília
time, the two highest and two lowest quotes dropped on each side, the
day's PTAX being the average of the four polls, published about 13:05.
The PTAX buy/sell gap is tiny (average 0.012% over July 2026), so the
fix itself costs almost nothing. The leg binds to the exact
**midpoint** of the two sides (DECISIONS.md §20): neither vault party
is a dealer buying or selling dollars at the fix — the user is owed a
fixed BRL amount and the hedge provider takes the residual — so
either side alone would hand one party a systematic half-spread rent
(about 0.6 bps) at every settle and roll. Both sides are required
inputs; a missing side or an inverted pair refuses by name.

The DLC design follows the market's own precedent: Brazilian-real NDFs
settle in cash against PTAX. So SATBRL vaults settle and roll on the
PTAX-based BTC/BRL rate, and mint/redeem between fixings uses the live
BTC/BRL spot from the exchange set (§5). The rule is short: **PTAX
fixes the amount owed; a live quote moves the money.** PTAX is a daily
average of past quotes — nobody transacts at it — so it is the right
number to write into a contract and the wrong number to execute at.
Using it as the fixing source also makes SATBRL legible to the
institutions that already settle BRL derivatives against it.

**Cost proof, at the December 2026 rate.** US$ 10,000 → BRL at USD/BRL
5.68: the bank route (2% spread + 3.5% IOF) nets **R$ 53,676.00**; the
SFD AMM route nets **R$ 56,771.60**; the mint/redeem route nets
**R$ 56,686.46**. The saving is the same US$ 545.00 as in §6, now
**+R$ 3,095.60** at the current rate. And the 3.5% IOF figure itself
was re-verified in December 2026: Decree 12,499/2025 sets 3.5% on
general outbound FX, in force since 11 June 2025 and restored by a
Supreme Court injunction on 16 July 2025 (ADC 96, merits still pending);
investment-purpose remittances pay 1.10% and inbound FX 0.38%. The
§6 comparison is current, not stale.

**Volatility check.** The 30-day USD/BRL range to 8 December 2026 was
5.5108–5.9490, i.e. −2.98% to +4.74% around 5.68. A month of real
moves fits inside ±5%, far inside the ±30% roll trigger. For SATBRL
the roll is driven by BTC, not by the real — the HP's extra risk
versus a SATUSD vault is the real's own drift, measured in single
digits per month, not the 2x BTC swing. The EUR/BRL cross at December
2026 rates is 6.1344, so 10,000 SATEUR → SATBRL nets R$ 61,313.33 on
the AMM path.

What remains for SATBRL is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch.

### 3.6 SATJPY: the third most-traded currency, designed (December 2026)

SATJPY is the first currency of the Phase 5 long tail — and the one
where the bank is cheapest, which is exactly why it is the honest
stress test of the design. The yen is the world's third most-traded
currency (16.8% of global FX turnover, BIS Triennial Survey, April
2025) and USD/JPY is the second most-traded pair (14.3%, ~US$ 1.4
trillion/day). If SFD still wins where the bank is best, the value
proposition does not depend on the bank being bad. This section is its
full design: vault math, price feed, and cost proof. All numbers are
verified by `simulate.py`.

**Vault.** Mint **¥ 1,000,000 SATJPY** — ¥ 10,000 is about US$ 62, too
small for a worked example; ¥ 1,000,000 is the round figure, about
US$ 6,225. Researched rates, dated 8 December 2026 (not live quotes):
BTC/USD US$ 90,000, USD/JPY 160.65, so BTC/JPY = 90,000 × 160.65 =
**¥ 14,458,500**.

User locks 0.069163 BTC, HP locks 0.069163 BTC. Total 0.138327 BTC
(¥ 2,000,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| ¥ 13,012,650.00 | -10% | 0.076848 BTC = ¥ 1,000,000 | 0.061479 BTC = ¥ 800,000 | -20.0% |
| ¥ 15,904,350.00 | +10% | 0.062876 BTC = ¥ 1,000,000 | 0.075451 BTC = ¥ 1,200,000 | +20.0% |
| ¥ 7,229,250.00 | -50% | 0.138327 BTC = ¥ 1,000,000 | 0.000000 BTC = ¥ 0 | -100.0% |
| ¥ 28,917,000.00 | +100% | 0.034582 BTC = ¥ 1,000,000 | 0.103745 BTC = ¥ 3,000,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for a fourth
currency. One yen-specific detail: JPY is a zero-decimal currency
under ISO 4217 (no minor unit), so SATJPY amounts are whole yen —
there is no sub-yen dust to round.

**Price feed — the WMR 4pm London fix as the settlement fix.** Unlike
BRL, the yen has no central-bank reference rate with a published,
manipulation-resistant construction: the Bank of Japan publishes a
Tokyo-market rate, and Japanese accounting and tax practice use each
bank's TTM — the midpoint of its own TTS/TTB board, with MUFG's
board, set once a day at about 11:00 Tokyo time, as the standard. A
single bank's board is not a fixing source for a DLC. The market's own
answer is the WMR 4pm London fix, administered by FTSE Russell
(Refinitiv Benchmark Services (UK) Ltd), regulated by the FCA, and
designated a critical benchmark in 2024: for the 21 trade currencies,
including USD/JPY, executed trades are sampled every second from EBS,
LSEG Matching and Currenex across a five-minute window, 15:57:30–
16:02:30 London time, and the median bid and median offer set the fix;
the window was widened from 60 seconds to 300 in February 2015 on the
Financial Stability Board's 2014 recommendations. FX derivatives
already settle against it. So SATJPY vaults settle and roll on the
WMR-based BTC/JPY rate, and mint/redeem between fixings uses the live
BTC/JPY spot from the exchange set (§5). The rule is the same as for
PTAX: **the fix fixes the amount owed; a live quote moves the money.**
The fix is published about 16:15 London — 01:15 the next day in
Tokyo — which suits a daily roll; it is a private-sector benchmark,
not a central-bank rate, and the paper says so plainly.

**Cost proof, at the December 2026 rate.** US$ 10,000 → JPY at
USD/JPY 160.65: the bank route converts at the megabank TTB — ¥ 1.00
below mid, about 0.62% one-way (megabank board, 8 December 2026:
TTB ¥ 159.40/159.55 against mid ¥ 160.40/160.55) — and pays the
¥ 1,500 receiving fee on a foreign-currency wire converted to yen.
Recalculated on the quoted board (correction, 2026-12-17: an earlier
draft applied the ¥ 1.00 spread to the section rate 160.65 and used
TTB 159.65, which understated the saving by ¥ 2,500):
US$ 10,000 × ¥ 159.40 = ¥ 1,594,000, minus the ¥ 1,500 fee, nets
**¥ 1,592,500**; the SFD AMM route nets **¥ 1,605,696.75**
(US$ 10,000 × 160.65 × (1 − 0.0005)); the mint/redeem route nets
**¥ 1,603,288.61**. The saving is ¥ 1,605,696.75 − ¥ 1,592,500 =
**+¥ 13,196.75**, about **US$ 82.14** (13,196.75 / 160.65). This was the smallest saving in
the paper at the time — Japan has no IOF, and USD/JPY had the tightest megabank
spread of any SATX pair at the time — and the paper keeps it visible rather than
hiding it: even the best fintech route for this pair (about
0.4–0.7% all-in) costs roughly ten times the SFD AMM fee, and still
runs on banking rails with a 2–5 day SWIFT wait behind it. For JPY,
SFD wins least on price and most on 24/7 access.

**Volatility check.** The 30-day USD/JPY range to 5 December 2026 was
158.15–160.82, i.e. −1.56% to +0.11% around 160.65. A month of real
moves fits inside ±2%, far inside the ±30% roll trigger. As with BRL,
the roll is driven by BTC, not by the yen — and the yen is the calmest
of the four currencies designed so far: it is also the classic
carry-trade funding currency, which is why holding yen exposure
without a Japanese bank account is itself the use case. The EUR/JPY
cross at December 2026 rates is 173.502, so 10,000 SATEUR → SATJPY
nets ¥ 1,734,152.49 on the AMM path.

What remains for SATJPY is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch.

### 3.7 SATGBP: the fourth most-traded currency, designed (December 2026)

SATGBP is the second currency of the Phase 5 long tail — and the first
whose settlement fix is a central-bank daily spot rate. Sterling is
the world's fourth most-traded currency (10.2% of global FX turnover,
BIS Triennial Survey, April 2025, final tables June 2026) and GBP/USD
— "Cable", after the transatlantic telegraph cable that once carried
its prices — is the fourth most-traded pair (7.6%, ~US$ 715
billion/day). Sterling's story in that survey is the odd one: its
share fell from 12.9% in 2022 to 10.2% in 2025 not because it traded
less — daily turnover was flat at about US$ 967 billion — but because
everything around it grew 27%. This section is its full design: vault
math, price feed, and cost proof. All numbers are verified by
`simulate.py`.

**A note on the BTC base first.** Sections 3.3–3.6 use BTC/USD
US$ 90,000, the design base carried over from the original Satoshi
Dollar paper. On 8 December 2026 the live BTC price is about
US$ 47,500 (day's range US$ 46,065–48,720) — roughly half the design
base. This section is priced at the live level instead. The vault
ratios are identical at any price level — only the BTC amounts scale
— so the note changes nothing about the design; it corrects the
record, and it shows the design working at the price the market
actually printed that day.

**Vault.** Mint **£ 10,000 SATGBP** — about US$ 13,000 at the
December 2026 rate, the round figure. Researched rates, dated
8 December 2026 (not live quotes): BTC/USD US$ 47,500, GBP/USD 1.30,
so BTC/GBP = 47,500 / 1.30 = **£ 36,538.46**.

User locks 0.273684 BTC, HP locks 0.273684 BTC. Total 0.547368 BTC
(£ 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| £ 32,884.62 | -10% | 0.304094 BTC = £ 10,000 | 0.243275 BTC = £ 8,000 | -20.0% |
| £ 40,192.31 | +10% | 0.248804 BTC = £ 10,000 | 0.298565 BTC = £ 12,000 | +20.0% |
| £ 18,269.23 | -50% | 0.547368 BTC = £ 10,000 | 0.000000 BTC = £ 0 | -100.0% |
| £ 73,076.92 | +100% | 0.136842 BTC = £ 10,000 | 0.410526 BTC = £ 30,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for a fifth
currency. One sterling-specific detail: GBP is quoted the other way
round from the other SATX pairs so far — the market quotes GBP/USD
(pounds per dollar inverted), so the vault rate is a division,
BTC/GBP = BTC/USD ÷ GBP/USD, not a multiplication. The arithmetic is
the same; the direction is worth stating so nobody inverts it by
habit.

**Price feed — the Bank of England daily spot rate as the settlement
fix.** Sterling has what the yen does not: a central-bank reference
rate with a published table. The Bank of England publishes daily spot
exchange rates against sterling in its Statistical Interactive
Database, each London working day around 16:00 London time, covering
23 currencies, quoted as foreign currency per £ 1 (the USD series is
XUDLUSS). The published figure is fixed once printed — it never
moves after publication — which is exactly the property a DLC fixing
needs, and it is the rate UK tax and accounting practice already
cites. The honest nuance, stated plainly as with WMR: the Bank itself
says these are spot rates, not official rates — a daily market
reading, not a regulated fixing with a published
manipulation-resistant construction like PTAX or WMR. As a
construction it is weaker than either; as an institution it is
stronger — it is the central bank's own table, citable forever. So
SATGBP vaults settle and roll on the BoE-based BTC/GBP rate, and
mint/redeem between fixings uses the live BTC/GBP spot from the
exchange set (§5). The rule is the same as for PTAX and WMR: **the
fix fixes the amount owed; a live quote moves the money.** The 16:00
London publication suits a daily roll. And GBP/USD is also one of
the 21 WMR trade currencies, so the WMR 4pm London fix is the natural
second source for SATGBP's oracle diversity review — a point for
Phase 1, not a decision taken here.

**Cost proof, at the December 2026 rate.** US$ 10,000 → GBP at
GBP/USD 1.30: the bank route pays the UK high-street margin — 2.5%
to 4% across the big banks in 2026 (Barclays ~2.75–3.5%, HSBC ~2.9%,
Lloyds ~3.25%, NatWest ~3%), modelled here at 3.0% plus a £ 15 flat
fee — converting at 1.339 and netting **£ 7,453.26**; the SFD AMM
route nets **£ 7,688.46**; the mint/redeem route nets **£ 7,676.93**.
The saving is **+£ 235.20**, about **US$ 305.76**. The best fintech
route for this pair (Wise, about 0.41% + US$ 1.70 all-in on live
quotes checked November–December 2026) nets about £ 7,659.46 —
roughly eight times the SFD AMM fee, and still on banking rails,
settling through Faster Payments rather than atomically, 24/7, on
Bitcoin. For GBP, SFD wins on price and on access at once: the bank
is neither as cheap as Japan's nor as expensive as Brazil's, and the
saving lands in the middle of the paper's range.

**Volatility check.** The 30-day GBP/USD range to 7 December 2026
was 1.2918–1.3503, i.e. −0.63% to +3.87% around 1.30. Sterling fell
3.38% over the month — the largest drift of the five currencies
designed so far, driven by the dollar leg — and still a month of real
moves fits inside ±4%, far inside the ±30% roll trigger. As with BRL
and JPY, the roll is driven by BTC, not by sterling. The EUR/GBP
cross at December 2026 rates is 0.8308, so 10,000 SATEUR → SATGBP
nets £ 8,303.54 on the AMM path.

What remains for SATGBP is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch.

### 3.8 SATCHF: the sixth most-traded currency, designed (December 2026)

SATCHF is the third currency of the Phase 5 long tail — and the first
whose settlement fix is a central-bank 11am rate, and the currency
that once moved the size of the whole roll band in a single day. The
franc is the world's sixth most-traded currency (6.3% of global FX
turnover, BIS Triennial Survey, April 2025, final tables June 2026 —
6.4% in the September 2025 preliminary release), about US$ 601
billion a day, up from 5.2% in 2022; USD/CHF is the fifth
most-traded pair (4.8%, ~US$ 455 billion/day), up 60% since 2022.
The franc's story in that survey is the opposite of sterling's: its
share rose while the market grew, and it overtook both the
Australian and the Canadian dollar. This section is its full design:
vault math, price feed, and cost proof. All numbers are verified by
`simulate.py`.

**Vault.** Mint **CHF 10,000 SATCHF** — about US$ 11,682 at the
December 2026 rate, the round figure. Researched rates, dated
8 December 2026 (not live quotes): BTC/USD US$ 47,500 (the live
level, same as §3.7), USD/CHF 0.856, so BTC/CHF = 47,500 × 0.856 =
**40,660**.

User locks 0.245942 BTC, HP locks 0.245942 BTC. Total 0.491884 BTC
(CHF 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| 36,594.00 | -10% | 0.273269 BTC = CHF 10,000 | 0.218615 BTC = CHF 8,000 | -20.0% |
| 44,726.00 | +10% | 0.223584 BTC = CHF 10,000 | 0.268300 BTC = CHF 12,000 | +20.0% |
| 20,330.00 | -50% | 0.491884 BTC = CHF 10,000 | 0.000000 BTC = CHF 0 | -100.0% |
| 81,320.00 | +100% | 0.122971 BTC = CHF 10,000 | 0.368913 BTC = CHF 30,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for a sixth
currency. One franc-specific detail: CHF is quoted the same way
round as USD/BRL and USD/JPY — francs per dollar — so the vault rate
is a multiplication, BTC/CHF = BTC/USD × USD/CHF, and the cross
EUR/CHF = EUR/USD × USD/CHF. The arithmetic is the same; the
direction is worth stating so nobody divides by habit. Also note the
rate itself: USD/CHF 0.856 sits at the year's extreme — the 52-week
high was 0.85619 on 7 December 2026, so the design is priced with the
franc at its weakest against the dollar in a year (52-week low
0.76038, 26 January 2026; USD/CHF up 12.6% across the year). The
design works at any level; the note records where the level was.

**Price feed — the SNB 11am rates as the settlement fix.** The franc
has what sterling has and the yen does not: a central-bank reference
table with a published construction. The Swiss National Bank
publishes 11am franc exchange rates every business day for the euro,
US dollar, pound sterling and yen — SNB computed rates based on
Bloomberg BFIX rates, published to four decimal places. The table is
fixed once printed, which is exactly the property a DLC fixing needs,
and it is the rate Swiss tax and accounting practice already cites —
the SNB's archive reaches back to 1914, one of the longest official
exchange-rate records anywhere. The honest nuance, stated plainly as
with the Bank of England: the SNB publishes these rates "for
information purposes only" — a daily market reading, not a regulated
fixing with a published manipulation-resistant construction like PTAX
or WMR. As a construction it is weaker than either; as an
institution it is stronger — it is the central bank's own table,
citable forever. Its own table on 8 December 2026 reads 1 USD =
0.8555 CHF and 1 EUR = 0.9281 CHF, within 0.06% of the 0.856 used
here (the EUR/CHF cross it implies is 0.9281, against the design
cross 0.92448 — the 0.39% gap is the live EUR/USD, about 1.0849,
against the paper's 1.08 design base). So SATCHF vaults settle and
roll on the SNB-based BTC/CHF rate, and mint/redeem between fixings
uses the live BTC/CHF spot from the exchange set (§5). The rule is
the same as for PTAX, WMR and the BoE: **the fix fixes the amount
owed; a live quote moves the money.** The 11am publication suits a
daily roll. And USD/CHF is also one of the WMR trade currencies, so
the WMR 4pm London fix is the natural second source for SATCHF's
oracle diversity review — a point for Phase 1, not a decision taken
here.

**Cost proof, at the December 2026 rate.** US$ 10,000 → CHF at
USD/CHF 0.856: the bank route pays UBS's published markup —
Switzerland's largest bank charges 1.70% on major-currency spot up
to CHF 25,000 (1.60% to 50,000, 1.40% to 100,000, 0.40% above CHF
1,000,000, per its December 2025 price list), plus a CHF 5
outgoing-payment fee — converting at 0.84145 and netting
**CHF 8,409.48**; the SFD AMM route nets **CHF 8,555.72**; the
mint/redeem route nets **CHF 8,542.89**. The saving is
**+CHF 146.24**, about **US$ 170.84**. The best fintech route for
this pair (Wise, about 0.45% + US$ 1.70 all-in on live quotes
checked December 2026) nets about CHF 8,520.02 — roughly nine times
the SFD AMM fee, and still on banking rails, settling through the
banking system rather than atomically, 24/7, on Bitcoin. For CHF,
SFD wins on price and on access at once: the bank is neither as
cheap as Japan's nor as expensive as Brazil's, and the saving lands
near the low end of the paper's range — the franc is the
fourth-cheapest bank in the paper after the krone, the yen and the
krona — tied with ANZ's 1.7% — because Swiss banks
publish their markup and it is smaller than the UK high street's.

**Volatility check — and the 2015 precedent.** The 30-day USD/CHF
range to 7 December 2026 was 0.81276–0.85619, i.e. −5.05% to +0.02%
around 0.856. The franc drifted 5% over the month — the largest
drift of the six currencies designed so far, driven by the dollar leg
and the policy divergence (the SNB policy rate has been 0.00% since
20 June 2025, with the next decision on 10 December 2026 expected to
hold while the Fed hikes) — and still a month of real moves fits
inside ±5%, far inside the ±30% roll trigger. As with BRL, JPY and
GBP, the roll is driven by BTC, not by the franc. But the franc
carries the one precedent that tests the band itself: on 15 January
2015 the SNB abandoned the EUR/CHF 1.20 floor it had held since
2011, and EUR/CHF fell to about 0.85 intraday — roughly 30% in a
single day. The franc once moved the size of the whole roll band in
one session. The band is calibrated to a move this currency has
actually made, and a SATCHF vault open on that day would have
rolled — not broken — because the DLC range [0.5x, 2.0x] contains it
and the roll is the designed response, not a failure mode. That is
the honest stress test, and it is why the franc belongs in the paper.
The EUR/CHF cross at December 2026 rates is 0.92448, so 10,000
SATEUR → SATCHF nets CHF 9,240.18 on the AMM path.

What remains for SATCHF is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch.

### 3.9 SATAUD: the seventh most-traded currency, designed (December 2026)

SATAUD is the fourth currency of the Phase 5 long tail — and the
first settled on a central-bank 4pm rate, and the first priced at the
bottom of its own recent range. The Australian dollar is the world's
seventh most-traded currency (6.1% of global FX turnover, BIS
Triennial Survey, April 2025, final tables June 2026 — 6.4% in
2022), about US$ 582 billion a day; AUD/USD is the sixth
most-traded pair (4.9%, ~US$ 467 billion/day). The dollar's story in
that survey is a demotion: it fell from sixth to seventh, overtaken
by the franc — the currency of §3.8 — while its share slipped 0.3
points as the market grew 27%. This section is its full design:
vault math, price feed, and cost proof. All numbers are verified by
`simulate.py`.

**Vault.** Mint **AUD 10,000 SATAUD** — about US$ 6,576 at the
December 2026 rate, the round figure. Researched rates, dated
8 December 2026 (not live quotes): BTC/USD US$ 47,500 (the live
level, same as §3.7 and §3.8), AUD/USD 0.6576, so BTC/AUD = 47,500
/ 0.6576 = **72,232.36**.

User locks 0.138442 BTC, HP locks 0.138442 BTC. Total 0.276884 BTC
(AUD 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| 65,009.12 | -10% | 0.153825 BTC = AUD 10,000 | 0.123060 BTC = AUD 8,000 | -20.0% |
| 79,455.60 | +10% | 0.125856 BTC = AUD 10,000 | 0.151028 BTC = AUD 12,000 | +20.0% |
| 36,116.18 | -50% | 0.276884 BTC = AUD 10,000 | 0.000000 BTC = AUD 0 | -100.0% |
| 144,464.72 | +100% | 0.069221 BTC = AUD 10,000 | 0.207663 BTC = AUD 30,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for a seventh
currency. One dollar-specific detail: AUD is quoted the other way
round from CHF, JPY and BRL — dollars per Aussie dollar, not Aussie
dollars per dollar — so the vault rate is a division, BTC/AUD =
BTC/USD / AUD/USD, and the cross EUR/AUD = EUR/USD / AUD/USD. The
arithmetic is the same; the direction is worth stating so nobody
multiplies by habit. Also note the rate itself: AUD/USD 0.6576 sits
at the year's extreme — the 52-week low was 0.65499 on 7 December
2026, so the design is priced with the Aussie at its weakest
against the dollar in a year (52-week high 0.72777, 5 May 2026;
AUD/USD down 5.12% over the month, 1.06% over the year). The design
works at any level; the note records where the level was.

**Price feed — the RBA daily exchange rates as the settlement fix.**
The Aussie dollar has what sterling, the franc and the yen have in
different forms: a central-bank reference table with a published
construction. The Reserve Bank of Australia publishes daily exchange
rates each business day — excluding New South Wales public and bank
holidays — for the US dollar and around 18 other currencies plus
the trade-weighted index, based on market rates around 4:00 pm
Sydney time (statistical table F11.1). The table is fixed once
printed, which is exactly the property a DLC fixing needs, and it is
the rate Australian tax practice already cites — the Australian
Taxation Office has used RBA rates for its own tables since
1 January 2020. The honest nuance, stated plainly as with the Bank
of England and the SNB: the RBA describes its rates as "indications
of market value" and states they "should not be relied upon for any
regulatory or commercial purposes" — a daily market reading, not a
regulated fixing with a published manipulation-resistant construction
like PTAX or WMR. As a construction it is weaker than either; as an
institution it is stronger — it is the central bank's own table,
citable forever. Its own table on 8 December 2026 reads 1 AUD =
0.6561 USD and 1 AUD = 0.6040 EUR, within 0.23% of the 0.6576 used
here (the EUR/AUD cross it implies is 1.65563, against the design
cross 1.64234 — the 0.81% gap is the live EUR/USD, about 1.0863,
against the paper's 1.08 design base). So SATAUD vaults settle and
roll on the RBA-based BTC/AUD rate, and mint/redeem between fixings
uses the live BTC/AUD spot from the exchange set (§5). The rule is
the same as for PTAX, WMR, the BoE and the SNB: **the fix fixes the
amount owed; a live quote moves the money.** The 4pm publication
suits a daily roll. And AUD/USD is also one of the WMR trade
currencies, so the WMR 4pm London fix is the natural second source
for SATAUD's oracle diversity review — a point for Phase 1, not a
decision taken here.

**Cost proof, at the December 2026 rate.** US$ 10,000 → AUD at
AUD/USD 0.6576 (1.52068 AUD per dollar): the bank route pays
Commonwealth Bank's monitored FX margin — Australia's largest bank
charges 2.5% on AUD/USD (BER benchmark of monitored rates, updated
9 December 2026: CommBank 0.6421 against a mid-market 0.6585; 4.4%
on average across the 35 AUD corridors it tracks), with the digital
transfer fee waived for eligible transfers — converting at 1.48266
AUD per dollar and netting **AUD 14,826.64**; the SFD AMM route nets
**AUD 15,199.21**; the mint/redeem route nets **AUD 15,176.41**. The
saving is **+AUD 372.57**, about **US$ 245.00**. The best fintech
route for this pair (Wise, 0.28% + US$ 0.52 on its USD→AUD business
pricing, checked December 2026; 0.45% on a live AUD→USD quote
collected 7 December 2026) nets about AUD 15,163.44 — roughly five
and a half times the SFD AMM fee, and still on banking rails,
settling through the banking system rather than atomically, 24/7, on
Bitcoin. For AUD, SFD wins on price and on access at once: the bank
is the fifth-most expensive in the paper after Brazil's, Mexico's,
Canada's and Britain's, and the saving lands near the top of the paper's range —
the fifth-largest in dollars after the real, the peso, the loonie and sterling — because
the big-four banks' retail margins are wide even on a major pair.

**Volatility check — priced at the low.** The 30-day AUD/USD range
to 8 December 2026 was 0.65758–0.69234, i.e. −0.00% to +5.28%
around 0.6576. The design rate sits exactly at the 30-day low: the
Aussie fell 5% in a month, and a month of real moves still fits
inside ±5.3%, far inside the ±30% roll trigger. As with BRL, JPY,
GBP and CHF, the roll is driven by BTC, not by the Aussie. But the
Aussie carries its own honest note: it is the classic commodity
currency — iron ore, coal and LNG exports priced in dollars, so its
terms of trade move with commodity prices and with China — and it is
falling while its central bank tightens: the RBA held its cash rate
at 4.85% on 8 December 2026, an 18-year high after five hikes in the
year (3.60% to 4.85%), with unemployment and inflation both at 4.9%,
and the currency still printed its low for the year. High rates did
not hold it up; the dollar leg and risk sentiment did the moving.
The EUR/AUD cross at December 2026 rates is 1.64234, so 10,000
SATEUR → SATAUD nets AUD 16,415.15 on the AMM path.

What remains for SATAUD is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch.

### 3.10 SATCAD: the eighth most-traded currency, designed (December 2026)

SATCAD is the fifth currency of the Phase 5 long tail — and the
first settled on a daily average rather than a point-in-time fix, and
one with the second-tightest 30-day range width in the paper so far (1.96% of the design rate; only the yen's 1.66% is tighter). The Canadian
dollar is the world's eighth most-traded currency (5.8% of global FX
turnover, BIS Triennial Survey, April 2025, final tables June 2026 —
6.2% in 2022), about US$ 552 billion a day; USD/CAD is the fifth
most-traded pair (5.3%, ~US$ 504 billion/day). The loonie's story in
that survey is the same demotion as the Aussie's in §3.9: it fell
from seventh to eighth, overtaken by the franc — the currency of
§3.8 — while its share slipped 0.4 points as the market grew 27%.
This section is its full design: vault math, price feed, and cost
proof. All numbers are verified by `simulate.py`.

**Vault.** Mint **CAD 10,000 SATCAD** — about US$ 7,015 at the
December 2026 rate, the round figure. Researched rates, dated
8 December 2026 (not live quotes): BTC/USD US$ 47,500 (the live
level, same as §3.7, §3.8 and §3.9), USD/CAD 1.4256, so BTC/CAD =
47,500 × 1.4256 = **67,716.00** — an exact round number, a
coincidence of the two levels, not a design choice.

User locks 0.147676 BTC, HP locks 0.147676 BTC. Total 0.295351 BTC
(CAD 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| 60,944.40 | -10% | 0.164084 BTC = CAD 10,000 | 0.131267 BTC = CAD 8,000 | -20.0% |
| 74,487.60 | +10% | 0.134251 BTC = CAD 10,000 | 0.161101 BTC = CAD 12,000 | +20.0% |
| 33,858.00 | -50% | 0.295351 BTC = CAD 10,000 | 0.000000 BTC = CAD 0 | -100.0% |
| 135,432.00 | +100% | 0.073838 BTC = CAD 10,000 | 0.221513 BTC = CAD 30,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for an eighth
currency. One loonie-specific detail: CAD is quoted like CHF, JPY
and BRL — loonies per dollar, not dollars per loonie — so the vault
rate is a multiplication, BTC/CAD = BTC/USD × USD/CAD, and the cross
EUR/CAD = EUR/USD × USD/CAD. The arithmetic is the same; the
direction is worth stating so nobody divides by habit. Also note the
rate itself: USD/CAD 1.4256 sits 0.90% below the 52-week high of
1.43848 (22 November 2026), so the design is priced with the loonie
near its weakest against the dollar in a year (52-week low 1.34818,
29 January 2026; USD/CAD up 5.74% across the year). The design works
at any level; the note records where the level was.

**Price feed — the Bank of Canada daily exchange rate as the settlement fix.**
The loonie has what sterling, the franc, the yen and the Aussie have
in different forms: a central-bank reference table with a published
construction — but Canada's is a different animal. Since 1 May 2017
the Bank of Canada has published a single indicative daily exchange
rate per currency, once a day by 16:30 Eastern time: a daily average,
the truncated mean of LSEG indicative quotes collected every minute
from 8:00 to 16:00 ET, for 26 currencies (the old noon and closing
rates were discontinued on that date). The rate is fixed once
printed, which is exactly the property a DLC fixing needs. The honest
nuance, stated plainly as with the Bank of England, the SNB and the
RBA: the Bank states its rates are "indicative only and are not meant
as a benchmark for executing FX trades" — a daily market reading, not
a regulated fixing with a published manipulation-resistant
construction like PTAX or WMR. But the construction itself is arguably
the strongest of the daily tables in this paper: a truncated mean over
eight hours of minute-by-minute quotes cannot be pushed by a single
print, the way a 4pm snapshot can. The trade-off is the other way
round — a daily average is not a snapshot of any moment, so a vault
that settles on it settles on the day's average move, not on the price
at any instant. Its own table on 8 December 2026 reads 1 USD =
1.4256 CAD — the design rate itself, so for SATCAD the settlement fix
and the design rate are the same number, and the EUR/CAD cross it
implies is 1.53965. So SATCAD vaults settle and roll on the
BoC-based BTC/CAD rate, and mint/redeem between fixings uses the live
BTC/CAD spot from the exchange set (§5). The rule is the same as for
PTAX, WMR, the BoE, the SNB and the RBA: **the fix fixes the amount
owed; a live quote moves the money.** The 16:30 publication suits a
daily roll. And USD/CAD is also one of the WMR trade currencies, so
the WMR 4pm London fix is the natural second source for SATCAD's
oracle diversity review — a point for Phase 1, not a decision taken
here.

**Cost proof, at the December 2026 rate.** US$ 10,000 → CAD at
USD/CAD 1.4256 (C$ 14,256 gross): the bank route pays Royal Bank of
Canada's published rate — Canada's largest bank posted 1.3816 CAD per
US dollar on the morning of 8 December 2026, 3.13% below the market
rate, plus a C$ 45 outgoing wire fee — converting at 1.3816 and
netting **C$ 13,771.00**; the SFD AMM route nets **C$ 14,248.87**;
the mint/redeem route nets **C$ 14,227.50**. The saving is
**+C$ 477.87**, about **US$ 335.21**. The best fintech route for this
pair (Wise, US$ 35.28 fee on its USD→CAD quote checked 8 December
2026) nets about C$ 14,218.66 — roughly five times the SFD AMM fee,
and still on banking rails, settling through the banking system
rather than atomically, 24/7, on Bitcoin. For CAD, SFD wins on price
and on access at once: RBC is near the expensive end of the five
banks compared that day — National Bank was best at 2.28% below
market, Scotiabank worst at 3.17%, the average 2.77% — and the saving
lands near the top of the paper's range, the third-largest in dollars
after the real and the Mexican peso, because even the cheapest Big Five rate still sits
more than 2% off the market.

**Volatility check — near the calmest month in the paper.** The 30-day
USD/CAD range to 8 December 2026 was 1.41054–1.43848, i.e. −1.06% to
+0.90% around 1.4256. A month of real moves fits inside ±1.1% — the
second-tightest 30-day range width so far — 1.96% of the design
rate, behind only the yen at 1.66% (a range's width is not its
largest one-sided distance) — far inside the ±30% roll trigger. As with BRL, JPY, GBP, CHF and AUD,
the roll is driven by BTC, not by the loonie. But the loonie carries
its own honest note: it is the classic petrocurrency — crude oil is
Canada's largest export, so its terms of trade move with the oil
price — and it is falling while its central bank tightens: the Bank of
Canada held its overnight rate at 2.50% on 8 December 2026 after
hiking 25 basis points on 28 October (its first hike since July 2023;
prime 4.70%), with a second hike to 2.75% widely expected at the next
day's decision, and the currency still sat near its low for the year.
High rates did not hold it up; oil did the moving — WTI closed near
US$ 81.28 on 8 December after four straight down days on robust
supply, and Western Canadian Select, the heavy crude Canadian
producers actually sell, was US$ 59.09 on 7 December, a US$ 22.50
discount to WTI. The EUR/CAD cross at December 2026 rates is
1.53965, so 10,000 SATEUR → SATCAD nets C$ 15,388.78 on the AMM path.

What remains for SATCAD is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch.

### 3.11 SATNZD: the fifteenth most-traded currency, designed (December 2026)

SATNZD is the sixth currency of the Phase 5 long tail — and the
smallest share of the nine currencies designed so far, and the first
priced at its own 52-week low. The New Zealand dollar is the world's
fifteenth most-traded currency (1.5% of global FX turnover, BIS
Triennial Survey, April 2025, final tables June 2026 — 1.7% in
2022), about US$ 147 billion a day; NZD/USD is the fourteenth
most-traded pair (1.2%, ~US$ 119 billion/day, of which US$ 43
billion spot). The kiwi's story in that survey is the same slow
demotion as the Aussie's in §3.9 and the loonie's in §3.10: it fell
from 1.7% to 1.5% while the market grew 27%. But the kiwi completes
something the other two do not: it was the last of the G10 set
designed at the time — USD, EUR, JPY, GBP, CHF, AUD, CAD and now NZD are all
designed, and only the Swedish krona and the Norwegian krone remained
undesigned (designed since, in §3.12 and §3.13). This section is its full design: vault math, price feed,
and cost proof. All numbers are verified by `simulate.py`.

**Vault.** Mint **NZ$ 10,000 SATNZD** — about US$ 5,401 at the
December 2026 rate, the round figure. Researched rates, dated
8 December 2026 (not live quotes): BTC/USD US$ 47,500 (the live
level, same as §3.7, §3.8, §3.9 and §3.10), NZD/USD 0.5401, so
BTC/NZD = 47,500 / 0.5401 = **87,946.68**.

User locks 0.113705 BTC, HP locks 0.113705 BTC. Total 0.227411 BTC
(NZ$ 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| 79,152.01 | -10% | 0.126339 BTC = NZ$ 10,000 | 0.101071 BTC = NZ$ 8,000 | -20.0% |
| 96,741.34 | +10% | 0.103368 BTC = NZ$ 10,000 | 0.124042 BTC = NZ$ 12,000 | +20.0% |
| 43,973.34 | -50% | 0.227411 BTC = NZ$ 10,000 | 0.000000 BTC = NZ$ 0 | -100.0% |
| 175,893.35 | +100% | 0.056853 BTC = NZ$ 10,000 | 0.170558 BTC = NZ$ 30,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for a ninth
currency. One kiwi-specific detail: NZD is quoted like GBP, EUR and
AUD — dollars per kiwi, not kiwis per dollar — so the vault rate is
a division, BTC/NZD = BTC/USD / NZD/USD, and the cross EUR/NZD =
EUR/USD / NZD/USD. The arithmetic is the same; the direction is
worth stating so nobody multiplies by habit. Also note the rate
itself: NZD/USD 0.5401 sits 0.74% above the 52-week low of 0.53611
(3 December 2026), so the design is priced with the kiwi at its
weakest against the dollar in a year (52-week high 0.60927, 28
January 2026; NZD/USD down 6.69% across the year). The design works
at any level; the note records where the level was.

**Price feed — the Reserve Bank of New Zealand B1 table as the settlement fix.**
The kiwi has what sterling, the franc, the yen, the Aussie and the
loonie have in different forms: a central-bank reference table with
a published construction — but New Zealand's is the most honest
about what it is. The Reserve Bank publishes daily exchange rates
for the New Zealand dollar against 17 currencies (its B1 statistical
series), alongside the trade-weighted index, each business day at
around 3pm New Zealand time. Since 1 May 2015 the rates are the
WM/LSEG 2:00pm fixes from the New Zealand Financial Markets
Association — a real fixing construction, produced by the same
house that produces the WMR fixes, not a snapshot taken by the
bank itself. The rate is fixed once printed, which is exactly the
property a DLC fixing needs. The honest nuance, stated plainly as
with the Bank of England, the SNB, the RBA and the Bank of Canada:
the table is a daily market reading published by a central bank, not
a regulated fixing with a published manipulation-resistant
construction like PTAX or WMR itself — the WM 2pm fix is a
commercial fixing, and the RBNZ republishes it rather than
regulating it. But the construction is arguably the cleanest of the
daily tables in this paper: a 2pm fix from the WMR house is the
closest thing to a WMR fix a central-bank table can offer without
being one. Its own table on 8 December 2026 reads 1 NZD = 0.5401
USD — the design rate itself, so for SATNZD the settlement fix and
the design rate are the same number, and the EUR/NZD cross it
implies is 1.99963. So SATNZD vaults settle and roll on the
RBNZ-based BTC/NZD rate, and mint/redeem between fixings uses the
live BTC/NZD spot from the exchange set (§5). The rule is the same
as for PTAX, WMR, the BoE, the SNB, the RBA and the BoC: **the fix
fixes the amount owed; a live quote moves the money.** The 3pm
publication suits a daily roll. And NZD/USD is also one of the WMR
trade currencies, so the WMR 4pm London fix is the natural second
source for SATNZD's oracle diversity review — a point for Phase 1,
not a decision taken here.

**Cost proof, at the December 2026 rate.** US$ 10,000 → NZD at
USD/NZD 1.851509 (NZ$ 18,515.09 gross): the bank route pays ANZ Bank
New Zealand's published rate — the country's largest bank does not
publish one standard markup, but its international money transfer
board buying rate sat 1.67–1.71% below the RBNZ official rate on
the 9–10 December 2026 boards (buy 1.8139/1.8132 vs official
1.8448), modelled here at 1.7% below official, with a NZ$ 0
digital transfer fee (ANZ fees schedule effective 1 December
2026) — converting at 1.7% below official and netting
**NZ$ 18,200.33**; the SFD AMM route nets **NZ$ 18,505.83**; the
mint/redeem route nets **NZ$ 18,478.08**. The saving is
**+NZ$ 305.50**, about **US$ 165.00**. The best fintech route for
this pair (Wise, 0.31% + US$ 7.34 on bank-account funding, checked
December 2026, applied at the 8 December RBNZ rate) nets about
NZ$ 18,444.10 — roughly five times the SFD AMM fee, and still on
banking rails, settling through the banking system rather than
atomically, 24/7, on Bitcoin. For NZD, SFD wins on price and on
access at once: the saving lands mid-range in the paper, the
seventh-largest in dollars, because ANZ's 1.7% margin is thinner than
the Canadian, British and Australian bank margins in this paper —
only the krone's, the yen's and the krona's banks are cheaper — and still the AMM beats it by
NZ$ 305.50.

**Volatility check — near the weak end of its own year.** The
30-day NZD/USD range to 8 December 2026 was 0.53611–0.56496, i.e.
−0.74% to +4.60% around 0.5401. A month of real moves fits inside
±4.6% — wider than the loonie's ±1.1% but far inside the ±30% roll
trigger. The design rate sits 0.74% above its 52-week low, near the
weak end of its own year, though the franc (0.02% from its weak end)
and the Aussie (0.40%) sit nearer theirs. As with BRL, JPY, GBP, CHF, AUD and CAD, the roll is
driven by BTC, not by the kiwi. But the kiwi carries its own honest
note: it is the classic dairy currency — dairy is New Zealand's
largest export, NZ$ 23.8 billion in 2024, 34% of merchandise
exports, with about 95% of milk production exported — and it is
falling while its central bank hikes: the Reserve Bank held the
Official Cash Rate at 2.75% on 8 December 2026 and hiked 25 basis
points to 3.00% the next day, its third hike since the Middle East
conflict began, with a projected peak of about 3.50% in late 2027
and annual inflation expected to reach 4.3% in the December
quarter. High rates did not hold it up; the milk price and risk
appetite did the moving — the trade-weighted kiwi had fallen about
5% since September, and NZD/USD about 7.9% since the September
Monetary Policy Statement. The EUR/NZD cross at December 2026 rates
is 1.99963, so 10,000 SATEUR → SATNZD nets NZ$ 19,986.30 on the
AMM path.

What remains for SATNZD is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch.

### 3.12 SATSEK: the thirteenth most-traded currency, designed (December 2026)

SATSEK is the seventh currency of the Phase 5 long tail — and the
only top-20 currency in the BIS survey whose turnover fell. The
Swedish krona is the world's thirteenth most-traded currency (1.7%
of global FX turnover, BIS Triennial Survey, April 2025, final
tables June 2026 — 2.2% in 2022), about US$ 158 billion a day;
USD/SEK is the thirteenth most-traded pair (1.1%, ~US$ 102
billion/day). The krona's story in that survey is unique in this
paper: every other top-20 currency grew, some by double digits, and
the krona shrank 5.4% in dollars (US$ 167 billion to US$ 158
billion) while the market grew 27%. But the krona completes
something no other currency in this paper does: with it, nine of
the ten G10 currencies are designed — USD, EUR, JPY, GBP, CHF,
AUD, CAD, NZD and now SEK — and §3.13 completes the set with NOK. This section is its full design: vault math, price
feed, and cost proof. All numbers are verified by `simulate.py`.

**Vault.** Mint **kr 10,000 SATSEK** — about US$ 966 at the
December 2026 rate, the round figure. Researched rates, dated
8 December 2026 (not live quotes): BTC/USD US$ 47,500 (the live
level, same as §3.7, §3.8, §3.9, §3.10 and §3.11), USD/SEK 10.3554,
so BTC/SEK = 47,500 × 10.3554 = **491,881.50**.

User locks 0.020330 BTC, HP locks 0.020330 BTC. Total 0.040660 BTC
(kr 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| 442,693.35 | -10% | 0.022589 BTC = kr 10,000 | 0.018071 BTC = kr 8,000 | -20.0% |
| 541,069.65 | +10% | 0.018482 BTC = kr 10,000 | 0.022178 BTC = kr 12,000 | +20.0% |
| 245,940.75 | -50% | 0.040660 BTC = kr 10,000 | 0.000000 BTC = kr 0 | -100.0% |
| 983,763.00 | +100% | 0.010165 BTC = kr 10,000 | 0.030495 BTC = kr 30,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for a tenth
currency. One krona-specific detail: SEK is quoted like BRL, JPY
and CAD — kronor per dollar, not dollars per krona — so the vault
rate is a multiplication, BTC/SEK = BTC/USD × USD/SEK, and the
cross EUR/SEK = EUR/USD × USD/SEK. The arithmetic is the same; the
direction is worth stating so nobody divides by habit. Also note
the rate itself: USD/SEK 10.3554 sits 0.79% below the 52-week high
of 10.43792 (3 December 2026), so the design is priced with the
krona at its weakest against the dollar in a year (52-week low
8.7385, 26 January 2026; USD/SEK up 11.59% across the year, 12.25%
year to date). The design works at any level; the note records
where the level was.

**Price feed — the Riksbank rate as the settlement fix, and the
rate is not the Riksbank's.** The krona has what no other currency
in this paper has: a central-bank reference table whose own bank
says it does not set the rates. Since 27 November 2023, the
exchange rates published by Sveriges Riksbank are set by the
European Central Bank — the daily concertation procedure, normally
around 14:10 CET — and converted by the Riksbank to rates against
Swedish kronor, published every Swedish business day at 16:15.
They are mid-market rates, and the Riksbank states plainly that
they are indicative only and "should not be used for transactional
purposes". The honest nuance, stated plainly as with the Bank of
England, the SNB, the RBA, the Bank of Canada and the RBNZ:
Sweden's central bank runs no fixing of its own — it republishes
Frankfurt's — and USD/SEK is not even quoted directly by the ECB,
it is derived as EUR/SEK divided by EUR/USD. But the rate is fixed
once published at 16:15, which is exactly the property a DLC
fixing needs, and the construction is the most transparent of the
daily tables in this paper: a named time, a named procedure, a
named administrator. Its own table on 8 December 2026 reads 1 USD
= 10.3554 SEK — the design rate itself, so for SATSEK the
settlement fix and the design rate are the same number. One
consequence of the derivation is worth stating, because the paper
computes every cross from its design EUR/USD of 1.08: the official
EUR/SEK on 8 December 2026 is 11.2315, which implies EUR/USD
1.0846, so the paper's EUR/SEK cross of 11.183832 sits 0.42%
below the official table. That is the same convention as every
previous cross in this paper, and the gap is recorded here rather
than hidden. So SATSEK vaults settle and roll on the
Riksbank-based BTC/SEK rate, and mint/redeem between fixings uses
the live BTC/SEK spot from the exchange set (§5). The rule is the
same as for PTAX, WMR, the BoE, the SNB, the RBA, the BoC and the
RBNZ: **the fix fixes the amount owed; a live quote moves the
money.** The 16:15 publication suits a daily roll. And USD/SEK is
also one of the WMR trade currencies, so the WMR 4pm London fix is
the natural second source for SATSEK's oracle diversity review — a
point for Phase 1, not a decision taken here.

**Cost proof, at the December 2026 rate.** US$ 10,000 → SEK at
USD/SEK 10.3554 (kr 103,554.00 gross): the bank route pays SEB's
spot board — Skandinaviska Enskilda Banken, one of Sweden's
largest banks, publishes avista (spot) rates for payments and
transfers, refreshed every half hour on trading days; its USD board
captured 8 December 2026 at 20:52 UTC read buy 10.2664, sell
10.4187, a 1.47% spread against the official 10.3554. The customer
sells dollars, so the bank buys at 10.2664 — 0.86% below official,
the third-thinnest bank margin in this paper (after the krone's 0.28%
and the yen's 0.62%; ANZ 1.7%, UBS 1.70%,
CommBank 2.5%, RBC 3.13% are wider), with no separate transfer fee modelled:
the avista board rate carries the cost — converting at the buy
rate and netting **kr 102,664.00**; the SFD AMM route nets
**kr 103,502.22**; the mint/redeem route nets **kr 103,347.00**.
The saving is **+kr 838.22**, about **US$ 80.95**. The best
fintech route for this pair (Wise, 0.30% + US$ 7.60 on
bank-transfer funding — a two-point fit from December 2026 quotes
via the Wise Comparison API: US$ 10.59 on US$ 1,000, US$ 15.07 on
US$ 2,500, US$ 22.55 on US$ 5,000, all at the mid-market rate —
applied at the 8 December Riksbank rate) nets about
kr 103,164.64 — roughly seven and a half times the SFD AMM fee,
and still on banking rails, settling through the banking system
rather than atomically, 24/7, on Bitcoin. For SEK, SFD wins on
price and on access at once: the saving lands eighth-largest in
dollars in the paper, the third-smallest, ahead of only the yen and the krone —
because SEB's 0.86% is the third-thinnest bank margin in the paper, after the
krone's 0.28% and the yen's 0.62% — and still
the AMM beats it by kr 838.22.

**Volatility check — the second-widest 30-day range width in the paper at the time.** The
30-day USD/SEK range to 8 December 2026 was 9.76198–10.43792, i.e.
−5.73% to +0.80% around 10.3554. A month of real moves fits inside
±5.8% — 6.53% of the design rate wide, behind only the real at
7.71%, but far inside the ±30% roll trigger. As with BRL, JPY, GBP, CHF, AUD, CAD
and NZD, the roll is driven by BTC, not by the krona. But the
krona carries its own honest note: it is the classic
industrial-export currency — vehicles, machinery and telecom
equipment dominate Sweden's exports, so its terms of trade move
with world manufacturing demand — and it is falling while its
central bank hikes: the Riksbank lifted its policy rate to 2.00%
on 4 November 2026, its first hike in three years, with a further
rise expected in the coming year, and the krona still printed its
weakest level of the year a month later — USD/SEK up 4.73% in a
month (the krona itself down 4.52%: a currency is worth 1/(1+x)
after its pair rises x) and 12.25% year to date. High rates did not hold it up; risk
appetite and the dollar did the moving — the same story as the
kiwi, the Aussie and the loonie, only with the third-thinnest bank
margin in the paper. And the history is instructive: from
September 2023 to January 2024 the Riksbank sold US$ 8 billion
and € 2 billion against kronor, hedging about a quarter of its
SEK 430 billion of foreign-exchange reserves and maintaining the
hedge through FX swaps — officially risk management, widely read
as covert intervention after EUR/SEK peaked at 11.9872 on
18 September 2023, the krona's weakest level on record, just short
of 12 — and the krona
still spent 2026 falling to its weakest level of the year. The
world's oldest central bank (1668) could not hold it up by selling
dollars, either. The EUR/SEK cross at December 2026 rates is
11.183832, so 10,000 SATEUR → SATSEK nets kr 111,782.40 on the
AMM path.

What remains for SATSEK is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch.

### 3.13 SATNOK: the sixteenth most-traded currency, designed (December 2026)

SATNOK is the eighth currency of the Phase 5 long tail — and the
last G10 currency. The Norwegian krone is the world's sixteenth
most-traded currency (1.3% of global FX turnover, BIS Triennial
Survey, April 2025, final tables June 2026 — 1.7% in 2022), about
US$ 127 billion a day; USD/NOK is one of the twenty most-traded
pairs (0.9%, ~US$ 83 billion/day). The krone's story in that survey
is the same slow demotion as the krona's in §3.12 and the kiwi's in
§3.11: turnover was roughly flat in dollars (about US$ 127 billion,
the same as in 2022) while the market grew 27%, so its share fell
0.4 points. But the krone completes something no other currency in
this paper does: with it, all ten G10 currencies are designed — USD,
EUR, JPY, GBP, CHF, AUD, CAD, NZD, SEK and now NOK. This section
is its full design: vault math, price feed, and cost proof. All
numbers are verified by `simulate.py`.

**Vault.** Mint **kr 10,000 SATNOK** — about US$ 1,014 at the
December 2026 rate, the round figure. Researched rates, dated
8 December 2026 (not live quotes): BTC/USD US$ 47,500 (the live
level, same as §3.7, §3.8, §3.9, §3.10, §3.11 and §3.12), USD/NOK
9.8612, so BTC/NOK = 47,500 × 9.8612 = **468,407.00**.

User locks 0.021349 BTC, HP locks 0.021349 BTC. Total 0.042698 BTC
(kr 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| 421,566.30 | -10% | 0.023721 BTC = kr 10,000 | 0.018977 BTC = kr 8,000 | -20.0% |
| 515,247.70 | +10% | 0.019408 BTC = kr 10,000 | 0.023290 BTC = kr 12,000 | +20.0% |
| 234,203.50 | -50% | 0.042698 BTC = kr 10,000 | 0.000000 BTC = kr 0 | -100.0% |
| 936,814.00 | +100% | 0.010674 BTC = kr 10,000 | 0.032023 BTC = kr 30,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for an
eleventh currency. One krone-specific detail: NOK is quoted like
BRL, JPY, CAD and SEK — kroner per dollar, not dollars per krone —
so the vault rate is a multiplication, BTC/NOK = BTC/USD × USD/NOK,
and the cross EUR/NOK = EUR/USD × USD/NOK. The arithmetic is the
same; the direction is worth stating so nobody divides by habit.
Also note the rate itself: USD/NOK 9.8612 sits 7.81% above the
52-week low of 9.14688 (11 May 2026) and 3.73% below the 52-week
high of 10.24306 (17 December 2025), so the design is priced
mid-range in its own year — neither at a low like the kiwi nor at a
high like the krona (USD/NOK up 3.61% in the month, down 2.32% over
the year). The design works at any level; the note records where
the level was.

**Price feed — the Norges Bank rate as the settlement fix, and the
rate is a middle rate, not a transaction price.** The krone has
what the krona has in a different form: a central-bank reference
table with a published construction — but Norway's is the most
explicit about what it is not. Norges Bank publishes daily exchange
rates for roughly 40 currencies each business day: middle rates,
the mid-point between buying and selling rates in the interbank
market at a given time, based on market rates observed around
14:15 CET, published at approximately 16:00 CET. The bank says
plainly that the rates are "only intended to serve as an indication,
and are not binding on Norges Bank or other banks". The honest
nuance, stated plainly as with the Bank of England, the SNB, the
RBA, the Bank of Canada, the RBNZ and the Riksbank: the table is a
daily market reading published by a central bank, not a regulated
fixing with a published manipulation-resistant construction like
PTAX or WMR itself. And the USD figure itself is derived: the
table's USD/NOK 9.8612 equals the same day's ECB concertation
EUR/NOK 10.6955 divided by EUR/USD 1.0846 — the same derivation as
SEK's USD rate in §3.12. One consequence of the derivation is worth
stating, because the paper computes every cross from its design
EUR/USD of 1.08: the official EUR/NOK on 8 December 2026 is
10.6955, which implies EUR/USD 1.0846, so the paper's EUR/NOK cross
of 10.650096 sits 0.42% below the official table — the same 0.42%
gap as SEK, because both derive from the same implied EUR/USD
1.0846. That is the same convention as every previous cross in this
paper, and the gap is recorded here rather than hidden. But the rate
is fixed once published at ~16:00, which is exactly the property a
DLC fixing needs. Its own table on 8 December 2026 reads 1 USD =
9.8612 NOK — the design rate itself, so for SATNOK the settlement
fix and the design rate are the same number. So SATNOK vaults settle
and roll on the Norges Bank-based BTC/NOK rate, and mint/redeem
between fixings uses the live BTC/NOK spot from the exchange set
(§5). The rule is the same as for PTAX, WMR, the BoE, the SNB, the
RBA, the BoC, the RBNZ and the Riksbank: **the fix fixes the amount
owed; a live quote moves the money.** The ~16:00 publication suits
a daily roll. And USD/NOK is also one of the WMR trade currencies,
so the WMR 4pm London fix is the natural second source for SATNOK's
oracle diversity review — a point for Phase 1, not a decision taken
here.

**Cost proof, at the December 2026 rate.** US$ 10,000 → NOK at
USD/NOK 9.8612 (kr 98,612.00 gross): the bank route pays DNB's
transfer board — DNB, Norway's largest bank, sets its transfer
(overførsel) rates once a day at 09:00; its USD board for
8 December 2026 read buy 9.8340, sell 9.9280, a 0.95% spread
against the official 9.8612. The customer sells dollars, so the
bank buys at 9.8340 — 0.28% below official, the thinnest bank
margin in this paper (SEB's 0.86% was thinnest), with no separate
transfer fee modelled: the board rate carries the cost, the same
convention as SEK — converting at the buy rate and netting
**kr 98,340.00**; the SFD AMM route nets **kr 98,562.69**; the
mint/redeem route nets **kr 98,414.87**. The saving is
**+kr 222.69**, about **US$ 22.58**. The best fintech route for
this pair (Wise, 0.39% on a single December 2026 quote — US$ 27.10
on US$ 7,000 at the mid-market rate, bank-transfer funding —
applied at the 8 December Norges Bank rate) nets about
kr 98,230.23 — less than the bank. That is the first currency in
this paper where the bank beats the best fintech route, and it
happens because DNB's 0.28% margin is thinner than Wise's 0.39%
fee: the fintech's edge disappears when the bank's margin is
thinner than its fee. For NOK, SFD wins on price and on access at
once, but by the smallest margin in the paper — the saving lands
smallest in dollars, ahead of nothing, because DNB is the cheapest
bank in the paper — and still the AMM beats it by kr 222.69, and
beats Wise by kr 332.46.

**Volatility check — the smallest saving in the paper.** The
30-day USD/NOK range to 8 December 2026 was 9.38746–9.95737, i.e.
−4.80% to +0.98% around 9.8612. A month of real moves fits inside
±4.9% — wider than the loonie's ±1.1% and the kiwi's ±4.6%, but far
inside the ±30% roll trigger. As with BRL, JPY, GBP, CHF, AUD, CAD,
NZD and SEK, the roll is driven by BTC, not by the krone. But the
krone carries its own honest note: it is the classic petrocurrency —
oil and gas were 22.7% of Norway's value added and about 57% of its
goods exports in 2025, and Norwegian gas supplied more than 30% of
EU and UK gas consumption in 2025, making Norway Europe's largest
gas supplier — and it is falling while its central bank hikes and
oil sits near US$ 98 a barrel: Norges Bank held its policy rate at
4.50% on 8 December 2026 (hiked 25 basis points on 24 September,
its second hike of the cycle; next decision 17 December), with Brent
at US$ 98.28 a barrel on 1 December, up 53% on a year earlier — and
the krone still fell 3.48% in a month (USD/NOK up 3.61%). High rates and high oil
prices did not hold it up; risk appetite and the dollar did the
moving — the same story as the kiwi, the Aussie, the loonie and the
krona, only with the thinnest bank margin in the paper and the
smallest saving. And the history is instructive in the other
direction: Norway saved the oil money instead of spending it — the
Government Pension Fund Global, the world's largest sovereign
wealth fund, was worth NOK 22,014 billion at 30 September 2026,
about US$ 2.2 trillion, owning about 1.5% of all listed shares in
the world, and the fiscal rule lets the budget spend only about 3%
of it a year (2.8% in the 2026 budget). The country that best
managed an oil windfall still cannot hold its currency up by
hiking. The EUR/NOK cross at December 2026 rates is 10.650096, so
10,000 SATEUR → SATNOK nets kr 106,447.71 on the AMM path.

What remains for SATNOK is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch.

### 3.14 SATMXN: the fourteenth most-traded currency, designed (December 2026)

SATMXN is the ninth currency of the Phase 5 long tail — and the
first designed after the G10 set was completed, and the second
emerging-market currency after SATBRL. The Mexican peso is the
world's fourteenth most-traded currency (1.6% of global FX turnover,
about US$ 153 billion a day — Banxico's release of the BIS Triennial
Survey, April 2025; the net-net table prints 1.55%, US$ 147 billion),
up from sixteenth (1.5%, ~US$ 114 billion) in 2022, a 35% rise in
turnover while the market grew 27%; USD/MXN is one of the twenty
most-traded pairs (1.5%, ~US$ 140 billion/day). The peso is the
most-traded Latin American currency and the third among emerging
markets, after the renminbi and the rupee; 82% of its turnover takes
place outside Mexico, and local turnover is about US$ 28 billion a
day. This section is its full design: vault math, price feed, and
cost proof. All numbers are verified by `simulate.py`.

**Vault.** Mint **Mex$ 10,000 SATMXN** — about US$ 506.10 at the
December 2026 rate, the round figure. Researched rates, dated
9 December 2026 (not live quotes): BTC/USD US$ 49,342.13 (Finnhub
Binance BTC/USDT daily close — the first section priced at the day's
close rather than a round live level; BTC is up 3.88% from the
US$ 47,500 level used in §3.7–§3.13, after a US$ 46,830.64–49,499.00
day; live at writing, ~US$ 50,200), USD/MXN 19.7590, so
BTC/MXN = 49,342.13 × 19.7590 = **974,951.15**.

User locks 0.010257 BTC, HP locks 0.010257 BTC. Total 0.020514 BTC
(Mex$ 20,000).

| BTC price P1 | Move | User gets | HP gets | HP return |
|---|---|---|---|---|
| 877,456.03 | -10% | 0.011397 BTC = Mex$ 10,000 | 0.009117 BTC = Mex$ 8,000 | -20.0% |
| 1,072,446.26 | +10% | 0.009324 BTC = Mex$ 10,000 | 0.011189 BTC = Mex$ 12,000 | +20.0% |
| 487,475.57 | -50% | 0.020514 BTC = Mex$ 10,000 | 0.000000 BTC = Mex$ 0 | -100.0% |
| 1,949,902.29 | +100% | 0.005128 BTC = Mex$ 10,000 | 0.015385 BTC = Mex$ 30,000 | +200.0% |

The same vault, the same 2x HP payoff, the same range — only the
currency changed. That is the point of §3.1, now shown for a twelfth
currency. One peso-specific detail: MXN is quoted like BRL, JPY,
CAD, SEK and NOK — pesos per dollar, not dollars per peso — so the
vault rate is a multiplication, BTC/MXN = BTC/USD × USD/MXN, and
the cross EUR/MXN = EUR/USD × USD/MXN. The arithmetic is the same;
the direction is worth stating so nobody divides by habit. Also note
the rate itself: USD/MXN 19.7590 sits 17.22% above the 52-week low
of 16.85701 (3 September 2026) and 1.03% below the 52-week high of
19.9656 (7 December 2026), so the design is priced near the top of its
own year, near but not at the weakest peso print of the year
(USD/MXN up 6.4% in the month, the peso itself down 6.0%,
13.71% in six months, 9.07% over the year). The design works at any
level; the note records where the level was.

**Price feed — the Banxico FIX as the settlement fix, and the FIX is
a legal settlement rate with a two-day lag.** The peso has what no
other currency in this paper has: a central-bank rate that actually
settles obligations by law. Banco de México determines the FIX each
banking day as an average of quotes in the wholesale foreign-exchange
market for operations payable in 48 hours; it informs the FIX from
12:00 onwards (Mexico City time), publishes it in the Diario Oficial
de la Federación one banking day after determination, and the rate
settles US-dollar-denominated liabilities payable in Mexico on the
day after that publication (Circular 3/2012, Title III, Chapter V;
SIE series SF43718). The honest nuance, stated plainly as with the
Bank of England, the SNB, the RBA, the Bank of Canada, the RBNZ, the
Riksbank and Norges Bank: the FIX is a wholesale average, not a
transaction price — but unlike every other table in this paper, it is
not "indicative only": it is the rate the law names for settling
dollar debts in Mexico. The catch is the calendar. The FIX has three
dates, and they are not the same day: the FIX determined on
9 December 2026 is 19.7590 — the design rate itself, so for SATMXN
the settlement fix and the design rate are the same number — but it
is published in the Diario Oficial on 10 December and settles
obligations payable on 11 December; the FIX that settled obligations
on 9 December was 19.8195, determined on 7 December. So a vault
settling "on the FIX" settles on a price determined two days earlier.
That is the slowest fix in the paper — PTAX, WMR, the BoE, the SNB,
the RBA, the BoC, the RBNZ, the Riksbank and Norges Bank all publish
the same day they determine — and the oracle design has to pick:
accept the T−2 FIX as the settlement price (the amount owed is fixed
by law; the money still moves at the live rate, the paper's rule),
or use the close-of-day rate (tipo de cambio de cierre de jornada,
methodology changed 1 November 2021, published ~14:10) as the
same-day complement. That is a point for Phase 1, not a decision
taken here. Cross-checks on 9 December: the Finnhub OANDA close was
19.8117 (+0.27% above the FIX), the ECB reference 19.7963, and
Banxico's own closing rate 19.7740 — the FIX sits within 0.27% of
three independent prints. And USD/MXN is also one of the WMR trade
currencies, so the WMR 4pm London fix is the natural second source
for SATMXN's oracle diversity review. The ~12:00 determination and
next-day publication suit a daily roll, with the two-day lag carried
openly in the design.

**Cost proof, at the December 2026 rate.** US$ 10,000 → MXN at
USD/MXN 19.7590 (Mex$ 197,590.00 gross): the bank route pays BBVA
México's branch-counter (ventanilla) board — BBVA México, Mexico's
largest bank, posts a buy and a sell price for dollars; its board on
9 December 2026, read at 15:37, read buy 18.9100, sell 20.0600, a
5.90% spread against the FIX. The customer sells dollars, so the
bank buys at 18.9100 — 4.30% below the FIX, the widest bank margin
in this paper (RBC's 3.13% was widest), with no separate transfer
fee modelled: the board rate carries the cost, the same convention
as SEK and NOK — converting at the buy rate and netting
**Mex$ 189,100.00**; the SFD AMM route nets **Mex$ 197,491.21**;
the mint/redeem route nets **Mex$ 197,195.02**. The saving is
**+Mex$ 8,391.21**, about **US$ 424.68**. The best fintech route for
this pair (Wise, 0.68% on a November 2026 live quote — US$ 67.57 on
US$ 10,000 at the mid-market rate, Glide True Cost index,
21 November 2026 — applied at the 9 December FIX) nets about
Mex$ 196,254.88 — better than the bank by a wide margin, but still
Mex$ 1,236.32 short of the AMM (from the exact nets, not the difference of the rounded ones). Unlike NOK, the bank does not beat
Wise here: the fintech wins over the bank, and SFD beats both. For
MXN, SFD wins on price and on access at once, by the second-largest
saving in dollars in the paper, after the real — because the
ventanilla spread is wide even on the most-traded emerging-market
currency in the world. The range across banks shows the BBVA choice
is not cherry-picked: on 7 December, Banamex bought dollars at
19.22, BBVA at 18.86, Banorte at 18.65 and Banco Azteca at 18.50
(El Imparcial) — BBVA's 18.91 on 9 December sits in the same range,
and even the best buy that day, Banamex's 19.22, was 3.49% below the
FIX determined that day (19.9158).

**Volatility check — the second-widest 30-day range width in the paper.** The
30-day USD/MXN range to 9 December 2026 was 18.4197–19.8515 (daily
closes, Finnhub OANDA, 9 November–9 December 2026), i.e. −6.78% to
+0.47% around 19.7590. A month of real moves fits inside ±6.8% —
7.25% of the design rate wide, behind only the real at 7.71%, but
far inside the ±30% roll trigger. As with BRL, JPY, GBP, CHF, AUD, CAD, NZD, SEK
and NOK, the roll is driven by BTC, not by the peso. But the peso
carries its own honest note: it is falling while its central bank
cuts and the Fed hikes — Banxico cut its policy rate to 6.25% on
5 November 2026 (−25bp; next decision 17 December), while the
Federal Reserve hiked 25bp on 9 December 2026, the day of this
design — the mirror image of the krone and the krona, which fell
while their central banks hiked. And the forecasters were behind the
move: Banxico's November survey of private-sector economists put the
median end-2026 forecast at 18.93 pesos per dollar, raised from
18.39 — the actual rate is 19.76. The dollar has gained 17.2% on
the peso since its September low (16.85701 on 3 September), and the
design rate sits 1.03% below the year's high (19.9656 on
7 December). Cutting into a hiking Fed did not hold it up; the
dollar did the moving — the same story as the kiwi, the Aussie, the
loonie, the krona and the krone, only with the widest bank margin in
the paper and the second-largest saving in dollars. The EUR/MXN
cross at December 2026 rates is 21.33972, so 10,000 SATEUR → SATMXN
nets Mex$ 213,290.50 on the AMM path.

What remains for SATMXN is implementation, not design: the Phase 1
Signet prototype (§10) and its own oracle diversity review before any
launch — including the FIX's two-day lag, which the review must
settle.

## 4. The Forex DEX: two execution paths

### 4.1 Path A — Mint/redeem arbitrage (always available, no pool needed)

To swap SATX → SATY:

1. Burn `A` SATX on the rollup.
2. The vault closes at the current BTC/X TWAP; you receive `A / P_X` BTC.
3. Mint SATY with that BTC at the current BTC/Y TWAP; you receive
   `A * (P_Y / P_X)` SATY, minus fees.

The implied cross rate is `P_Y / P_X`. For EUR → USD with the
illustrative rates above: `P_USD / P_EUR = 90,000 / 83,333.33 = 1.08`.
So € 10,000 → US$ 10,800 gross.

Fees on this path: redeem 0.10% + mint 0.10% = **0.20%** total.
On € 10,000 → US$ 10,800 gross, the net is **US$ 10,778.41**.
Slower than a pool (two vault operations, one rollup round each) but
always available, even for a pair with no pool at all. It is also the
arbitrage that keeps every pool honest: if a pool quotes worse than the
mint/redeem rate by more than the fee difference, arbitrageurs mint
and redeem against it until it corrects.

### 4.2 Path B — AMM pools (instant, 0.05%)

SATX/SATY concentrated-liquidity pools, centred on the oracle cross
rate, re-centred automatically as the oracle rate moves. A swap is one
rollup transaction: instant, atomic, 0.05% fee.

Worked swaps (illustrative rates: EUR/USD 1.08, USD/BRL 5.40,
EUR/BRL 5.832):

| Swap | Gross | Fee 0.05% | Net |
|---|---|---|---|
| 10,000 SATEUR → SATUSD | US$ 10,800.00 | US$ 5.40 | **US$ 10,794.60** |
| 10,000 SATUSD → SATBRL | R$ 54,000.00 | R$ 27.00 | **R$ 53,973.00** |
| 10,000 SATEUR → SATBRL (direct) | R$ 58,320.00 | R$ 29.16 | **R$ 58,290.84** |

The direct EUR/BRL swap matters: in traditional FX, EUR/BRL is usually
routed EUR → USD → BRL, paying two spreads. Here it is one swap, one
fee. The AMM path beats the mint/redeem path by US$ 16.19 on the
€ 10,000 → dollar swap above (10,794.60 vs 10,778.41) — which is why
pools exist — but the mint/redeem path is the backstop that bounds how
far a pool can deviate.

Liquidity providers earn the 0.05% fee (80% LP share of the fee split,
DECISIONS.md §8) plus an attributed share of mint/redeem fees.
Pool ranges are narrow by design (a stablecoin pair moves slowly), so
capital efficiency is high — and the LP risk is **not** the same as
holding either token: in a one-sided exit the pool ends holding
~100% of the token being sold (§4.5 stress test), so the LP is short
the depeg/toxic-flow option and pays loss-versus-rebalancing against
a stale centre. The insurance fund covers the holder's peg, not LP
losses.

### 4.3 Atomic settlement

Both paths settle atomically on the rollup: both sides of a swap
complete in the same transaction, or neither does. There is no T+2,
no correspondent bank, no Herstatt window. Finality is rollup finality
(sub-second to seconds, depending on the rollup), anchored to Bitcoin.

### 4.4 Forwards: hedging, not just spot

Spot is US$ 3 trillion a day; forwards are another US$ 1.8 trillion,
and swaps US$ 4 trillion. A Forex market without forwards serves
tourists, not exporters. SFD forwards are DLCs with a future
settlement date:

- An exporter expecting € 100,000 in 90 days locks EUR/BRL at today's
  rate, illustratively 5.832, for settlement in 90 days: a guaranteed
  R$ 583,200.
- If spot at settlement is 6.20, the exporter receives R$ 583,200
  instead of R$ 620,000 — the cost of certainty. If spot is 5.40, it
  receives R$ 583,200 instead of R$ 540,000 — the hedge paid.
- The forward is a DLC between the hedger and an HP, with the same
  2-of-2 lock and oracle settlement, plus a premium paid to the HP for
  the 90-day commitment. No margin calls — but read the collateral
  price of that sentence: to bound the worst case inside the DLC
  range, **the hedger locks 2x the locked amount in BTC at inception
  and the HP locks 1x** (the [0.5x, 2.0x] asymmetry: the hedger is
  short the currency, so it doubling hurts twice what halving gains;
  `prototype/forwards.py`). For the € 100,000 example that is roughly
  € 200,000 of BTC locked by the exporter to hedge € 100,000 — the
  capital cost is the product's main limit, not a footnote.
- **The guaranteed rate holds only inside [0.5x, 2.0x]** of the strike
  (and of the inception BTC price for the conversion leg). Outside
  that band the payout is capped at the boundary amount: the guarantee
  breaks asymmetrically in extreme moves, delivering the boundary
  payout rather than the locked amount. Rolls at ±30% re-anchor the
  range before maturity, and a roll can require **top-ups** from
  either side when the successor's re-derived collateral exceeds that
  side's payout from the old contract (combined FX + BTC moves make
  the top-up larger than either leg alone). "No margin calls" means
  no *intraday* calls inside the band; it does not mean no further
  capital at a roll.

Forwards launch after spot is proven (see roadmap §10). They are the
feature that turns SFD from a swap venue into a treasury tool.

### 4.5 AMM design shoot-out (simulation, December 2026)

Section 4.2 proposes oracle-re-centred concentrated liquidity against
a stableswap invariant. The shoot-out below simulates both, on the
same pool, so the decision could be made on numbers instead of taste.
It is kept as the dated evidence record: the hybrid was adopted
(2026-12-07, §12 item 5) and its genesis parameters were later decided
in DECISIONS.md §§8–11 — stableswap A = 25, CL range 50 bps half-width
scaled by pair volatility, fee split 80/20/0 (LP/insurance/protocol),
genesis reserves 50% CL / 50% stableswap, swaps pausing during a
circuit breaker until a stress-tier re-centring (DECISIONS.md §10).
The shoot-out's own A = 100/1000 and ±0.1% range are simulation inputs,
not the adopted genesis terms.

Setup: SATEUR/SATUSD pool, US$ 1,000,000 TVL, balanced (US$ 500,000
each side), oracle rate 1.08 USD/EUR. Four designs: StableSwap with
A = 100 (Egorov's 2019 reference value), StableSwap with A = 1000
(3pool-style), oracle-re-centred concentrated liquidity (CL) with all
liquidity in one ±0.1% range around the oracle rate, and constant
product (Uniswap v2 style) as a baseline. Slippage is in basis points
against the oracle rate, gross of the 0.05% protocol fee, which is
identical for every design. Simulation: `simulate.py`, section "AMM
shoot-out" — every number below is computed there, none is typed in.

| Sell EUR | StableSwap A=100 | StableSwap A=1000 | CL ±0.1% | Constant product |
|---|---|---|---|---|
| € 1,000 | 0.11 bp | 0.01 bp | 0.01 bp | 21.55 bp |
| € 10,000 | 1.08 bp | 0.11 bp | 0.11 bp | 211.43 bp |
| € 100,000 | 11.25 bp | 1.13 bp | 1.08 bp | 1776.32 bp |
| € 250,000 | 37.54 bp | 3.81 bp | 2.70 bp | 3506.49 bp |
| € 500,000 | 948.01 bp | 767.43 bp | **exhausted** | 5192.31 bp |

Three readings. First, for ordinary sizes (up to € 250,000, a quarter
of the pool) all three serious designs are within a few basis points
of each other — the choice barely matters for retail flow, and the
constant-product baseline is far behind everywhere, so it is out.
Second, CL is cheapest inside its range but has a hard cap: the
±0.1% range can absorb at most **463,194 EUR** of one-sided flow —
about the full EUR side of the pool — and then it holds no USD at
all. A € 500,000 swap simply cannot complete in-range. Third,
stableswap never fails, but it degrades by draining: at € 500,000
the pool is nearly empty of USD and slippage is 7–9%.

Stress test — a € 400,000 one-sided flow, then another € 100,000:

| Design | First swap slippage | Second swap slippage | Marginal price after flow | USD left |
|---|---|---|---|---|
| StableSwap A=100 | 150.49 bp | 4138.09 bp | 0.9729 | US$ 74,501 |
| StableSwap A=1000 | 16.80 bp | 3769.97 bp | 1.0660 | US$ 68,726 |
| Constant product | 4635.19 bp | 7420.77 bp | 0.3108 | US$ 268,240 |
| CL ±0.1% | 4.31 bp | **exhausted** (only 63,194 EUR fits) | — | — |

This is the key asymmetry. A high-A stableswap keeps quoting near the
peg while it is being drained: after the € 400,000 flow, StableSwap
A=1000 still shows a marginal price of 1.0660 with only US$ 68,726
left in the pool. If the flow is a depeg run — traders exiting a
token they believe is breaking — the pool sells its good dollars at
near-peg prices until it is empty. CL does the opposite: it gives the
cheapest first execution (4.31 bp) and then hard-stops. Exhaustion is
a feature when the flow is toxic, and a failure when the flow is a
legitimate large trade that the mint/redeem backstop (§4.1) must then
absorb.

Two honest caveats. The simulation puts *all* CL liquidity in one
±0.1% position; real Uniswap v3 liquidity is fragmented across many
ranges, so real CL slippage is worse than the table — on-chain
comparisons (Spark, 2026) put Curve ahead of v3 at US$ 100,000+
(≈0.01% vs 0.03–0.05%), the reverse of our idealized CL edge. And the
shoot-out assumes the oracle rate is correct; if the oracle itself is
wrong, the CL range is centred on the wrong price and the stableswap
pool's flat curve is the safer shape.

Precedent for the re-centring idea: Curve's CryptoSwap (v2) already
concentrates liquidity around a moving price, using an internal EMA
oracle, and rebalances only when accumulated fees exceed the cost of
moving — so re-centring does not bleed LPs on every tick. SFD's
oracle-re-centred design would use the same guard, with the external
threshold oracle (two FROST group keys, §5) instead of an internal EMA.

Decision (the project lead, 7 December 2026): the hybrid is adopted — CL as
the primary execution path (cheapest for normal flow, hard stop
against toxic flow), a stableswap pool as fallback for trades larger
than the CL range, and the mint/redeem path (§4.1) as the final
backstop. Rationale, from the numbers above: no design dominates on
its own, so the hybrid takes CL's cheap in-range execution and its
hard stop against toxic flow, plus stableswap's ability to complete
large legitimate trades that would exhaust the CL range.

## 5. Oracle: one BTC feed, many FX crosses

The oracle problem grows with the currency list, so the design splits
it in two:

1. **BTC/X for liquid pairs** (USD, EUR, JPY, GBP, BRL, …): direct
   BTC/X spot from the same exchange set as SATD (Binance, Coinbase,
   Kraken, Bitstamp, plus a local exchange where the pair is liquid,
   e.g. a Brazilian exchange for BTC/BRL). Median, 1-hour TWAP,
   1% outlier rejection, threshold signing under two FROST group keys
   (normal 5-of-7, stress 6-of-7; see below).
2. **BTC/X for thin pairs, via cross:** `BTC/X = BTC/USD × USD/X`,
   where USD/X comes from the central-bank reference rate (ECB euro
   reference, Fed H.10, Banco Central do Brasil PTAX, and equivalents)
   plus the median of two commercial FX data feeds. The cross is
   computed independently by each oracle; a source more than 0.5% from
   the median is discarded for that round. The BRL fixing design —
   PTAX as the settlement fix, live spot between fixings — is worked
   out in full in §3.5.

Settlement and roll prices use the 1-hour TWAP — shortened to the
last 15 minutes of the hour when the 1-hour move exceeds 20%
(strictly greater; DECISIONS.md §3, Phase 2) — and the AMM
re-centring uses a 5-minute TWAP, so a pool cannot be dragged by a
single print. Circuit breaker: a >20% BTC move in 1 hour
(hour-over-hour TWAP against the previous hour's TWAP) pauses minting
for 1 hour and requires the stress tier for settlement.

**Two group keys, not one (correction).** "5-of-7, 6-of-7 in stress"
cannot be one FROST key: an aggregate under a single group key proves
nothing about how many operators signed, and a FROST aggregate cannot
complete a pre-signed CET, because its binding factors make the
aggregate nonce depend on the message and signer subset. Each tier
therefore has its **own FROST group key** (normal 5-of-7, stress
6-of-7, pinned in the vault terms), its own disjoint 301-point CET
grid, and a **fresh per-vault-event nonce DKG per tier** — both the
tier key and the event nonce are threshold-shared, so nobody holds
either (PHASE1_PLAN.md WP7). The tier is proven by which pinned key
verifies. Asymmetric locktimes (2026-12-17 audit): stress CETs are
final at maturity, normal CETs only at maturity+3,600 s (maturity+1 h,
sighash-committed), so the 6-of-7 tier has a one-hour priority window
on L1 and neither tier settles before maturity. Relative CSV was
rejected with proof (it delays nothing on a ~1,008-block vault).
Honest limit: a priority window, not absolute 6-of-7 enforcement —
script cannot see breaker state, so after the window a 5-of-7 CET is
valid again if no stress CET confirmed; absolute enforcement is
post-v1.0 work. Floor CET: when the HP share cannot cover the agreed
fee plus 330-sat dust, the HP output is omitted and the user receives
2C minus the fee shortfall (at step 0, 2C minus at most the whole
agreed fee), so the -50% CET is relayable; regtest-confirmed. A
TRUC/Pay-to-Anchor keeper-paid variant was measured and is an option,
not the default.

**Daily fixings vs the 5-minute TWAP (limit, stated plainly).** For
pairs whose FX leg is a daily central-bank fixing (GBP, CHF, AUD,
CAD, NZD, SEK, NOK, MXN among the designed sections — one fixing per
business day, and in the Mexican case a legally binding fix determined
two banking days before it settles obligations), a 5-minute TWAP of
that leg is constant for ~24 hours, and for 48–60 hours over a
weekend. The BTC leg still moves, so the cross moves — but the FX leg
does not, and the AMM centre can be stale against the true FX rate
exactly when markets reopen or news breaks on a weekend. "24/7" in
§6 therefore means the venue never closes, **not** that every pair
quotes a fresh FX rate at 3 a.m. on a Sunday. Mitigation exists only as an opt-in weekend surcharge in emulation
(25-50 bp, Friday 21:30 to Sunday 22:30 UTC, off by default; no CL
widening built). Until adopted live and measured,
weekend flow on those pairs is adversely selected against LPs by
construction.

Residual risk, stated plainly: the oracle set is the trust point for
every currency at once. A 5-of-7 collusion on BTC/USD (the normal
tier) corrupts every
SATX vault; a collusion on one FX cross corrupts only that currency's
vaults. Diversifying oracle operators, jurisdictions, and data sources
per currency is therefore not polish — it is the security model.

## 6. Advantages — investigated, with numbers

1. **24/7/365 venue, with a fixing caveat.** The market never closes:
   a holder can exit or hedge at 3 a.m. on a Sunday at the same
   protocol fee as on a Tuesday. What does not disappear is the FX
   fixing calendar: for daily-fixing pairs the FX leg is the last
   business day's fix all weekend (§5), so the Sunday price can be
   stale in the FX leg even though the BTC leg is live.
2. **Atomic settlement, no Herstatt risk.** T+2 and correspondent
   banking become one transaction. Counterparty failure during the
   settlement window is impossible by construction.
3. **No bank spread.** Protocol swap fee 0.05% (AMM) or 0.20%
   (mint/redeem). Retail bank spreads of 1–3% are not competed with —
   they are removed.
4. **No IOF levied on the on-chain swap.** The protocol charges no
   IOF, because no bank FX operation takes place in the swap. (This is
   a statement about what the protocol collects, not tax advice: when
   you convert SATX to fiat in a bank account, your jurisdiction's
   taxes — including IOF on the bank leg, where applicable — may apply.
   See §9 and RISKS.md.)
5. **Direct crosses, no dollar detour.** EUR/BRL, JPY/BRL, EUR/JPY
   trade directly at the cross rate, paying one fee instead of two
   spreads. In traditional FX, most exotic crosses are priced through
   USD precisely because direct liquidity is thin.
6. **Any fiat, same rules.** Emerging-market currencies are 29% of
   global turnover and the worst served by banks. SATBRL, SATMXN,
   SATZAR, SATINR get the same vault as SATUSD. The long tail is not
   an afterthought; it is where the advantage is largest.
7. **Self-custody and no de-banking.** SATX lives in your wallet.
   No account to freeze, no broker to halt trading, no state to
   de-bank you at the protocol level. Redemption is in BTC, not in a
   bank promise.
8. **Micro-FX protocol fee is tiny; all-in cost decides.** A US$ 50
   remittance pays 0.05% protocol fee (US$ 0.03, rounded) on the AMM
   path, not a US$ 25–50 wire fee — **if** both sides already hold
   rollup balances. Opening/rolling a vault on L1 (~370 vB, about
   7,400 sats at 20 sats/vB ≈ US$ 3.52 at BTC US$ 47,500) or paying
   fiat on/off-ramp spreads per remittance would dominate a US$ 50
   ticket; see the two-column cost table below.
9. **Programmable money.** Payroll in the worker's currency, automatic
   DCA between currencies, treasury rules in code ("if EUR/BRL crosses
   6.00, hedge 50%"), forwards that settle themselves. FX becomes a
   function call, not a phone call to a dealing desk.
10. **Transparent backing, in real time.** Every vault's BTC is on
    Bitcoin L1, verifiable by anyone, at any time. Compare a bank's
    quarterly FX reserve disclosure. Proof of backing is a query, not
    a report.
11. **Hedging for the people who need it.** An exporter, an importer,
    a student abroad, a family split across two countries — all of them
    face FX risk today and almost none of them can buy a forward from a
    bank. SFD forwards ( §4.4) are the same contract, without a
    minimum ticket or a relationship manager.
12. **Composability.** SATX is a token: it can be lent, used as
    collateral, streamed, or split, on the same rollup, without leaving
    the system. A dollar, a euro, and a real become Lego pieces in the
    same wallet.
13. **No dealer weekend spread — but see the fixing caveat.** The
   protocol fee does not widen on Friday evening; it is a parameter,
   not a function of a dealer's fear. The centre price on
   daily-fixing pairs can still be stale over the weekend (§5), which
   is a price-accuracy limit, not a fee — and a weekend surcharge for
   those pairs is a proposal under evaluation (§9), not adopted.
14. **One audit, every currency.** The vault math is currency-agnostic
    (§3.1). Auditing the vault once audits the mechanism for all
    SATX. New currencies are a price feed and a parameter set, not a
    new trusted system.

### Cost comparison — US$ 10,000, USD → BRL (illustrative, two columns)

Protocol cost is what SFD charges. All-in fiat-to-fiat cost is what a
person starting and ending in bank money actually pays; the two must
never be quoted as one number.

| Route | Protocol cost | All-in fiat-to-fiat cost (absolute) | Net received |
|---|---|---|---|
| Bank: 2% spread + 3.5% IOF (Brazil, card/cash FX) | — | US$ 550.00 (5.50%), gross of any wire fee | R$ 51,030.00 at 5.40* |
| SFD AMM, both sides already on the rollup | US$ 5.00 (0.05%) | US$ 5.00 + rollup gas (variable, not yet measurable) + any on/off-ramp spread actually paid | R$ 53,973.00 before gas/ramps |
| SFD mint/redeem (vault path) | US$ 20.00 (0.20%) | US$ 20.00 + L1 opening/roll miner fees (~370 vB per roll; 7,400 sats at 20 sats/vB ≈ US$ 3.52 at BTC US$ 47,500, ≈ US$ 6.66 at US$ 90,000) + rollup gas + ramps | R$ 53,892.00 before L1/gas/ramps |
| Either SFD route, if the fiat exit is taxed as bank FX | as above | add the applicable tax on the bank leg — e.g. 3.5% IOF on US$ 10,000 would be US$ 350.00, erasing most of the saving | depends on jurisdiction/channel |

\* Rates illustrative (USD/BRL 5.40); bank spreads vary by bank,
amount, and channel. Read in absolute money: the protocol saving
against the bank route is US$ 545.00 on US$ 10,000 before gas, L1
fees, ramp spreads and any bank-leg tax; each of those is a real,
variable deduction, and at small tickets the fixed L1 cost dominates
(US$ 50 ticket: US$ 0.03 protocol fee vs ≈US$ 3.52 for one L1 roll at
the stated assumptions). This paper does not claim an all-in saving
until gas, ramp and tax are measured for a concrete route.

## 7. Fees and insurance, per currency

Fees are identical for every SATX (same as SATD):

| Fee | Rate |
|---|---|
| Mint | 0.10% |
| Redeem | 0.10% |
| AMM swap | 0.05% |
| Stability fee to HP | 1–8% APY, default 3%, algorithmic by HP liquidity |
| Protocol roll fee | 0.01% (1 bp) of successor collateral per roll, paid by the user side, at most once per 7 days per vault lineage; floor-50% to that currency's insurance fund, remainder to the executing keeper (DECISIONS.md §5) |
| L1 miner fees (not protocol revenue) | Funding, settlement and every weekly roll are Bitcoin L1 transactions (~370 vB for a roll; 7,400 sats at 20 sats/vB). Paid to miners, variable with the fee market, and larger than the 1 bp protocol roll fee at high fee rates |
| Forward premium | Set by HP competition per maturity (forwards launch in Phase 4) |

For € 10,000 SATEUR over 30 days: mint € 10.00 + stability
€ 24.66 + redeem € 10.00 = **€ 44.66** — the same arithmetic as
SATD, in euros. Holding through rolls adds the protocol roll
fee: 1 bp per roll, at most once per 7 days, i.e. at most
€ 1.00 per week on € 10,000 (0.52%/yr ceiling) — not the
0.10% mint/redeem legs, which a roll does not re-charge.

**Weekly rolls need the user (or a delegate) online.** A roll closes
and reopens a 2-of-2 DLC on L1, so it needs the user side's
co-signature every 7 days (or at the ±30% trigger). Passive cold
storage cannot roll by itself: a user offline past maturity falls
back to the timelocked refund path, not to a rolled vault. Delegated/
batched rolling is a design proposal under evaluation (§9), not a
property of the current design; thousands of vaults also mean
thousands of weekly L1 transactions competing for block space.

Insurance is **per currency**, not pooled across currencies: each SATX
has its own fund targeting 5% of that currency's supply, held in BTC
in a separate DLC vault with the same oracle set, funded by 50% of
that currency's mint/redeem fees + 20% of its stability fee. Per-currency
funds isolate an FX-leg failure of one currency; they do **not**
isolate the dominant shared risk — every currency shares BTC
collateral and the BTC/USD oracle leg, so a BTC gap crash hits all
funds at once, and a −60% gap creates a shortfall several times the
5% target. If a currency's fund is exhausted, the shortfall is shared
pro-rata by holders of that currency only, at redemption —
transparent, stated in advance, never socialized across currencies.

## 8. Parameters (v0.3.0 — same for every SATX)

| Parameter | Value |
|---|---|
| Collateral per side | 100% of minted value (200% total locked) |
| DLC range | [0.5x, 2.0x] P0 |
| Roll cycle | 7 days |
| Early-roll trigger | ±30% from P0 |
| Oracle threshold | Two FROST group keys: normal 5-of-7, stress 6-of-7, each with its own CET grid + per-event nonce DKG (§5) |
| Oracle TWAP | 1 hour (settlement/roll), 15 minutes in a stress hour (DECISIONS.md §3); 5 minutes (AMM re-centring) |
| Circuit breaker | >20% in 1 hour: minting pauses 1 hour, settlement at stress tier, AMM swaps/deposits pause until a stress-tier re-centring (DECISIONS.md §10) |
| AMM genesis (major pair) | Hybrid CL + stableswap; A = 25, CL range 50 bps half-width vol-scaled, reserves 50/50, fee split 80/20/0 LP/insurance/protocol (DECISIONS.md §§8–9) |
| Mint / redeem fee | 0.10% each |
| AMM swap fee | 0.05% |
| Stability fee | 1–8% APY, default 3% |
| Protocol roll fee | 1 bp of successor collateral, user side pays, ≤1 charge / 7 days / lineage, 50% insurance fund / 50% executing keeper |
| Insurance target | 5% of that currency's supply |
| Forced-exit window | 7 days |
| Supply caps (phased, per currency) | US$ 100k equiv. → US$ 1M → US$ 10M (see §10) |

## 9. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| 5-of-7 oracle collusion (BTC/USD) | Low, core residual risk | Independent oracles, public keys/feeds, 6-of-7 in stress, dispute pause; corrupts all currencies at once, so this set gets the strongest diversity requirement |
| Oracle collusion/error on one FX cross | Low–medium | Cross computed from central-bank reference + 2 commercial feeds, 0.5% outlier rejection; corrupts only that currency |
| Flash crash >50% in <1h, before roll | Low | ±30% early roll, 1h TWAP, 5% per-currency insurance fund, pro-rata haircut as last resort |
| HP liquidity dries up for one currency (no one wants 2x long in a bear market, or in a thin currency) | Medium | Stability fee rises to 8% APY automatically; mint pauses for that currency, redeem stays open; other currencies unaffected |
| Thin AMM pool for an exotic pair | Medium at launch | Mint/redeem path always available as backstop; pools launch in liquidity order (§10), not all at once |
| DLC / Taproot implementation bug | Medium | Rust DLC library, 2 independent audits, formal verification of payout math, bug bounty, phased caps |
| ZK rollup / BitVM2 bug or sequencer censorship | Medium | Forced exit to L1 in 7 days; rollup holds no BTC; DLC still needs oracle signature |
| SATX depegs on secondary markets if redeem is slow | Low | Redeem is on-chain and permissionless; arbitrage in §4.1; redeem fee only 0.10% |
| Regulatory / tax | Uncertain, varies by jurisdiction | No fiat, no bank, no issuer holding user funds; mint/redeem/swap is a smart-contract interaction. **Holding or swapping SATX does not remove tax or reporting duties where you live.** Legal and tax review needed per jurisdiction before any public launch. This paper is not legal or tax advice. |
| A currency's government restricts its FX market | Medium for some currencies | Protocol cannot be switched off per currency by a government, but local off-ramps can be. Users in that jurisdiction face local law; the protocol does not promise access to fiat in that jurisdiction. |

Full risk register: [RISKS.md](RISKS.md).

**Council outcome (2026-12-17, DECISIONS.md sections 21-22).** The
proposals formerly listed here were judged on agent-based and
exact-rational evidence: capped kinked HP funding (3% to a 12% hard
cap, mint pauses beyond it), a 1.5x vault class, an anti-TWAP
divergence fee, and BULL2 tradability gated on the omnibus HP pool
were adopted as Phase 2 parameters with candidate code disabled by
default; a BTC-denominated subordinated tranche, uncapped 30-50%
funding, a volatility fee term and worst-of-spot-and-TWAP pricing were
rejected with numbers; batched/delegated rolls and fungible Tier-2
SATX remain unbuilt by decision (DECISIONS.md section 23: Tier 1
bilateral, non-fungible for now), and the weekend
surcharge exists only opt-in in emulation. Nothing here is live,
proves solvency, or authorises mainnet; the honest limits in
sections 4.4, 5, 6 and 7 stand until the builds exist and are
measured.

## 10. Roadmap (proposed)

- **Phase 0 — Spec + simulation (now):** this whitepaper, the manifesto,
  `simulate.py` (multi-currency vault + cross swaps + cost comparison).
  No funds, no testnet.
- **Phase 1 — DLC prototype on Signet:** SATUSD + SATEUR vaults,
  single-oracle DLC, manual roll, 1 vault per currency, no real value.
  Prove the payout math and the cross-rate arithmetic on Bitcoin testnet.
- **Phase 2 — Threshold oracle + rollup testnet:** two-tier FROST
  oracle (normal 5-of-7 / stress 6-of-7 group keys, §5) with BTC/USD
  and EUR/USD crosses, auto-roll, mint/redeem on the decided rollup
  target's testnet (Citrea, DECISIONS.md §1), first AMM pool
  (SATEUR/SATUSD). Public testnet, bug bounty. Add SATBRL next — the currency where the bank cost is
  highest and the advantage is easiest to measure.
- **Phase 3 — Audit + guarded mainnet:** 2 independent audits + formal
  verification of the payout and cross-rate formulas. Supply cap
  US$ 100,000 equivalent per currency in immutable code. Real BTC,
  real users, limited. SATUSD and SATEUR first.
- **Phase 4 — Scale only on evidence:** 6 months with no insurance-fund
  draw and no depeg >1% for >1 hour, per currency → cap US$ 1,000,000
  for that currency. Another 6 months clean → cap US$ 10,000,000.
  Any insurance draw pauses scaling for that currency until a public
  post-mortem. Forwards ( §4.4) launch in this phase, after spot is
  proven.
- **Phase 5 — Long tail:** SATJPY, SATGBP, SATCHF, SATCAD, SATAUD,
  SATNZD, SATSEK, SATNOK, SATMXN, then SATZAR, SATKRW, SATINR, in
  liquidity order, each with
  its own cap ladder and its own oracle diversity review. SATJPY
  design complete December 2026 (§3.6, verified in `simulate.py`):
  WMR 4pm London fix settlement, vault math, cost proof at USD/JPY
  160.65. SATGBP design complete December 2026 (§3.7, verified in
  `simulate.py`): Bank of England daily spot rate settlement, vault
  math at BTC/GBP 36,538.46 on the live BTC level (US$ 47,500),
  cost proof at GBP/USD 1.30 (bank £ 7,453.26 vs AMM £ 7,688.46).
  SATCHF design complete December 2026 (§3.8, verified in
  `simulate.py`): SNB 11am rates settlement (computed from Bloomberg
  BFIX), vault math at BTC/CHF 40,660 on the live BTC level
  (US$ 47,500), cost proof at USD/CHF 0.856 (bank CHF 8,409.48 vs
  AMM CHF 8,555.72) — the franc is the currency that once moved
  ~30% in a day (15 January 2015 floor removal), the honest stress
  test of the ±30% roll band. SATAUD design complete December 2026
  (§3.9, verified in `simulate.py`): RBA daily exchange rates
  settlement (4pm Sydney, table F11.1), vault math at BTC/AUD
  72,232.36 on the live BTC level (US$ 47,500), cost proof at
  AUD/USD 0.6576 (bank AUD 14,826.64 vs AMM AUD 15,199.21 — saving
  +AUD 372.57, about US$ 245.00, the fifth-largest in the paper).
  The Aussie is the first section priced at the bottom of its own
  30-day range, falling 5% in a month while the RBA held its cash
  rate at an 18-year high of 4.85%. SATCAD design complete December
  2026 (§3.10, verified in `simulate.py`): Bank of Canada daily
  exchange rate settlement (daily average, truncated mean of LSEG
  quotes 8:00–16:00 ET, published by 16:30 ET), vault math at
  BTC/CAD 67,716.00 on the live BTC level (US$ 47,500), cost proof
  at USD/CAD 1.4256 (bank C$ 13,771.00 vs AMM C$ 14,248.87 —
  saving +C$ 477.87, about US$ 335.21, the third-largest in the
  paper). The loonie is the first section settled on a daily average
  rather than a point-in-time fix, and near the calmest month in
  the paper (second-tightest range width, behind the yen): a
  30-day range of −1.06% to +0.90%. SATNZD design complete
  December 2026 (§3.11, verified in `simulate.py`): Reserve Bank of
  New Zealand B1 table settlement (WM/LSEG 2pm fix, published ~3pm
  NZ time), vault math at BTC/NZD 87,946.68 on the live BTC level
  (US$ 47,500), cost proof at NZD/USD 0.5401 (bank NZ$ 18,200.33 vs
  AMM NZ$ 18,505.83 — saving +NZ$ 305.50, about US$ 165.00, the
  seventh-largest in the paper). The kiwi is the first section priced
  at its own 52-week low, 0.74% above the year's low. SATSEK design
  complete December 2026 (§3.12, verified in `simulate.py`):
  Riksbank/ECB rate settlement (ECB daily concertation ~14:10 CET,
  published by the Riksbank at 16:15), vault math at BTC/SEK
  491,881.50 on the live BTC level (US$ 47,500), cost proof at
  USD/SEK 10.3554 (bank kr 102,664.00 vs AMM kr 103,502.22 — saving
  +kr 838.22, about US$ 80.95, the eighth-largest in the paper).
  The krona is the first section settled on a rate its own central
  bank does not produce, and, at the time, the second-widest
  30-day range width in the paper (behind the real):
  −5.73% to +0.80%. SATNOK design complete December 2026 (§3.13,
  verified in `simulate.py`): Norges Bank rate settlement (daily
  middle rates based on market rates around 14:15 CET, published
  ~16:00 CET — the USD figure itself derived from the ECB
  concertation, EUR/NOK / EUR/USD, the same derivation as SEK),
  vault math at BTC/NOK 468,407.00 on the live BTC level
  (US$ 47,500), cost proof at USD/NOK 9.8612 (bank kr 98,340.00 vs
  AMM kr 98,562.69 — saving +kr 222.69, about US$ 22.58, the
  smallest in the paper). The krone is the first section where the
  bank beats the best fintech route (DNB's 0.28% margin is thinner
  than Wise's 0.39% fee), and the last of the G10 set: all ten G10
  currencies are now designed. SATMXN design complete December 2026
  (§3.14, verified in `simulate.py`): Banxico FIX settlement (average
  of wholesale quotes for settlement in 48 hours, announced from
  12:00 Mexico City time — the FIX determined on 9 December is
  19.7590, but it settles obligations on 11 December, the slowest fix
  in the paper), vault math at BTC/MXN 974,951.15 on the 9 December
  BTC close (US$ 49,342.13), cost proof at USD/MXN 19.7590 (bank
  Mex$ 189,100.00 vs AMM Mex$ 197,491.21 — saving +Mex$ 8,391.21,
  about US$ 424.68, the second-largest in the paper). The peso is the
  first section priced at the day's close rather than a round live
  level, the first whose fix is a legally binding settlement rate
  with a two-day lag, and the second-widest 30-day range width
  in the paper (behind the real):
  −6.78% to +0.47%. Prototype and oracle diversity review
  still pending.
  No further scaling without a second audit after any material
  change to the oracle set, rollup, or DLC library.

## 11. Comparison

| | SFD (this design) | Circle StableFX | Synthetix synths | Curve / Stabull |
|---|---|---|---|---|
| Backing | BTC in DLC on L1 | Fiat reserves at issuer | SNX debt pool | Fiat-reserve stablecoins |
| BTC leaves L1? | No | n/a (no BTC) | No (different collateral) | n/a |
| Custodian / issuer can freeze? | No | Yes, issuer | No, but debt-pool risk | Yes, at token issuer |
| Permissionless? | Yes | No — approved institutions | Yes | Yes (for swapping) |
| Any fiat? | Yes, same vault per currency | Partner tokens only | Listed synths only | Listed stablecoins only |
| 24/7 atomic settlement | Yes | Yes | Yes | Yes |
| Direct crosses without USD leg | Yes | Via RFQ | Yes | Via pools |
| Forwards | Planned (§4.4) | No (spot settlement) | No | No |
| Governance / admin | None, immutable | Company | DAO token | DAO / company |
| Live in production? | No — design only | Yes — Arc mainnet 22 Sep 2026, approved institutions only | Yes | Yes |

## 12. Decisions — decided and still open

1. **Name / tickers:** confirmed by the project lead 2026-12-07 — Satoshi Forex DEX (SFD); tokens SATX. SATUSD replaces SATD.
2. **Rollup choice: decided — Citrea** (DECISIONS.md §1, 2026-12-15),
   over the fallback candidate and over a custom BitVM2 rollup. The
   rollup-agnostic interface is kept; re-evaluation gates (bridge
   incident, forced exit not demonstrable on testnet, and others) are
   recorded in DECISIONS.md §1. This decides the bridge proof and
   deployment target, not the DLC or cross math.
3. **BULL2: decided — tradable, one token per currency**
   (DECISIONS.md §2, 2026-12-15), issued 1:1 against funded vaults
   only, from Phase 2. Transferring the token does not transfer the
   DLC counterparty keys — the HP of record keeps the top-up and roll
   obligations. That decoupling is a recorded moral-hazard limit; any
   redesign (dynamic funding, omnibus pool, tranches) is a council
   decision with simulation evidence, not adopted here (see the
   proposal note in §9).
4. **Launch order of currencies:** SATUSD + SATEUR first is proposed,
   SATBRL second for the cost-advantage proof. SATBRL design is
   complete (December 2026, §3.5); its Signet prototype and oracle
   diversity review are still pending. If contributors from another
   currency community arrive first, order can change — the vault does
   not care. SATJPY design is also complete (December 2026, §3.6) as
   the first Phase 5 currency — the honest stress test, since the bank
   is cheapest there. SATGBP design is also complete (December 2026,
   §3.7) as the second Phase 5 currency — the first settled on a
   central-bank daily spot rate, and the first section priced at the
   live BTC level (US$ 47,500) rather than the US$ 90,000 design base
   used in §3.3–§3.6. SATCHF design is also complete (December 2026,
   §3.8) as the third Phase 5 currency — the first settled on a
   central-bank 11am rate (SNB, from Bloomberg BFIX), and the
   currency that once moved ~30% in a day (15 January 2015 floor
   removal), the honest stress test of the ±30% roll band. SATAUD
   design is also complete (December 2026, §3.9) as the fourth
   Phase 5 currency — the first settled on a central-bank 4pm rate
   (RBA daily exchange rates, table F11.1), the seventh most-traded
   currency after its demotion from sixth, and the first section
   priced at the bottom of its own 30-day range. SATCAD design is
   also complete (December 2026, §3.10) as the fifth Phase 5
   currency — the first settled on a daily average (Bank of Canada
   daily exchange rate, truncated mean of LSEG quotes 8:00–16:00
   ET, published by 16:30 ET), the eighth most-traded currency
   after its demotion from seventh, and near the calmest month in
   the paper (second-tightest range width, behind the yen), a
   30-day range of −1.06% to +0.90%. SATNZD design is also
   complete (December 2026, §3.11) as the sixth Phase 5 currency —
   the first settled on the Reserve Bank of New Zealand B1 table
   (WM/LSEG 2pm fix), the fifteenth most-traded currency, and the
   first section priced at its own 52-week low. SATSEK design is
   also complete (December 2026, §3.12) as the seventh Phase 5
   currency — the first settled on a rate its central bank
   republishes rather than produces (ECB daily concertation ~14:10
   CET, published by the Riksbank at 16:15), the thirteenth
   most-traded currency and the only top-20 currency whose turnover
   fell in the BIS survey, and the second-widest 30-day range
   width in the paper at the time, behind the real. SATNOK design is also complete
   (December 2026, §3.13) as the eighth Phase 5 currency — the first
   settled on a daily middle rate (Norges Bank, market rates around
   14:15 CET, published ~16:00 CET, the USD figure derived from the
   ECB concertation EUR/NOK / EUR/USD), the sixteenth most-traded
   currency, the smallest saving in the paper (about US$ 22.58), and
   the last of the G10 set designed. SATMXN design is also complete
   (December 2026,
   §3.14) as the ninth Phase 5 currency — the first settled on the
   Banxico FIX (average of wholesale quotes for settlement in 48
   hours; the FIX determined 9 December 2026 is 19.7590 but settles
   obligations on 11 December, the slowest fix in the paper), the
   fourteenth most-traded currency and the most-traded Latin American
   currency, and the first section priced at the day's close rather
   than a round live level, with the second-widest 30-day range
   width in the paper, behind the real, −6.78% to +0.47%.
5. **AMM design: decided — hybrid adopted** by the project lead
   2026-12-07 on the §4.5 shoot-out evidence (CL primary + stableswap
   fallback + mint/redeem backstop; no design dominated — CL cheapest
   in range but hard-capping at ~€ 463,000 of one-sided flow on a
   US$ 1M pool, high-A stableswap quoting near the peg while drained).
   Genesis parameters decided later in DECISIONS.md §§8–11: A = 25,
   CL range 50 bps vol-scaled, fee split 80/20/0, reserves 50/50,
   breaker swap pause until a stress-tier re-centring, re-centring
   cadence 25 bp trigger / 24 h maximum centre age. Oracle lag
   (15-minute stress TWAP), the 1 bp protocol roll fee, insurance
   claim/draw rules and the PTAX midpoint are likewise decided in
   DECISIONS.md §§3, 5, 12–20; `spec/params.json` is the parameter
   index.
6. **Build or publish as a proposal first?** The SATD / BTCDOWN pattern
   was: whitepaper + simulation in public, invite contributors. The
   same pattern fits here, with phased caps and audits before any real
   BTC. Still open in the sense that no deployment, audit, or launch
   decision has been taken; nothing in this paper authorizes mainnet
   or real funds.

---

## Appendix A — formulas

```
C  = M / P0                user lock and HP lock (BTC), per currency X
T  = 2C                    total locked (BTC)
User(P1) = M / P1          BTC to user at settlement
HP(P1)   = T - M / P1      BTC to HP at settlement
HP return = 2 * (P1 / P0 - 1)
Roll trigger: |P / P0 - 1| >= 0.30
Range: 0.5 * P0 <= P1 <= 2.0 * P0
Cross rate SATX -> SATY: P_Y / P_X     (BTC/Y divided by BTC/X)
  e.g. EUR -> USD: 90,000 / 83,333.33 = 1.08
  e.g. EUR -> BRL: BTC/BRL / BTC/EUR = 486,000 / 83,333.33 = 5.832
AMM swap net: gross * (1 - 0.0005)
Mint/redeem swap net: gross * (1 - 0.001) * (1 - 0.001)
Stability fee (30d): M * 0.03 * 30 / 365
StableSwap invariant (n=2, price-scaled balances):
  A*4*(x+y) + D = 4*A*D + D^3/(4*x*y)
Concentrated liquidity in range [pa, pb], price p:
  x = L*(1/sqrt(p) - 1/sqrt(pb)), y = L*(sqrt(p) - sqrt(pa))
  max one-sided flow before exhaustion: L*(1/sqrt(pa) - 1/sqrt(pb)) - x
Slippage (bp) = (oracle_rate - execution_price) / oracle_rate * 10,000
```

**Verification — independent cross-check (December 2026).**
`simulate.py` asserts every derived number in §§3.5–3.14. A second,
independent check, `scripts/audit_currency_math.py`, recomputes the
same numbers from the researched input rates with Decimal arithmetic
and no shared code with `simulate.py`: 167 checks across the ten
designed sections (§§3.5–3.14; run 2026-12-17, exit 0) (vault rates, lock amounts, settlement tables, cost
proofs, savings in local currency and in dollars, EUR crosses, EUR →
X AMM nets, 30-day ranges, 52-week positions), 0 failures. The audit
exists because the SATSEK vault rate shipped wrong — BTC/SEK 4,586.98,
dividing by USD/SEK instead of multiplying — and was corrected to
491,881.50 after upload; the audit checks the divide/multiply
direction, and every other derived figure, for all ten sections.

## Appendix B — references

- Bank for International Settlements (2025), *Triennial Central Bank
  Survey of Foreign Exchange and Over-the-counter (OTC) Derivatives
  Markets in 2025*, September 2025 — FX turnover US$ 9.6 trillion/day,
  April 2025. https://www.bis.org/statistics/rpfx25.htm
- BIS Quarterly Review, December 2025, "Global FX markets when hedging
  takes centre stage" — final turnover US$ 9.5 trillion/day, currency
  shares, instrument split.
- Satoshi Dollar whitepaper v0.1 (ScorpionCodeBr/satoshi-dollar),
  WHITEPAPER.md §4–§6 — DLC vault, oracle, rollover, fees. Incorporated
  by reference for the SATX vault.
- Circle, StableFX on Arc (2026) — institutional on-chain FX, RFQ +
  atomic settlement, permissioned. Live on Arc mainnet 22 September
  2026 (Arc mainnet 16 September 2026). Used in §2.5 / §11 as the
  permissioned counterpoint.
- Banco Central do Brasil, Resolution BCB 45/2020 — PTAX construction:
  four daily dealer polls, two highest/lowest quotes dropped, day's
  PTAX as the average of the four polls, published about 13:05
  Brasília time. Used in §3.5 as the SATBRL settlement fix.
- FTSE Russell, *WMR FX Benchmarks methodology* (v30, January 2026) —
  4pm London closing spot rates: five-minute window 15:57:30–16:02:30,
  one-second sampling of executed trades for the 21 trade currencies,
  median bid and offer; FCA-regulated, critical benchmark since 2024.
  Used in §3.6 as the SATJPY settlement fix.
- Bank of England, *Statistical Interactive Database — daily spot
  exchange rates* — published each London working day around 16:00
  London time, 23 currencies against sterling, quoted as foreign
  currency per £ 1 (USD series XUDLUSS); fixed once published, never
  revised. The Bank states these are spot rates, not official rates.
  Used in §3.7 as the SATGBP settlement fix.
- Swiss National Bank, *Current interest rates and exchange rates* —
  11am franc exchange rates published every business day for EUR,
  USD, GBP and JPY; SNB computed rates based on Bloomberg BFIX
  rates, published to four decimal places, "for information purposes
  only"; SNB policy rate 0.00% since 20 June 2025. Table 8 December
  2026: 1 USD = 0.8555 CHF, 1 EUR = 0.9281 CHF. Used in §3.8 as the
  SATCHF settlement fix.
- Reserve Bank of Australia, *Exchange rates — statistical table
  F11.1* — daily exchange rates published each business day
  (excluding New South Wales public and bank holidays), based on
  market rates around 4:00 pm Sydney time, for the US dollar and
  around 18 other currencies plus the trade-weighted index; the RBA
  describes them as "indications of market value" and states they
  "should not be relied upon for any regulatory or commercial
  purposes". The Australian Taxation Office has used RBA rates since
  1 January 2020. Table 8 December 2026: 1 AUD = 0.6561 USD,
  1 AUD = 0.6040 EUR, TWI 61.3. RBA cash rate 4.85%, held
  8 December 2026 after five hikes in 2026 (3.60% to 4.85%), an
  18-year high. Used in §3.9 as the SATAUD settlement fix.
- Bank of Canada, *Daily exchange rates* — a single indicative
  daily exchange rate per currency, published each business day by
  16:30 Eastern time, a daily average: the truncated mean of LSEG
  indicative quotes collected every minute from 8:00 to 16:00 ET,
  for 26 currencies (noon and closing rates discontinued
  1 May 2017); the Bank states the rates are "indicative only and
  are not meant as a benchmark for executing FX trades". Daily
  history from 3 January 2017 (Valet API). Table 8 December 2026:
  1 USD = 1.4256 CAD. Overnight rate 2.50% since the 25bp hike of
  28 October 2026 (first hike since July 2023; prime 4.70%); next
  decision 9 December 2026, a second hike to 2.75% widely expected
  (Reuters poll, 24 of 30 economists). Used in §3.10 as the SATCAD
  settlement fix.
- Reserve Bank of New Zealand, *Exchange rates — statistical table
  B1* — daily exchange rates for the New Zealand dollar against 17
  currencies plus the trade-weighted index, published each business
  day around 3pm New Zealand time; since 1 May 2015 the rates are
  the WM/LSEG 2:00pm fixes from the New Zealand Financial Markets
  Association. Table 8 December 2026: 1 NZD = 0.5401 USD. Official
  Cash Rate 2.75% on 8 December 2026, hiked 25bp to 3.00% on
  9 December 2026. Used in §3.11 as the SATNZD settlement fix.
- Sveriges Riksbank, *Search interest rates and exchange rates* —
  since 27 November 2023 the exchange rates published by the
  Riksbank are set by the ECB (daily concertation procedure,
  normally around 14:10 CET) and converted by the Riksbank to rates
  against Swedish kronor; published every Swedish business day at
  16:15; mid-market rates, indicative only, "should not be used for
  transactional purposes". Table 8 December 2026: 1 USD = 10.3554
  SEK, 1 EUR = 11.2315 SEK. Riksbank policy rate 2.00% since the
  25bp hike of 4 November 2026 (first hike in three years); next
  decision 16 December 2026. Used in §3.12 as the SATSEK settlement
  fix.
- Norges Bank, *Exchange rates* — daily middle rates for roughly 40
  currencies, the mid-point between buying and selling rates in the
  interbank market at a given time, based on market rates observed
  around 14:15 CET, published each business day at approximately
  16:00 CET; the Bank states the rates are "only intended to serve
  as an indication, and are not binding on Norges Bank or other
  banks". The USD figure equals the same day's ECB concertation
  EUR/NOK divided by EUR/USD, the same derivation as SEK's USD
  rate. Table 8 December 2026: 1 USD = 9.8612 NOK,
  1 EUR = 10.6955 NOK. Norges Bank policy rate 4.50% since the
  25bp hike of 24 September 2026 (second hike of the cycle); next
  decision 17 December 2026. DNB transfer (overførsel) board,
  8 December 2026: USD buy 9.8340, sell 9.9280. Used in §3.13 as
  the SATNOK settlement fix.
- Banco de México, *Exchange rate (FIX)* — determined each banking
  day as an average of quotes in the wholesale foreign-exchange
  market for operations payable in 48 hours; informed from 12:00
  onwards (Mexico City time); published in the Diario Oficial de la
  Federación one banking day after determination; used to settle
  US-dollar-denominated liabilities payable in Mexico on the day
  after that publication (Circular 3/2012, Title III, Chapter V; SIE
  series SF43718). The FIX determined 9 December 2026 was 19.7590
  (settles obligations on 11 December); the FIX that settled
  obligations on 9 December was 19.8195 (determined 7 December).
  Cross-checks 9 December 2026: Finnhub OANDA close 19.8117, ECB
  reference 19.7963, Banxico closing rate 19.7740. Banxico policy
  rate 6.25% since the 25bp cut of 5 November 2026; next decision
  17 December 2026. BBVA México branch-counter board, 9 December
  2026: USD buy 18.9100, sell 20.0600. Used in §3.14 as the SATMXN
  settlement fix.
- Brazil, Decree 6,306/2007, art. 15-B, as amended by Decree
  12,499/2025 — IOF 3.5% on foreign-exchange operations for individuals
  (card purchases abroad, cash FX, prepaid travel cards, remittances),
  in force 11 June 2025, restored by Supreme Court injunction 16 July
  2025 (ADC 96, merits pending); 1.10% for investment-purpose
  remittances, 0.38% on inbound FX. Re-verified December 2026.
- Synthetix docs — synthetic fiat (sUSD, sEUR, sJPY) and debt-pool model.
- Egorov, M. (2019), *StableSwap — efficient mechanism for
  Stablecoin liquidity* — the StableSwap invariant and A = 100
  reference. https://curve.fi/files/stableswap-paper.pdf
- Adams, H. et al. (2021), *Uniswap v3 Core* — concentrated
  liquidity, virtual reserves, up to 4000x capital efficiency vs v2.
  https://uniswap.org/whitepaper-v3.pdf
- Curve Docs, *CryptoSwap Exchange: Overview* and *Understanding
  CryptoSwap* — dynamic peg via internal EMA oracle, rebalance only
  when fees cover the cost. https://docs.curve.finance/developer/amm/legacy/cryptoswap-overview
- Spark (2026), *Stablecoin AMMs Compared* — on-chain slippage
  comparison: at US$ 100,000 Curve ~0.01% vs Uniswap v3 0.03–0.05%;
  at US$ 1,000,000 Curve 0.01–0.02% vs v3 0.05–0.10%.
  https://www.spark.money/tools/stablecoin-automated-market-maker-comparison
## Disclaimer

This is a design document, not an investment offer and not financial,
legal, or tax advice. SATX tokens do not exist as deployed tokens. No
funds should be sent to any address claiming to be SATX. The design has
not been audited. The numbers are simulations on the stated assumptions
— including illustrative FX rates (EUR/USD 1.08, USD/BRL 5.40) that are
not live quotes — not guarantees. Swapping tokens on-chain does not
remove tax or reporting obligations in your jurisdiction.
