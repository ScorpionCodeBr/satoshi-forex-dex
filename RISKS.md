# Satoshi Forex DEX — Risks

Read this before anything else in the repo. SFD is a design, not a
deployed system. Nothing here is a promise that a peg will hold.

## Risk register

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| R1 | 5-of-7 oracle collusion on BTC/USD | Low | Critical — corrupts every SATX vault at once | Independent oracles, public keys/feeds, 6-of-7 in stress, dispute pause; strongest diversity requirement on this set |
| R2 | Oracle collusion/error on one FX cross (e.g. USD/BRL) | Low–medium | High for that currency only | Central-bank reference + 2 commercial feeds, 0.5% outlier rejection; corrupts only that currency |
| R3 | Flash crash >50% in <1h, before roll | Low | High | ±30% early roll, 1h TWAP, 5% per-currency insurance fund, pro-rata haircut as last resort |
| R4 | HP liquidity dries up for one currency | Medium | Medium — mint pauses for that currency | Funding rises on the decided curve to a 12% APY hard cap at 100% bonded-HP utilisation (3% to 80%), then mint pauses — quantity adjusts, not price; redeem stays open; other currencies unaffected. 12%, not the superseded 8%, is the holder's worst case |
| R5 | Thin AMM pool for an exotic pair; large swap moves price | Medium at launch | Medium | Mint/redeem path always available as backstop; pools launch in liquidity order, not all at once; router quotes the path before confirming |
| R6 | DLC / Taproot implementation bug | Medium | Critical | Rust DLC library, 2 independent audits, formal verification of payout math, bug bounty, phased caps |
| R7 | ZK rollup / BitVM2 bug or sequencer censorship | Medium | High | Forced exit to L1 in 7 days; rollup holds no BTC; DLC still needs oracle signature |
| R8 | SATX depegs on secondary markets if redeem is slow | Low | Medium | Redeem is on-chain and permissionless; mint/redeem arbitrage bounds pool prices; redeem fee only 0.10% |
| R9 | A currency's government restricts its FX market / off-ramps | Medium for some currencies | Medium — local fiat access, not protocol | Protocol cannot be switched off per currency by a government, but local off-ramps can be. Users face local law; the protocol does not promise fiat access in that jurisdiction |
| R10 | Regulatory action against the protocol, oracle operators, or HPs | Uncertain | High | No fiat, no bank, no issuer holding user funds; legal review per jurisdiction before any public launch. This is not legal advice |
| R11 | Tax / reporting: user assumes on-chain swaps remove tax duties | Medium (misunderstanding) | Medium for the user | Stated everywhere in the docs: swapping SATX on-chain does not remove tax or reporting obligations where you live. When you convert to fiat in a bank, that jurisdiction's taxes may apply. This is not tax advice |
| R12 | Forward counterparty (HP) cannot perform at maturity | Low | Medium | Both sides fully collateralized at inception; no margin calls; payout bounded by DLC range, with rolls |
| R13 | Stablecoin-peg contagion: a fiat-reserve stablecoin used as a pool pair breaks | Low–medium | Medium for that pool | Pools are SATX/SATY only at launch; no fiat-reserve stablecoin is a core pair. Any future pool with an external stablecoin needs its own risk review |
| R14 | User error: wrong currency, wrong amount, lost keys | Medium | High for that user | Clear tickers (SATX = ISO code), quote-before-confirm on every swap, self-custody education. There is no support desk to reverse a transaction |

## What is NOT a risk mitigation

- "The code is immutable" does not mean "the code is correct."
  Immutability makes a bug permanent. That is why caps are phased and
  audits come before real BTC.
- "Decentralized" does not mean "no trust." The oracle set is trust,
  minimized and stated, not eliminated.
- "Backed by bitcoin" does not mean "worth 1 unit of X in all states
  of the world." It means: worth 1 unit of X inside the DLC range,
  while the oracle set is honest, the code is correct, and the
  insurance fund covers gap moves. Outside those conditions, the
  haircut rule in WHITEPAPER.md §7 applies.

## If something goes wrong

1. Mint pauses for the affected currency; redeem stays open.
2. Public post-mortem before any scaling resumes for that currency.
3. Insurance fund pays first; any remaining shortfall is pro-rata
   among holders of that currency only, at redemption.
4. No bailout, no new token printed to cover a loss, no governance
   vote to change the rules after the fact.

## Reporting

See SECURITY.md for how to report a vulnerability. Do not send funds
to any address claiming to be SATX. There is no deployed token.
