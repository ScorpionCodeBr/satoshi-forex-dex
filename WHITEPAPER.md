# Satoshi Forex DEX (SFD) — Bitcoin-Collateralized Fiat Vaults, and the Market They Could Become

**Protocol:** Satoshi Forex DEX (SFD)
**Design version:** 0.11.1 (2026-12-18, `CHANGELOG.md`; a patch --
parameters unchanged, one minor code fix and the measured hosted
dispatches). This body was rewritten for 0.10.0 and stitched to the
closing council (DECISIONS 53); the v0.3.0 text it replaces lives in git history.
**What exists:** Tier-1 bilateral, non-fungible DLC vaults for USD, EUR
and BRL — design, motor and simulations on the closed ruler in
`V1_RULER.md`, **NOT a product**. Adoption zero, no live liquidity, real
stability/peg unproven, no token, no mainnet deployment, no independent
audit, no real funds. Mainnet or real money only on the owner's new
express decision.
**Language:** American English. Portuguese:
[WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md).

## Abstract

A SFD vault is a two-party contract on Bitcoin L1. A user who wants
`M` units of fiat exposure and a hedge provider (HP) who wants leveraged
long bitcoin each lock bitcoin in a Taproot 2-of-2 DLC; an oracle
attestation of the BTC/fiat price completes exactly one pre-signed
settlement transaction (CET). Inside the collateral band the user
receives `M` worth of bitcoin at the attested price, before fees and up
to grid and satoshi rounding; the HP takes the rest. Outside the band
the split **clamps**: below the floor the whole vault goes to the user
(still worth less than face), above the cap the cap split pays. No tail
creates collateral, and no sentence in this paper means "you always get
face back."

v1.0 is that bilateral vault, in three attestation paths (single oracle,
threshold, cohort), plus an emulated engine and market that test
accounting and incentives in one process. The original vision — fungible
SATX tokens, a 24/7 forex DEX with pools and forwards — is not built; it
is a post-v1.0 limit gated on evidence (DECISIONS.md section 23), and
this paper keeps the two apart in every section. A fiat price is external
data, so SFD is trust-minimized, never trustless; section 4.4 states the
trust of each path exactly.

This paper is a design document, not an investment offer and not
financial, legal, or tax advice.

## 1. Status, on two rulers

### 1.1 Both numbers, always together

| Ruler | Progress | Denominator |
|---|---|---|
| **v1.0** (`V1_RULER.md`) | **37/37 slices closed = 100%** (DECISIONS 53 condition met 2026-12-18: the first hosted push was unrunnable and C7 reopened at 36/37, then the corrected push at `17d4fe4` was green in both `ci.yml` and `regtest.yml`, job by job in `GATES_C7_C8.md`) | Tier-1 bilateral, non-fungible design for USD/EUR/BRL — design, motor and simulations reachable offline, on regtest/Signet, and in labelled emulation. Partial counts zero. |
| **Full vision, Phases 0–5** (`ROADMAP.md`) | **40.8%** | Everything the roadmap promises, including independent audits, guarded mainnet, years of clean operation and the long-tail currencies. Weights and arithmetic in `README.md`; a partial deliverable counts 0.5. |

The distance between the numbers is the point: a closed laboratory
ruler beside a much larger vision. The closing council (DECISIONS 53,
2026-12-18) closed C8 and closed C7 conditional on hosted CI; the
first push was unrunnable, C7 reopened at 36/37 by that condition's
own trigger, and the corrected push at `17d4fe4` was green in both
workflows, so the condition is met, not waived. The remainders it judged, and the named limits that
remain, are in `GATES_C7_C8.md`. Closing the laboratory ruler moved
the full vision by exactly nothing.

### 1.2 What v1.0 is, and is not

v1.0 is direct DLC vaults between the user key and a hedge provider,
plus accounting emulation. **No transferable SATX is issued against
them**, because a secondary holder does not hold the vault key and cannot
co-sign weekly rolls or an L1 exit (DECISIONS.md section 23). Fungible
Tier-2 SATX, omnibus rolls, passive self-custody and tradable BULL2 are
honest post-v1.0 limits, reopened only on evidence: a mature, verifiable
bridge or demonstrated demand, plus the gates in section 23. Where this
paper says SATUSD, SATEUR or SATBRL, it means a vault of that currency,
not a token anyone can hold or trade. Later currencies (sections
3.6–3.14) are designs on paper, outside v1.0.

## 2. The problem

### 2.1 A market with opening hours

Foreign exchange moves about US$ 9.6 trillion per day (triennial central
bank survey, April 2025; Appendix B) and still closes on weekends, prices
by size, settles through correspondent banks in days, and needs a bank to
enter. Retail spreads and, in some jurisdictions, transaction taxes sit
on top: in Brazil, Decree 12,499/2025 sets 3.5% IOF on general outbound
FX for individuals. The on-chain alternatives so far are permissioned
(issuer stablecoins that can be frozen, approved institutions only) or
unbacked (synthetic exposure with no collateral claim). A
bitcoin-collateralized vault whose math is currency-agnostic is a
credible laboratory for 24/7, self-custodied fiat exposure and direct
crosses. Whether it can become a market depends on the unproven parts
named in sections 9 and 10: hedge-provider economics under stress,
oracle independence, fungibility without losing the exit, and audits.
Swapping on-chain would not remove tax or reporting duties where you
live; this is not tax advice.

## 3. The vault

### 3.1 Definition

For face `M` in currency X at entry price `P0` (BTC/X, 1-hour TWAP), the
user locks `C = M / P0` BTC and the HP locks its class share (section
3.2) in one Taproot 2-of-2 DLC output. Both parties pre-sign, with
adaptor signatures, one CET per announced oracle outcome, plus a
timelocked refund. The oracle reveals exactly one outcome secret; that
reveal completes exactly one CET, which either party can broadcast
alone. Inside the band, settlement pays the user `M / P1` BTC at the
attested price `P1`, before fees, up to CET-grid and satoshi rounding;
the HP receives the rest. The vault is meant to roll every 7 days, or
early at ±30% (section 4.5), into a successor at the new price, so the
band re-anchors before an ordinary move reaches an edge. A roll needs a
co-signature every 7 days from the user side (or a delegate): passive
cold storage is not a v1.0 property.

One collateral for every currency is the generalization: only the price
feed changes per currency, vaults for different currencies are
independent, and insurance accounting is per currency. It is also the
shared risk: a bitcoin crash hits every currency at once, and the
BTC/USD leg is common to every cross.

### 3.2 Classes, the grid, and the continuous clamp

Two classes exist. **2x:** each side locks `C`, total `2C`, band
[0.5x, 2.0x] of `P0`; the HP position is a 2x long. **1.5x**
(DECISIONS.md section 21): the HP locks `2C`, total `3C`, floor `P0/3`,
cap 2.0x — more collateral under the same face, at a higher funding cost
to someone; the HP funding share on lock is halved (1.20% vs 2.40% at
300 bp/year, `V1_RULER.md` B10). The 1.5x class is library terms, grid
and one-process journal emulation, with a 1.5x cohort bucket confirmed
on regtest; the WP5 driver stays 2x only, and no live HP capital exists
for either class.

Per vault, the announced outcomes are a 301-step grid across the band
**plus two tails: 303 CETs a tier** (DECISIONS.md section 37). Step
**301**, price strictly below the step-0 price, pays the whole vault to
the user, HP 0, stated directly as total/0. Step **302**, price strictly
above the step-300 price, pays exactly the cap split. `price_bps` carries
sentinels (0 and 4,294,967,295 — unbounded below/above, never a price
and never a roll trigger); boundary prices themselves still settle steps
0/300, and one cent outside settles the tail, cent-for-cent in both
classes. A pre-tail announcement is a different event with a different
set id and fails closed, never silently upgraded. Conservation
user + HP = total holds for all 303 outcomes, both classes. A roll from
a tail is refused by name everywhere: the actual price is unknown, only
the boundary, so no successor can be priced from it — settle the tail
and reopen on fresh terms.

The tails exist because an adversarial pass reproduced their absence
(`GATES_C7_C8.md`): on the section 3.3 example, −50.0% paid 100% of face
and −50.1% had no CET, so the refund paid 49.9% of face — about 50 points
for a 0.1% print, a direct bribe incentive at the floor; at +100.1% the
refund handed the user BTC worth 200.1% of face. After the tails, same
example, percent of face at that price, before fees (DECISIONS.md
section 37): 2x −50.1% pays 22,222,222 sats to the user (99.80%, was
49.90% by refund); −60% 80.00% (was 40.00%); +100.1% the cap split
5,555,556 / 16,666,666 (100.05%, was 200.10%); 1.5x −70% 33,333,333 sats
(90.00%, was 30.00%); 1.5x +100.1% 5,555,556 / 27,777,777. Continuous at
both boundaries, no cliff — and still a clamp, not the peg: below the
floor the vault is worth less than face, and above the cap the user
gains past face (125% at +150%) while the HP's gain is capped, which an
HP prices in funding.

Grid quantization is real and measured. On the legacy linear grid v1,
swept every US$ 1, the worst deviation from exact face is **50.4 bp at
2x and 83.0 bp at 1.5x**, past the insurance fund's 50 bp deductible —
which is gap-only first loss and never meets the in-band deviation at
all (DECISIONS.md section 39). The adopted constant-ratio grid v2 is
now wired, versioned (v1 vaults keep their rows bit for bit; v2 is an
explicit choice bound in the vault id): same 301 CETs plus tails, same
boundary cents, exact peg, exact-midpoint selector, and measured on
the wired code every US$ 1 at worst **23.2 bp (2x) and 30.0 bp
(1.5x)**, inside the 50 bp criterion, signed means +0.02/+0.04 bp,
mean absolute deviation honestly unchanged (11.55/14.93 bp). Either
way the deviation is bilateral and the fund does not cover it. The v2
early edge is the selector's image of the trigger prices (DECISIONS.md
section 47: step 73 priced 6.02 bp of P0 inside the line, declared, no
hole and no clamp), and both v2 settlements are regtest-spent 12/12.

### 3.3 Worked example — run from the code

USD vault, face **US$ 10,000**, `P0` = US$ 90,000/BTC (illustrative, not
a quote). Numbers produced 2026-12-17 by `prototype/lifecycle.py`; fees
from `spec/params.json`. Each side locks **11,111,111 sats**; total
22,222,222 sats. The 0.10% mint fee on the user side is 11,111 sats; L1
miner fees, funding and spread are not in this table.

| BTC at settlement | You receive | Provider receives | Reading |
|---|---|---|---|
| US$ 45,000 (−50%, floor) | 22,222,222 sats | 0 | Face, exactly at the floor |
| US$ 63,000 (−30%) | 15,873,016 sats | 6,349,206 sats | Face; early-roll trigger |
| US$ 81,000 (−10%) | 12,345,679 sats | 9,876,543 sats | Face, before fees |
| US$ 90,000 (unchanged) | 11,111,111 sats | 11,111,111 sats | Both whole |
| US$ 99,000 (+10%) | 10,101,010 sats | 12,121,212 sats | Face; provider gains 2x the move |
| US$ 180,000 (+100%, cap) | 5,555,556 sats | 16,666,666 sats | Face at the top of the grid |
| US$ 36,000 (−60%, gap, tail 301) | 22,222,222 sats = **US$ 8,000 (80% of face, before fund/fees)** | 0 | Whole vault to the user; the shortfall is real |

EUR is the same vault with a BTC/EUR feed; USD and EUR vaults were funded
and settled on Signet under one oracle round, both CETs confirmed in
block 335268 (2026-12-15, pre-tail design). That proves the prototype
path on a test network, not a peg.

### 3.4 The currency designs, condensed and audited

Sections 3.5–3.14 keep the audited vault arithmetic of each designed
currency at its dated researched rates (December 2026, not live quotes).
The longer feed, cost and volatility research of the v0.3.0 body lives in
git history; every derived number is still asserted by `simulate.py` and
independently recomputed by `scripts/audit_currency_math.py` (167 checks,
Appendix A). Cost comparisons in those scripts are model arithmetic
against dated quotes — there is no live AMM, no live liquidity and no
route anyone can take today; for example the dated JPY comparison nets
¥ 1,592,500 by the bank route against a modelled saving of +¥ 13,196.75,
which proves arithmetic, not a price on offer. Only BRL is in v1.0
(regtest, section 9); the rest are later-currency designs, each needing
its own oracle diversity review before any launch. "Face" below is a
vault amount, not a token issued.

### 3.5 SATBRL: the first emerging-market currency, designed (December 2026)

**Status:** in v1.0; vault settled and rolled on regtest (23/23, synthetic PTAX-midpoint fixes; no live feed, no threshold set, no real peg proved).

**Vault.** Face **R$ 10,000 SATBRL**. Researched rates, dated 8 December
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

### 3.6 SATJPY: the third most-traded currency, designed (December 2026)

**Status:** later-currency design, outside v1.0; no vault, oracle or liquidity exists.

**Vault.** Face **¥ 1,000,000 SATJPY** — ¥ 10,000 is about US$ 62, too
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

### 3.7 SATGBP: the fourth most-traded currency, designed (December 2026)

**Status:** later-currency design, outside v1.0; no vault, oracle or liquidity exists.

**Vault.** Face **£ 10,000 SATGBP** — about US$ 13,000 at the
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

### 3.8 SATCHF: the sixth most-traded currency, designed (December 2026)

**Status:** later-currency design, outside v1.0; no vault, oracle or liquidity exists.

**Vault.** Face **CHF 10,000 SATCHF** — about US$ 11,682 at the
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

### 3.9 SATAUD: the seventh most-traded currency, designed (December 2026)

**Status:** later-currency design, outside v1.0; no vault, oracle or liquidity exists.

**Vault.** Face **AUD 10,000 SATAUD** — about US$ 6,576 at the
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

### 3.10 SATCAD: the eighth most-traded currency, designed (December 2026)

**Status:** later-currency design, outside v1.0; no vault, oracle or liquidity exists.

**Vault.** Face **CAD 10,000 SATCAD** — about US$ 7,015 at the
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

### 3.11 SATNZD: the fifteenth most-traded currency, designed (December 2026)

**Status:** later-currency design, outside v1.0; no vault, oracle or liquidity exists.

**Vault.** Face **NZ$ 10,000 SATNZD** — about US$ 5,401 at the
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

### 3.12 SATSEK: the thirteenth most-traded currency, designed (December 2026)

**Status:** later-currency design, outside v1.0; no vault, oracle or liquidity exists.

**Vault.** Face **kr 10,000 SATSEK** — about US$ 966 at the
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

### 3.13 SATNOK: the sixteenth most-traded currency, designed (December 2026)

**Status:** later-currency design, outside v1.0; no vault, oracle or liquidity exists.

**Vault.** Face **kr 10,000 SATNOK** — about US$ 1,014 at the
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

### 3.14 SATMXN: the fourteenth most-traded currency, designed (December 2026)

**Status:** later-currency design, outside v1.0; no vault, oracle or liquidity exists.

**Vault.** Face **Mex$ 10,000 SATMXN** — about US$ 506.10 at the
December 2026 rate, the round figure. Researched rates, dated
9 December 2026 (not live quotes): BTC/USD US$ 49,342.13 (public BTC/USD daily close — the first section priced at the day's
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

## 4. Three attestation paths

The vault math is one; who attests, and what the attestation leaks, has
three answers. They settle the same clamp, so one crash never settles two
ways.

### 4.1 Single oracle

One oracle key announces the per-vault event (303 outcomes) and reveals
one secret. Rounds bind a TWAP, a cross halt and a nonce registry. This
is the only path that has run on Signet (USD/EUR, block 335268, pre-tail)
its tails regtest-confirmed first: 19/19 checks
(`prototype/regtest/rehearse_tail_cets.py`), where on the US$ 100
prototype vault 301 confirmed as one 222,022-sat output after the 200-sat
fee, 302 as 55,556 / 166,466, and consensus itself refused the floor/cap
secret on the tail. Trust is total in that one key: it can attest any
announced outcome, or stay silent and force the refund.

### 4.2 Threshold oracle

Seven operators under **two distinct FROST group keys**: normal 5-of-7
and stress 6-of-7 (BTC moves >20% in 1 hour), each tier with its own
disjoint CET grid and a fresh per-vault-event nonce DKG — one key cannot
prove signer count. Asymmetric absolute locktimes: stress CETs final at
maturity, normal CETs at maturity+3,600 s — a one-hour L1 priority window
for 6-of-7, not absolute enforcement; after the window 5-of-7 is valid
again if no stress CET confirmed. Absolute enforcement needs covenant
capability production Bitcoin does not have, and is a post-v1.0 limit.
Actual DKG 5-of-7/6-of-7 shares completed both tier CETs on regtest
(21/21, consensus rejecting the cross-tier secret), the v2 price round is
signed by those shares, consumed fail-closed by the engine, and signed in
a per-operator session over loopback transport; oracle liveness under
partition/drop/delay/crash is measured in emulation (DECISIONS.md section
31: outside the stated bound, fail-closed and never two prices).
Both threshold tails have since spent in both tiers on regtest
(**49/49**, `docs/threshold-tail-regtest-2026-12-17.md`): 301/302 under
stress 6-of-7 inside its window and normal 5-of-7 after maturity +
3,600 s, plus genuine-boundary controls, from actual DKG shares, real
consensus, mocktime. **Boundary:** one process held the operators, so
independence and a live price round are not proved (the early-settlement
transport since runs separate local processes, section 4.5; that is not
independence); the Joint-Feldman DKG bias limit and a vetted Noise_XX channel
stay real limits.

### 4.3 Cohort buckets

A per-vault announcement singles the vault out to the oracle. The cohort
path (DECISIONS.md sections 33, 36, 38) announces one vault-id-free event
per (currency, maturity) cohort on a daily schedule; every vault
pre-signs the whole pinned table, **5,501 buckets a tier** (0..5500): the
band at its representatives, below the floor the whole total to the user,
above the cap the cap split — the same clamp as section 37, one nonce,
one reveal, identical counts and byte sizes for every vault of every
class and entry. Full enumeration was chosen by a council with criteria
fixed before counting (`docs/cohort-tail-council.md`); an extended band
was rejected outright (the same cliff, moved), and digit decomposition
multiplies nonce ceremonies by 13. The measured price is real: about 38.5
CPU-seconds of pre-signing a vault in release, 759,340 bytes stored,
about 1.08 MB a party on the wire; a provider with 10,000 cohort vaults
signs about 53 CPU-hours a week and stores 7.6 GB; debug setups cost
about 293 CPU-seconds each, so cohort suites belong in release. A cheap
phone was not measured — no physical hardware exists in this project, so
phone time is an unmeasured limit. Privacy precisely: non-singling-out by
the oracle, not anonymity — funding amounts and timing stay public.
**Boundary:** cohort tails are regression-proved in emulation (every
bucket settles and conserves, no one-bucket jump reaches 1% of the
total, band-only plans refuse by name) **and spent in regtest, 47/47**
(`docs/cohort-tails-regtest-2026-12-17.md`): lower tail, upper tail and
both floor boundaries (2x and the 1.5x dust bucket), each from the
complete 5,501-bucket table pre-signed in release, completed from actual
5-of-7/6-of-7 DKG shares, consensus refusing the neighbour-bucket
secret. Honest edge: only those buckets spent — all-5,501 conservation
is the library regression, not 5,501 spends; one process held the
operators, buckets chosen not feed-measured, USD only, mocktime.

### 4.4 The trust model, exactly per path

| Path | You trust | You do not need to trust | Silence / refusal |
|---|---|---|---|
| Single oracle | That one key attests the true outcome, on time | The counterparty to settle: the attested CET broadcasts alone | Refund after locktime, each side's own collateral |
| Threshold | That 5-of-7 (6-of-7 in the stress window) do not collude or share one failure; independence is unproven — one process in every rehearsal | Any single operator; the counterparty at maturity | Refund; early settlement wired and regtest-proved, transport built in local emulation (4.5) |
| Cohort | The same threshold set, plus the pinned table; the oracle cannot single your vault out | Any single operator; that the oracle knows your terms | Refund; cohort early checkpoint spent in regtest 15/15, transport in local emulation (4.5); roll from a cohort CET does not exist yet |

In every path you also trust: Bitcoin consensus, the correctness of this
unaudited code, your own key custody, and that the attested price was
true at its window (section 5). Nobody holds your bitcoin for you — and
nobody can make the vault worth face below the floor.

### 4.5 Rolls, per path

Every 7 days, or early at ±30%, the vault is meant to roll into a
successor at the new price, with exact top-up or withdrawal arithmetic.
Driver-level and keeper rolls are closed on regtest (A8: exact top-up
95,738 sats at −30% into the reopened 317,460-sat vault, withdrawal 50,782
sats at +30% into 170,940; A13: co-signed rolls confirmed, amounts read
back from the confirmed transactions). The WP6 Signet roll maturing
2026-12-22 is a dated observation, not a result; if it fails, A8 reopens.

**Per path, precisely (C8 finding).** A roll needs co-signatures. On the
single-oracle path, refusal or timeout settles the attested CET alone —
corrected from an earlier "refusal → refund", which at −30% would pay the
refusing party 47,719 sats (DECISIONS.md sections 25, 35); HP-refusal
settlement is not fee-free in v1.0. On the threshold and cohort paths the
tier CETs carry `lock_time = maturity` (stress) or +3,600 s (normal), so
an early ±30% roll is **cooperative only**, and in the wired drivers a
refusal followed by a further fall still settles only at maturity, at
the tail clamp. **Update, same day
(DECISIONS.md section 41, `docs/early-settlement-council.md`):** the
mechanism that removes the counterparty — never the oracle — from that
exit is decided, implemented at the oracle and transaction layers and
consensus-proved on the threshold path: a first-passage early event
(hourly; 184/196 added CETs at 2x/1.5x, one nonce DKG a vault) whose
−40% CET confirmed in regtest about seven days before maturity from six
real DKG shares, **11/11**, consensus refusing the wrong-step reveal;
the cohort shape is six-hourly stress checkpoints. **Wired the same
day (DECISIONS.md section 44):** two-party sessions and the `SFDE`
encoding, the chain-agnostic keeper naming the cooperative successor
in the same entry (a priceless fresh vault on a tail), padding, the
operator runbook, and the cohort checkpoint spent under consensus,
**15/15** -- an in-band checkpoint completes no row, about -40%
confirmed days before maturity, below the floor a 2-digit tail prefix.
Cycle 3 built the transport (DECISIONS.md section 46): separate operator
processes, burn fsynced before any share is on a wire and refused again
after SIGKILL, shares encrypted pairwise, aggregation atomic with the
board's write-once slot, a keeper polling the board with party-only CPFP;
and grid v2 early settlement on the price-zone edge, regtest 12/12
(section 47). Still open, so C8 does not self-close: provisioning is not
the DKG ceremony, the 84-a-day digit-nonce batches and a fallback proposer
are not driven over those processes, the successor is named, not executed,
and no operator is independent -- local emulation, one machine. An early settlement pays out; reopening a successor
stays a cooperative roll or a fresh vault.

### 4.6 Refund and fee-market survival

The timelocked refund is the exit for oracle silence only: each side's
own collateral, which in a crash is worth far less than face — silence in
a crash is the worst case, and the design says so. Drivers fix an 86,400 s
grace, and since 2026-12-17 (DECISIONS.md section 40) that 86,400 s is
the builder floor itself: +1 s, +3,601 s and +86,399 s refuse by name in
Rust and at Python keeper registration, on all three paths.
Fee-market survival (DECISIONS.md section 29) is a plain v2 CPFP bump
builder with a mandatory fee cap and refusal past it, a planned roll
priced as the CPFP child itself, and a regtest congestion rehearsal at
emulated scale. Limits: no live auto-bump driver, caller-observed market,
and exact-input funding with no change has no unilateral bump path.

## 5. Oracle data

BTC/USD is the median of a public spot exchange set; liquid BTC/X uses
direct spot from the same set plus a local venue where the pair is liquid;
thin X uses `BTC/USD × USD/X`, where USD/X is the median of the
central-bank reference rate and two commercial FX feeds. Outlier rejection
0.5% for crosses, 1% for BTC. TWAPs: 1 hour for settlement/roll, shortened
to 15 minutes in a stress hour (DECISIONS.md section 3); 5 minutes for AMM
re-centring in the model. BRL binds to the exact midpoint of the two PTAX
sides (section 20): neither party is a dealer at the fix, so either side
alone would hand one party a systematic half-spread rent; a missing side
or an inverted pair refuses by name. PTAX fixes the amount owed; a live
quote moves the money. Oracle identities, keys and feeds are meant to be
public, so anyone can verify a signature against the published price —
but seven independent operators, a real network and commercial intraday
FX are post-v1.0 limits, and spot signing is not venue truth. A daily
fixing against a 5-minute TWAP is a stated mismatch, not a solved one.

## 6. The market layer is emulation

The engine, AMM, router, insurance, cap ladder and forwards run as ledger
numbers in one process. They test accounting and incentives under stated
assumptions; they are not a DEX anyone can trade on, and no quote in this
section includes live liquidity, because none exists.

### 6.1 AMM and router, in the model

Hybrid oracle-bound pools (DECISIONS.md sections 8–11): oracle-re-centred
concentrated liquidity as the primary leg (genesis range 50 bps half-width,
volatility-scaled), stableswap fallback (A = 25), mint/redeem as final
backstop; genesis reserves 50% CL / 50% stableswap; swap fee 0.05%, split
80/20/0 LP/insurance/protocol until the fund reaches its target. During a
circuit breaker (>20% in 1 hour) swaps and deposits pause until a
stress-tier re-centring; withdrawals and fee claims never pause. The router
quotes whole vaults and exact multi-vault subsets on a denomination ladder
(section 26, no buffer pool). Quote v2 (DECISIONS.md section 42) admits
tail 302 above the cap at exactly the cap split -- flat, so pushing a
print across the cap gains 0 sats -- and refuses 301 by name before
booking, because `gap_settle` is that exit. Routing a gap settlement plus
its draw into a fresh mint was counted and refused (DECISIONS.md section
49: unfundable same-face, escrow is not proceeds, the draw and breaker
pauses, a first-come thin fund, a measured 28,614-sat boundary cliff --
301's ledger boundary is not flat; on L1 gross it is); the exit-only
route is built, and its zero-shortfall mint leg was removed
2026-12-18 (M5: the deductible band re-levered 99.9% of face with
fresh insurance one cent above a 1-satoshi pause trigger;
`docs/m5-cliff-and-relever-council-2026-12-18.md`), 0 sats over the
manual sequence. Old journals replay under
version 1 byte for byte, and a vault is quoted on its pinned grid
version.
Mint/redeem fees are 0.10% each in the model. A pool quoting worse than the
backstop would be arbitraged — in a market with arbitrageurs, which this
emulation does not have.

### 6.2 Forwards, capped — never "guaranteed"

A bilateral forward is a DLC with a future settlement date. To bound the
worst case inside the range, **the hedger locks 2x the locked amount in BTC
at inception and the HP locks 1x** (the [0.5x, 2.0x] asymmetry); for a
€ 100,000 hedge that is roughly € 200,000 of BTC locked by the exporter —
the capital cost is the product's main limit. The € 100,000 example at
EUR/BRL 5.832 has a strike value of R$ 583,200 **inside its collateral
band**. It is a capped, collateralized forward, not R$ 583,200 guaranteed:
beyond the band the payoff caps at the boundary amount, collateral is
BTC-backed (wrong-way risk), rolls at ±30% can require top-ups from either
side, and "no margin calls" means no intraday calls inside the band, not no
further capital at a roll. `simulate.py` printing the strike arithmetic
proves arithmetic, not payment. Forwards are emulation, gated after spot
is proven (DECISIONS.md section 22).

### 6.3 Fractional routing and the class-B pause

Fractional routing (section 26) is a denomination ladder plus an exact
subset router, exact only at the ladder unit, re-laddering at roll not
wired, pre-opened output vaults with matched HP assumed. The class-B
weekend/staleness pause (section 27) fails closed on swaps and deposits,
never on withdrawals or claims, with a wide genesis and a sqrt-age
staleness fee — unbound emulation: no bound class-B pool, signed class-B
round or fixing feed exists, so clock and fixing time are caller-asserted.
The global R factor was rejected for Tier 1 with council numbers (section
28: no atomic carrier, the cut pays the safe vault's HP, a run manufactured,
par broken); the candidate stays disabled by test.

## 7. Economics: a ledger, and the one carrier Bitcoin allows

### 7.1 Fund, fees and cap — the declared limit

**Between two bilateral strangers there is still no carrier, and now
that is a proof, not a gap** (DECISIONS.md section 43): a trustless open
mutual fund needs a covenant Bitcoin does not have, whoever can sign a
not-yet-enumerated fund spend can sign a theft, and a global cap or a
compulsory protocol fee is impossible for the same reason -- two strangers
can always fund a plain bilateral DLC no consensus rule will ever know
about. What can exist is a club, and it was built: the **closed insured
cohort epoch fund**. Custody is the members, n-of-n, a dead key path, no
custodian to bond; insured terms v2 pay the epoch's fees on chain in the
funding transaction; one session before any broadcast fixes the
consolidation, a draw per short bucket adaptor-locked to the same cohort
attestation that settles the vaults (no claim, no queue, the pro-rata
haircut in the signed outputs) and the dissolutions; the cap binds
insured supply at enrollment and uninsured vaults not at all. Regtest
**24/24**, the whole 3,071-bucket table pre-signed and recomputed
secret-free, thefts and a double draw refused by consensus. Exact edges:
the Rust builder and drivers now emit the v2 fee output (DECISIONS.md
section 48, regtest 18/18, one normal-tier draw chain-spent; 84 sats of
dust at WP5 scale, so shipped WP5 vaults refuse insurance by name), but
the roll transaction carries no v2 fee output, the chunked setup protocol
is priced, not built, the carryover in the rehearsal was minted, not
accumulated over years, one epoch of premiums is 0.078% of a -55%
shortfall, and accumulation against the members' will is not claimed.
**Cover is maturity-only by default, and an early exit forfeits it**
(DECISIONS.md section 51, printed in the insured terms themselves):
the final adversarial reproduced a holder who paid the premium,
early-settled a mid-epoch crash, and collected nothing when the price
recovered. Indemnity was counted impossible at the member cap
(claimant subsets); the opt-in answer is a parametric early tranche,
a separate UTXO pre-signed per checkpoint band and paying on the
index, not on proof of exit, with its basis risk stated -- riding out
the crash also collects, and the first broadcast claim spends it.
Outside an insured epoch, everything below is accounting, not money
anyone can claim. In the ledger: per-currency fund, target 5% of that
currency's supply; effective cap `min(tier, max(tier-0, fund/2.5%))`, so
promotion without a funded fund unlocks nothing past the bootstrap cap
(section 24); funding on the capped kinked curve of sections 21–22, wired
in section 34 and indexed in `spec/params.json`: 3% APY to 80% utilisation,
12% hard cap at 100%, on notional, floor-20% fund / remainder HP, mint
pausing past full utilisation instead of the fee rising without bound. The
old 1–8% stability band is superseded as a fee — there is no 1% floor under
the curve, 3% is its base knot, not a choosable default — and the same
numbers survive only as a different quantity: the [100, 800] bp explicit
governance rate of the legacy accrual path (the composed keeper, which has
no bonded registry, still charges that rate and is not utilisation
funding), whose 800 bp replay forgery bound is never widened to 1,200; in
the wired motor that legacy accrual is zero-elapsed after a funding accrual,
so the two never double-charge (reconciled 2026-12-17,
`docs/router-tail-quote-v2-and-funding-parameters-2026-12-17.md`); protocol
roll fee 1 bp (0.01%) of successor collateral, user side pays, at most one
charge per 7 days per lineage, 0.52% annual ceiling, 50% insurance fund /
50% executing keeper; capped mining-fee pass-through (section 32); bonded
HP capacity registry, where the bond UTXO is proof of funds at check time,
not a slashable lock.

The haircut is quantified, not hidden (section 30): a 5% fund covers a 2x
gap only to −51.46%; at −60% ledger recovery is 82.00% (80.00% from the
vault tail, the rest fund, inside an insured epoch with a funded carryover). At −60% the 1.5x CET
still pays the holder 100.00% in simulation, at −70% 91.50% vs 61.50% at 2x
(`scripts/b10_class_1_5x_stress.py`). Beyond the fund, pro-rata haircut by
largest remainder. Time-to-fund in the stress ABM includes swap revenue
from a pool Tier 1 does not have — a declared scenario, said out loud.

### 7.2 Who pays

The who-pays ledger names a payer per line, and its hard finding stands:
a US$ 10,000 vault at 20 sat/vB and 3% funding **loses the HP 161 bp on a
flat price**; mining-fee breakeven notional is 16,701 (section 30). The
provider is not profitable by construction; small vaults are uneconomic at
those terms, and no parameter in this paper has met a real HP. Churn is
fixed one-way (the fund gets 60% of mint/redeem, not 50%). Declared
scenarios are not measurements: daily steps, constant funding and supply,
no HP hedging or capital cost.

## 8. Parameters (0.11.1, unchanged from 0.11.0)

| Parameter | Value |
|---|---|
| Classes | 2x (C + C, band [0.5x, 2.0x]) · 1.5x (C + 2C, floor P0/3, cap 2.0x) |
| Outcomes per vault | 301-step grid + tails 301/302 = 303 CETs a tier; cohort 5,501 buckets a tier |
| Roll cycle / early trigger | 7 days / ±30% (roll cooperative; unilateral early settlement wired, threshold 11/11, cohort 15/15, grid v2 12/12 in regtest, transport in local emulation) |
| Oracle | Single; or two distinct FROST group keys, 5-of-7 normal / 6-of-7 stress, stress priority window 3,600 s |
| TWAP | 1 hour; 15 minutes in a stress hour; 5 minutes AMM re-centring (model) |
| Circuit breaker | >20% in 1 hour |
| Mint / redeem fee | 0.10% each (ledger) |
| AMM (model) | A = 25, CL 50 bps half-width, 50% CL / 50% stableswap, fee 0.05%, split 80/20/0 |
| Funding | Capped kink: 3% APY to 80% utilisation, 12% hard cap at 100%, mint pauses past it (sections 21–22/34); legacy governance accrual [100, 800] bp, a different quantity |
| Protocol roll fee | 1 bp, 0.52% ceiling, 50% insurance / 50% keeper (ledger) |
| Insurance target | 5% of that currency's supply (ledger; L1 only inside a closed insured cohort epoch, section 43) |
| Refund grace | 86,400 s builder floor (DECISIONS.md section 40) |
| Supply caps (phased, per currency) | US$ 100k equiv. → US$ 1M → US$ 10M, fund-gated in code, not immutable |

`spec/params.json` indexes sections 1–20 plus funding (21–22/34); DECISIONS.md governs after that.

## 9. Evidence boundaries, honest

| Claim | Evidence | Not proved |
|---|---|---|
| Vault settles on chain | Signet USD/EUR, block 335268 (pre-tail); regtest consensus 49/49 | Mainnet, real fees, real counterparty |
| Tails clamp continuously | Single-oracle regtest 19/19; threshold both tiers 49/49; cohort tails 47/47; conservation all 303 / 5,501 in library | Independent operators, live feed choosing buckets, Signet tails, real gap |
| Threshold shares complete CETs | Regtest 21/21, actual DKG shares | Independent operators — one process held them |
| Cohort non-singling-out | 5,501 buckets; band/cushion regtest 26/26; tails 47/47 from full tables | Live oracle; phone cost; operator independence |
| Rolls | Driver and keeper rolls on regtest (A8/A13); early settlement threshold 11/11, cohort checkpoint 15/15, grid v2 12/12, separate operator processes with durable burn in local emulation | Signet roll (dated 2026-12-22); DKG batches and fallback proposer over those processes, independent operators, executed successor |
| BRL vault | Regtest 23/23, synthetic PTAX-midpoint fixes | Live PTAX feed, threshold set, real peg |
| Engine/AMM/fund/forwards | One-process emulation, journal replay, who-pays ABM; closed insured cohort fund in regtest 24/24; grid v2 wired, worst 23.2/30.0 bp every US$ 1 | Liquidity, HP capital, solvency under a real gap, chunked fund-setup protocol, roll-tx v2 fee output, the 28,614-sat 301 cliff and first-come ledger draw, any carrier for uninsured strangers (proved impossible) |
| Arithmetic | `simulate.py` + independent audit, 167 checks | That simulated numbers hold in production |

Counts and complete-run status are dated in `GATES_C7_C8.md`; a complete
suite run on one head is not proof of the next, and this paper does not pin
counts that move.

## 10. Risks and post-v1.0 limits

Core risks: oracle collusion or error (BTC/USD corrupts every currency at
once); oracle silence in a crash (refund, own collateral only); a gap past
the floor before a roll (clamp plus a finite fund that exists only inside an insured epoch); HP capital
never showing up, or drying up in a bear market (mint pauses, redeem stays
open in the model); implementation bugs in unaudited DLC code; fee spikes
against exact-input funding; grid deviation per version, v1 50.4/83.0 and v2 23.2/30.0 bp (section 39); regulatory
and tax uncertainty per jurisdiction. Full register: [RISKS.md](RISKS.md).

Post-v1.0 limits, never gates and never "waiting": mainnet and real money
(only on the owner's new express decision); fungible Tier-2 SATX / omnibus /
passive self-custody / tradable BULL2; rollup mint/redeem; absolute 6-of-7
L1 enforcement beyond the 3,600 s window; seven independent operators, real
network, vetted Noise_XX, commercial intraday FX; independent external
audits and formal proof; adoption, live liquidity, real HP/LP capital, peg
and solvency under a real gap; a global cap, a compulsory fee or any
fund carrier between uninsured bilateral strangers (proved impossible in
Bitcoin today, section 43 -- an issuer or a covenant, not a slice);
underwriter capital; Phase 4 scale
and Phase 5 long-tail currencies beyond USD/EUR/BRL. Triggers are in
`V1_RULER.md`.

## 11. Roadmap

Phases 0–5 and their hard gates are in [ROADMAP.md](ROADMAP.md); the
reproducible weights behind 40.8% are in `README.md`. In one line each:
spec and simulation; DLC prototype on Signet; threshold oracle and rollup
testnet; audits and guarded mainnet; scale only on evidence (clean months,
caps US$ 1M then US$ 10M, forwards after spot); long tail. v1.0 deliberately
cuts across that roadmap: it closes the bilateral laboratory and leaves the
market, the token and the money outside, by decision, not by omission.

## 12. Decisions

The numbered record is [DECISIONS.md](DECISIONS.md); `spec/params.json`
indexes sections 1–20 (the decided rollup target and fallback of
DECISIONS.md section 1, oracle lag, pool parameters, roll fee, PTAX
midpoint). Company and venue names are kept out
of this paper by the author's convention; the decision record names what it
decided. BULL2, if it ever exists, is one token per currency and class,
gated on the omnibus HP pool — token transfer does not transfer DLC
counterparty keys, a recorded moral-hazard limit.

**Council outcome (2026-12-17, DECISIONS.md sections 21-22).** Capped kinked
HP funding (3% to a 12% hard cap, mint pauses beyond it), a 1.5x vault class,
an anti-TWAP divergence fee, capped forwards, an oracle fee slice from
genesis and BULL2 tradability gated on the omnibus pool were adopted; a
BTC-denominated subordinated tranche, uncapped 30–50% funding, a volatility
fee term and worst-of pricing were rejected with numbers. Section 23 then
fixed Tier-1 bilateral, non-fungible; sections 24–36 wired the cap, routing,
pause, fee-market, who-pays, transport, cohort and economics; sections 37–38
built the tails. The SATNOK design is also complete on paper (section 3.13),
like every later currency here: designed, not built, not launched. Still
open: only the short list in `DECISIONS_PENDING.md`, each with its trigger,
plus the C7/C8 remainders in `GATES_C7_C8.md`. Nothing here authorizes
mainnet.

## Appendix A — formulas

```
C = M / P0                       user lock; HP locks C (2x) or 2C (1.5x)
T = 2C (2x) or 3C (1.5x)         total locked
User(P1) = clamp(M / P1, cap split, T)   grid-quantized inside the band
HP(P1)   = T - User(P1)          conservation, all 303 outcomes / 5,501 buckets
Tail 301: P1 < floor  -> user T, HP 0
Tail 302: P1 > cap    -> exactly the cap split
Roll trigger: |P / P0 - 1| >= 0.30, or 7 days
Cross SATX -> SATY: P_Y / P_X    (e.g. EUR -> BRL: 486,000 / 83,333.33 = 5.832)
AMM swap net (model): gross * (1 - 0.0005)
Mint/redeem net (model): gross * (1 - 0.001) * (1 - 0.001)
Effective cap: min(tier, max(tier-0, fund / 2.5%))
```

**Verification.** `simulate.py` asserts the derived numbers of sections
3.5–3.14; `scripts/audit_currency_math.py` recomputes them from the
researched inputs with Decimal arithmetic and no shared code: 167 checks, 0
failures. The audit exists because the SATSEK vault rate once shipped wrong
— BTC/SEK 4,586.98, dividing instead of multiplying — and was corrected to
491,881.50; correctness of the simulation proves nothing about a real peg.

## Appendix B — references

- Triennial Central Bank Survey of Foreign Exchange Markets (2025) — FX
  turnover about US$ 9.6 trillion/day, April 2025.
- Banco Central do Brasil, Resolution BCB 45/2020 — PTAX construction:
  four daily dealer polls, extremes dropped, published about 13:05 Brasília
  time. Decree 12,499/2025 — IOF 3.5% on foreign-exchange operations for
  individuals, general outbound FX.
- Central-bank daily reference rates for GBP, CHF, AUD, CAD, NZD, SEK, NOK
  and MXN, and the 4pm London benchmark fix for JPY — dated tables and
  methodologies as researched in December 2026, recorded in git history and
  `simulate.py`; several publishers state their rates are indicative, not
  transaction benchmarks, which any launch review must re-examine.
- Satoshi Dollar (SATD), the predecessor vault design this paper generalizes
  from one currency to a family.
- DLC, Taproot, MuSig2 and FROST specifications (BIPs and the DLC
  specification) — adaptor signatures, enumerated outcomes, threshold
  Schnorr.

## Disclaimer

A design and laboratory, not an investment offer and not financial, legal
or tax advice. No SATX token exists. Nothing here is independently audited,
deployed to mainnet, or a promise that simulated numbers hold in production.
Adoption zero, no live liquidity, real stability/peg unproven. Mainnet or
real money would require the owner's new express decision and the roadmap
gates. Never send funds to any address claiming to be SATX.
