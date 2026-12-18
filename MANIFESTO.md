# The Satoshi Forex DEX Manifesto

**Money is a language. No government, bank, or broker should own the dictionary.**

*Version 0.1 — 7 December 2026 — American English. Portuguese version: [MANIFESTO.pt-BR.md](MANIFESTO.pt-BR.md).*

---

## 1. Every fiat can be free money

The Satoshi Dollar proved one thing: a dollar does not need a bank to exist.
Bitcoin can carry it — locked in a contract on Bitcoin itself, released only
by a public price, with no custodian holding the keys.

If that is true for the dollar, it is true for **every fiat currency**.

The euro. The real. The yen. The pound. The rand. The peso. The rupee.
Any currency people actually use to live, work, trade, and save can exist
as a bitcoin-backed token — **SATX, where X is the currency**:
SATUSD, SATEUR, SATBRL, SATJPY, SATGBP, SATCHF, SATCNY, SATMXN, SATZAR,
and any other, on the same rules, the same collateral, the same code.

No new trust is invented per currency. The vault is the same. The math is
the same. Only the price feed changes.

## 2. The largest market on Earth is closed to most of humanity

Foreign exchange moves **US$ 9.6 trillion per day** (BIS Triennial Survey,
April 2025) — about **US$ 3.5 quadrillion per year**, roughly 30 times world
GDP. It is the largest financial market ever built.

And yet, for an ordinary person, it is:

- **Closed on weekends.** It shuts on Friday evening and reopens Sunday
  night. Prices gap. Spreads widen. A war, an election, or a crisis does not
  wait for Monday.
- **Closed to the small.** A bank gives a corporation a 0.1% spread and a
  worker a 3% spread for the same trade, plus fees, plus a 3.5% IOF on
  foreign purchases in Brazil (Decree 12,499/2025), plus wire fees, plus
  1–5 days of waiting.
- **Closed without a bank.** No account, no trade. No permission, no
  hedge. A freelancer in Goiânia, an exporter in Nairobi, a family
  receiving remittances in Manila — all of them pay the toll or stay out.
- **Settled on trust.** A trade agreed today settles in two days, through
  correspondent banks, with Herstatt risk: one side pays, the other may
  never deliver.

A market this large should not be a private club with opening hours.

## 3. What we build instead: a Forex DEX on Bitcoin

**Satoshi Forex DEX (SFD)** is a foreign-exchange market that never closes,
has no broker in the middle, and settles in seconds:

1. **Any fiat, one collateral.** Every SATX token is 1 unit of currency X,
   backed by bitcoin locked in a DLC vault on Bitcoin L1. Mint SATEUR,
   mint SATBRL, mint SATJPY — same vault, same 2-of-2 Taproot lock,
   same 5-of-7 oracle.
2. **Swap directly, in one step.** SATEUR → SATUSD → SATBRL, or SATEUR →
   SATBRL directly, at the oracle cross rate. No forced detour through
   the dollar, no double spread.
3. **24/7/365.** Bitcoin does not close. The rollup does not close.
   Saturday at 3 a.m. is a trading hour.
4. **Atomic settlement.** Both sides of a swap complete in the same
   transaction, or neither does. There is no two-day window in which a
   counterparty can fail.
5. **Self-custody.** Your SATX is in your wallet. No bank can freeze it,
   no broker can halt your account, no state can de-bank you at the
   protocol level. Redemption is always in bitcoin, never in a bank
   promise.
6. **No spread extracted by an intermediary.** The protocol charges a
   0.05% swap fee and a 0.10% mint/redeem fee. There is no bank spread,
   no weekend widening, and no IOF levied on the on-chain swap itself.
   What your own jurisdiction taxes when you convert to fiat in a bank
   is a matter between you and your tax law — the protocol does not
   collect it, and this manifesto is not tax advice.
7. **Programmable.** A forward contract is code: lock today's EUR/BRL
   rate for 90 days, settle automatically. A salary can be paid in the
   currency the worker lives in. A remittance can be a single swap, not
   a chain of correspondents.

## 4. Principles

1. **Bitcoin is the settlement asset, not a wrapped copy.** BTC never
   leaves Bitcoin L1. No wBTC, no bridge federation, no custodian.
2. **One rule for every currency.** A real is not a second-class dollar.
   SATBRL gets the same vault, the same oracle threshold, the same
   insurance fund, the same redemption guarantee as SATUSD.
3. **No governance can change the peg.** Parameters are fixed at
   deployment. No vote can print unbacked SATX, freeze redemptions, or
   bail out a bad vault.
4. **Redemption never closes.** Mint can pause if hedge liquidity dries
   up. Redeem stays open. A token you cannot redeem is not money.
5. **Failure is transparent.** If an insurance fund is exhausted in a gap
   crash, the haircut is pro-rata, public, and stated in advance. No
   hidden bailout, no promise beyond the math.
6. **Small trades count.** A US$ 50 remittance and a US$ 5 million hedge
   pay the same percentage fee. The market is not priced for size.
7. **Open to build on.** The paper, the simulation, and the code are
   public. Anyone can check the math, run the simulation, and propose a
   better oracle, a better rollup, a better fee.
8. **We do not pretend to be trustless.** A fiat price is external data.
   The oracle set is the residual trust, minimized to 5-of-7 independent
   signers and stated plainly. Anyone who claims a fiat peg with zero
   trust is selling something.

## 5. Why now

Three facts converged:

- **Bitcoin finally has the primitives.** Taproot DLCs, FROST threshold
  signatures, ZK rollups anchored to Bitcoin, and BitVM2 forced exits
  did not exist together five years ago. They do now.
- **The FX market keeps growing and keeps excluding.** Turnover rose 28%
  in three years (US$ 7.5 trillion in 2022 → US$ 9.6 trillion in 2025),
  emerging-market currencies hit a record 29% share — and retail spreads
  and weekend closures did not improve at all.
- **The alternatives are permissioned.** A fiat-stablecoin issuer's FX platform (2026) puts
  FX on-chain, but for approved institutions, on a company chain, with
  fiat-reserve stablecoins that an issuer can freeze. A synthetic-asset protocol proved
  on-chain forex works, but on volatile crypto collateral with a debt
  pool. Neither is bitcoin-backed, permissionless, and self-custodied
  at once. That gap is the project.

## 6. What this is not

- **Not a bank.** There is no account, no deposit, no fiat reserve.
- **Not a promise to evade law.** Holding and swapping tokens on-chain
  does not erase tax or reporting duties where you live. We build a
  neutral market; how you use it under your law is your responsibility.
- **Not live.** There is no deployed token, no mainnet, no audit yet.
  This repo is a manifesto, a paper, and a simulation. Do not send funds
  to any address claiming to be SATX.
- **Not a get-rich token.** There is no SFD governance token to
  speculate on. The value is the market working, not a token pumping.

## 7. The invitation

If you are a developer, check the math in `WHITEPAPER.md` and break it.
If you are an exporter, an importer, a freelancer, or a family that lives
across two currencies, tell us which pair you need first and what the
bank charges you today. If you are an oracle operator, a hedge provider,
or a rollup builder, the design needs you — the vault is only as strong
as its signers and its liquidity.

The dollar was the proof. Every other currency is the point.

**Every fiat, backed by bitcoin. Every pair, tradable at 3 a.m. on a
Sunday. Every holder, their own bank.**

— *ScorpionCodeBr, 7 December 2026*
