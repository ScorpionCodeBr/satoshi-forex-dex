# Satoshi Forex DEX (SFD)

**Every fiat, backed by bitcoin. Every pair, tradable at 3 a.m. on a Sunday. Every holder, their own bank.**

1 SATX = 1 unit of fiat currency X — SATUSD = US$ 1, SATEUR = € 1,
SATBRL = R$ 1, SATJPY = ¥ 1, SATGBP = £ 1, SATCHF = CHF 1, SATAUD = A$ 1, SATCAD = C$ 1, SATNZD = NZ$ 1, SATSEK = kr 1, SATNOK = kr 1, SATMXN = Mex$ 1. The BTC never leaves
Bitcoin. There is no bank, no custodian, no broker, and no company
in control.

> **Status: Design v0.1 — not deployed, not audited, no token exists, no real funds.**
> This repo holds a manifesto, a paper, and a simulation. Do not send funds to any address claiming to be SATX.

Portuguese version: [README.pt-BR.md](README.pt-BR.md) · Manifesto: [MANIFESTO.md](MANIFESTO.md) · Full design: [WHITEPAPER.md](WHITEPAPER.md) · [WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md)

## Why

Foreign exchange moves **US$ 9.6 trillion per day** (BIS Triennial Survey,
April 2025) — about US$ 3.5 quadrillion a year, ~30x world GDP. It is the
largest market on Earth. And for an ordinary person it is closed on
weekends, priced by size (a corporation pays ~0.1% spread, a worker pays
1–3%, plus 3.5% IOF on foreign purchases in Brazil), settled in two days
through correspondent banks, and accessible only with a bank account.

Satoshi Forex DEX generalizes the [Satoshi Dollar](https://github.com/ScorpionCodeBr/satoshi-dollar)
vault — one currency, USD — to **every fiat currency**, and turns the
family of bitcoin-backed fiat tokens into a Forex DEX that never closes.

## How it works

1. **One vault, any currency.** Mint `M` SATX by locking `M / P0` BTC
   (you) + the same amount (a hedge provider) in a Taproot 2-of-2 DLC
   vault on Bitcoin L1, where `P0` is BTC/X. At settlement you always
   get `M` worth of BTC back; the provider takes the rest — a 2x long
   BTC position. Range [0.5x, 2.0x], roll every 7 days or early at ±30%.
   The vault math is currency-agnostic: auditing it once audits every
   currency.
2. **Two ways to swap.** **AMM pools** (SATX/SATY, centred on the
   oracle cross rate, 0.05% fee, one transaction, atomic) for speed —
   or **mint/redeem** (burn SATX for BTC, mint SATY, 0.20% total) as a
   backstop that works for any pair, even one with no pool, and bounds
   how far a pool can deviate.
3. **Direct crosses.** SATEUR → SATBRL directly at the cross rate
   (EUR/BRL 5.832 in the worked example), no forced detour through the
   dollar, no double spread.
4. **Oracle, minimized.** 5-of-7 independent oracles (FROST threshold),
   1-hour TWAP, BTC/USD from major exchanges, thin FX crosses from
   central-bank reference rates + commercial feeds. The oracle set is
   the residual trust, stated plainly — not hidden.

## Worked example — verified by simulation

Mint **€ 10,000 SATEUR** at BTC/EUR € 83,333.33 (illustrative:
BTC/USD US$ 90,000, EUR/USD 1.08). You lock 0.12 BTC, the provider
locks 0.12 BTC.

- BTC falls 10%: you keep **0.133333 BTC = € 10,000**. Provider: € 8,000 (-20%).
- BTC rises 10%: you keep **0.109091 BTC = € 10,000**. Provider: € 12,000 (+20%).
- BTC falls 50%: you keep all 0.24 BTC = € 10,000. Provider: € 0.

Swap **10,000 SATEUR → SATUSD** at 1.08: gross US$ 10,800, AMM fee
US$ 5.40, net **US$ 10,794.60**. Swap **10,000 SATEUR → SATBRL**
direct at 5.832: gross R$ 58,320, fee R$ 29.16, net **R$ 58,290.84**.

Cost comparison, **US$ 10,000 → BRL**: bank (2% spread + 3.5% IOF)
costs US$ 550 and nets R$ 51,030. SFD AMM costs US$ 5 and nets
R$ 53,973 — **US$ 545 saved**. Rates illustrative; bank spreads vary.
The point is the order of magnitude.

## Advantages, in short

24/7/365 trading · atomic settlement, no Herstatt risk · no bank spread
· no IOF levied on the on-chain swap itself · direct crosses without a
dollar leg · any fiat on the same rules, including emerging-market
currencies (29% of global turnover, worst served by banks) ·
self-custody, no de-banking · micro-FX viable (a US$ 50 remittance pays
0.05%, not a US$ 25 wire fee) · programmable (payroll, DCA, treasury
rules in code) · forwards for exporters/importers (Phase 4) ·
transparent backing, verifiable on Bitcoin L1 in real time.

One honest caveat, repeated in the paper: swapping tokens on-chain does
not remove tax or reporting duties where you live. When you convert
SATX to fiat in a bank, that jurisdiction's taxes may apply. This is
not tax advice.

## Honest limits

SFD is **trust-minimized, not 100% trustless**. That claim would be
false for any fiat peg, because the fiat price is external data. The
residual trust is 5-of-7 oracle collusion and a critical bug in the
DLC, ZK rollup, or BitVM2 code. There is also no live deployment, no
audit, and no guarantee the numbers hold in production. Supply is
phased in immutable per-currency caps — US$ 100k, then US$ 1M, then
US$ 10M equivalent — only after audits and clean operating history.
See [WHITEPAPER.md](WHITEPAPER.md) §9–§10 and [RISKS.md](RISKS.md).

## Run the simulation

The vault math, cross swaps, cost comparison, forward hedge, and fees
in the whitepaper (§3.3, §4.2, §4.4, §6, §7) are verified by
`simulate.py`. No network calls, no real funds.

```bash
python3 simulate.py
```

It prints the SATEUR settlement table, the three AMM swaps, the
mint/redeem swap (net US$ 10,778.41), the US$ 545 bank-vs-SFD
comparison, the € 100,000 forward hedge (R$ 583,200 guaranteed), and
the € 44.66 fee total — all matching the whitepaper.

## Repository

| File | What it is |
|---|---|
| [MANIFESTO.md](MANIFESTO.md) | Why this exists, in plain language |
| [MANIFESTO.pt-BR.md](MANIFESTO.pt-BR.md) | Manifesto, Portuguese |
| [WHITEPAPER.md](WHITEPAPER.md) | Full design, American English |
| [WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md) | Full design, Portuguese |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Vaults, oracle, rollup, DEX |
| [RISKS.md](RISKS.md) | Full risk register |
| [ROADMAP.md](ROADMAP.md) | Phases 0–5 and hard gates |
| [DECISIONS.md](DECISIONS.md) | Decision record: rollup, BULL2, oracle lag, WP6 milestone, roll fee, oracle transport, pool parameters (A = 25, 50 bp vol-scaled range, 80/20/0 fee split, 50/50 genesis reserve split) |
| [README.md](README.md) | This file |
| [README.pt-BR.md](README.pt-BR.md) | This file, Portuguese |
| [simulate.py](simulate.py) | Multi-currency simulation (verified) |
| [PHASE1_PLAN.md](PHASE1_PLAN.md) | Phase 1 plan: Signet DLC prototype (SATUSD + SATEUR, single oracle, manual roll) |
| [prototype/WP1_ENVIRONMENT.md](prototype/WP1_ENVIRONMENT.md) | WP1 environment state (Signet node, wallets, faucet) |
| [prototype/sfd-vault/](prototype/sfd-vault/) | WP2/WP5 vault crate: terms, 301-CET grid, MuSig2 keys, adaptor signatures, CET builder, funding PSBT builder, timelocked refund transaction, whole-grid CET pre-signing under per-outcome oracle points, received-set verification with no secrets, CET completion to a broadcast-ready tx, WP6 roll builder/signer with exact top-up and withdrawal arithmetic, received-roll verification with no secrets, received funding-PSBT verification with no secrets, two-party setup co-signing sessions (each party signs with only its own secret; secret-free aggregation), setup wire/storage encoding (vault/role-bound nonce and partial messages; persisted pre-signed set re-verified on load), final funding-transaction verification with no secrets (agreed tx re-derived, every P2WPKH/P2TR witness verified under a full-commitment sighash before broadcast), completed-CET verification with no secrets (agreed CET re-derived for the attested step, witness verified under the tweaked aggregate key before broadcast), completed-refund verification with no secrets (agreed timelocked refund re-derived, witness verified before broadcast — the stored exit is gated), funding-pair gates (both vaults funded from the same wallets: no UTXO spent by both legs, no chained leg, checked at the PSBT and finalized stages), setup-pair gate (both pre-signed setups judged together: one oracle, a fresh oracle nonce per vault — a shared nonce would recover the oracle key at settlement — and distinct funding outpoints, checked before either funding broadcast), terms self-consistency (every builder, signer, and gate re-derives collateral, maturity, and vault id from the defining fields — hand-edited terms can no longer inflate the collateral the HP keeps at settlement), pubnonce-pair gate (all four round-1 MuSig2 nonce sets judged together before either session signs — one secret nonce signing both vaults would leak that party's secret key), WP5 pair-identity gate (every pair gate requires one SATUSD and one SATEUR vault naming the same user and HP keys — two dollar vaults, or a leg naming a stranger HP, can no longer pass as the WP5 pair), roll-pair gate (both WP6 rolls judged together before either broadcast: no top-up UTXO or CET payout spent by both legs, no leg chained on its sibling — one shared top-up can no longer strand the other vault unrolled), completed-pair gates (both completed CETs and both completed refunds judged together before either broadcast: no funding outpoint spent by both legs, no leg chained on its sibling — one shared outpoint can no longer leave the other vault locked while the pair looks exited), funding+setup pair gates (funding transactions and pre-signed exits judged together: each setup must spend output 0 of its own leg's funding transaction — a grid pre-signed against the sibling vault's funding output can no longer lock the collateral with no protocol exit, checked at the PSBT and finalized stages), completed-CET+roll pair gate (settlement and rolls judged together: each roll must spend its own leg's completed CET — same vault, step, CET fee, exact txid — so rolls naming each other's CET can no longer fail at consensus after settlement with the pair unrolled), signed-roll+reopened-setup pair gate (rolls and the reopened vaults' pre-signed exits judged together: each reopened setup must spend output 0 of its own leg's roll transaction — a reopened grid pre-signed against the sibling roll's output can no longer lock the rolled collateral with no protocol exit), cross-generation oracle-nonce freshness gate (a reopened vault re-announcing the settled generation's oracle nonce can no longer recover the oracle key at its own settlement — every earlier generation's nonce points are refused), cross-generation party-pubnonce freshness gate (a settled generation's round-1 MuSig2 nonce set replayed into the reopened setup can no longer leak that party's secret key — every earlier generation's round-1 nonces are refused before either reopened session signs), fresh-pair oracle-nonce freshness gates (a brand-new pair opened after the previous one settled without rolling can no longer re-announce the settled vault's oracle nonce and recover the oracle key at settlement — every earlier generation's nonce points are refused at setup, PSBT, and pre-broadcast stages), refund-locktime maturity gate (the refund locktime must be a Unix timestamp strictly after maturity — an early or already-passed height locktime can no longer make the refund broadcastable from funding and let the losing party unwind at par), backdated-reopened-vault gate (a roll can no longer reopen the vault before the settled vault existed — or, inside the +-30% band, before maturity — so a reopened refund locktime decades in the past can no longer make the refund broadcastable the moment the roll confirms), refund-locktime ceiling gate (the refund locktime must also sit within one vault cycle after maturity — a locktime years out can no longer lock both collaterals far past the refund timeout if the oracle goes silent) (111 Rust #[test] functions counted in source, 2026-12-17; 97 on 2026-12-14) |
| [prototype/oracle/](prototype/oracle/) | WP3 single-oracle attestation: BTC/USD 1-hour TWAP + EUR/USD (ECB + live feeds), derived BTC/EUR, 0.5% cross halt, DLC announcement + per-outcome attestation reveal with one-reveal-per-nonce registry, bounded redirect-refusing feed reads pinned to the venue asked, attestation recovery from the burn record after a lost output, exclusive key/evidence writes (39 tests, first live round 2026-12-11) |
| [prototype/cli.py](prototype/cli.py) | WP4 lifecycle driver + hash-chained ledger + read-only chain view: pin-oracle/mint/status/chain-status/settle/roll/cross-check, attested mint + fee accounting, dry-run only until faucet coins fund WP5 (32 tests, 2026-12-12) |
| [prototype/README.md](prototype/README.md) | Prototype status and numbers |
| [scripts/check_signet_env.py](scripts/check_signet_env.py) | WP1 environment check (`--self-test` included) |
| [LICENSE](LICENSE) | MIT |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to contribute |
| [SECURITY.md](SECURITY.md) | How to report vulnerabilities |

## Decisions

- **Name / tickers:** confirmed — Satoshi Forex DEX (SFD); tokens SATX; SATUSD replaces SATD.
- **Rollup:** decided 2026-12-15 by technical delegation (reversible by the owner) — Citrea as the Phase 2 target, Alpen Strata as fallback, custom BitVM2 rejected; see [DECISIONS.md](DECISIONS.md).
- **BULL2:** decided 2026-12-15 — tradable token, one per currency, starting at the Phase 2 rollup deployment; Phase 1 stays accounting-only.
- **Oracle lag:** decided 2026-12-15 — 15-minute TWAP when the 1-hour move exceeds 20%, circuit breaker read hour-over-hour; Phase 1 keeps the plain 1-hour TWAP.
- **Launch order:** SATUSD + SATEUR first, SATBRL second (proposed). SATBRL design complete Dec 2026 (WHITEPAPER.md §3.5: PTAX settlement fix, vault math, cost proof at USD/BRL 5.68). SATJPY design complete Dec 2026 (WHITEPAPER.md §3.6: WMR 4pm London fix settlement, vault math, cost proof at USD/JPY 160.65) — the honest stress test, since the bank is cheapest there. SATGBP design complete Dec 2026 (WHITEPAPER.md §3.7: Bank of England daily spot rate settlement, vault math at BTC/GBP 36,538.46 on the live BTC level of US$ 47,500, cost proof at GBP/USD 1.30) — the first section priced at live BTC, not the US$ 90,000 design base. SATCHF design complete Dec 2026 (WHITEPAPER.md §3.8: SNB 11am rates settlement from Bloomberg BFIX, vault math at BTC/CHF 40,660 on the live BTC level of US$ 47,500, cost proof at USD/CHF 0.856) — the currency that once moved ~30% in a day (15 January 2015 floor removal), the honest stress test of the ±30% roll band. SATAUD design complete Dec 2026 (WHITEPAPER.md §3.9: RBA daily exchange rates settlement (4pm Sydney, table F11.1), vault math at BTC/AUD 72,232.36 on the live BTC level of US$ 47,500, cost proof at AUD/USD 0.6576) — the first section priced at the bottom of its own 30-day range, falling 5% in a month while the RBA held its cash rate at an 18-year high of 4.85%. SATCAD design complete Dec 2026 (WHITEPAPER.md §3.10: Bank of Canada daily exchange rate settlement (daily average, truncated mean of LSEG quotes 8:00–16:00 ET, published by 16:30 ET), vault math at BTC/CAD 67,716.00 on the live BTC level of US$ 47,500, cost proof at USD/CAD 1.4256, saving +C$ 477.87 ≈ US$ 335.21, the third-largest in the paper) — the first section settled on a daily average rather than a point-in-time fix, and the calmest month in the paper (30-day range −1.06% to +0.90%). SATNZD design complete December 2026 (WHITEPAPER.md §3.11: Reserve Bank of New Zealand B1 table settlement (WM/LSEG 2pm fix, published ~3pm NZ time), vault math at BTC/NZD 87,946.68 on the live BTC level of US$ 47,500, cost proof at NZD/USD 0.5401 (bank NZ$ 18,200.33 vs AMM NZ$ 18,505.83 — saving +NZ$ 305.50, about US$ 165.00, the seventh-largest in the paper) — the first section priced at its own 52-week low, 0.74% above the year's low, and the last of the G10 set designed before SEK and NOK. SATSEK design complete December 2026 (WHITEPAPER.md §3.12: Riksbank/ECB rate settlement (ECB daily concertation ~14:10 CET, published by the Riksbank at 16:15), vault math at BTC/SEK 491,881.50 on the live BTC level of US$ 47,500, cost proof at USD/SEK 10.3554 (bank kr 102,664.00 vs AMM kr 103,502.22 — saving +kr 838.22, about US$ 80.95, the eighth-largest in the paper) — the first section settled on a rate its own central bank does not produce, and the widest 30-day range in the paper at the time (−5.73% to +0.80%). SATNOK design complete December 2026 (WHITEPAPER.md §3.13: Norges Bank rate settlement (daily middle rates based on market rates around 14:15 CET, published ~16:00 CET — the USD figure itself derived from the ECB concertation, EUR/NOK / EUR/USD), vault math at BTC/NOK 468,407.00 on the live BTC level of US$ 47,500, cost proof at USD/NOK 9.8612 (bank kr 98,340.00 vs AMM kr 98,562.69 — saving +kr 222.69, about US$ 22.58, the smallest in the paper) — the first section where the bank beats the best fintech route (DNB's 0.28% margin is thinner than Wise's 0.39% fee), and the last of the G10 set: all ten G10 currencies are now designed. SATMXN design complete December 2026 (WHITEPAPER.md §3.14: Banxico FIX settlement (average of wholesale quotes for settlement in 48 hours — the FIX determined 9 December is 19.7590 but settles obligations on 11 December, the slowest fix in the paper), vault math at BTC/MXN 974,951.15 on the 9 December BTC close of US$ 49,342.13, cost proof at USD/MXN 19.7590 (bank Mex$ 189,100.00 vs AMM Mex$ 197,491.21 — saving +Mex$ 8,391.21, about US$ 424.68, the second-largest in the paper) — the first section priced at the day's close, and the widest 30-day range in the paper (−6.78% to +0.47%). Independent cross-check December 2026 (`scripts/audit_currency_math.py`, Decimal, no shared code with `simulate.py`): 167 checks across §§3.5–3.14, 0 failures.
- **AMM design:** decided by the project lead 2026-12-07 — hybrid: oracle-re-centred concentrated liquidity as primary, Curve-style stableswap as fallback, mint/redeem as backstop (shoot-out in WHITEPAPER.md §4.5).

## Disclaimer

This is a design document, not an investment offer and not financial,
legal, or tax advice. SATX tokens do not exist as deployed tokens. The
design has not been audited. Numbers are simulations on stated
assumptions, including illustrative FX rates (EUR/USD 1.08, USD/BRL
5.40) that are not live quotes — not guarantees. Never send funds to
any address claiming to be SATX.
