# Security Policy

## Status: design stage, not audited

Satoshi Forex DEX (SFD) is a **design document and a simulation**. There is
no deployed token, no mainnet contract, no testnet holding real value,
and no audit has been performed. Do not treat any part of this repo as
production-ready code, and do not send funds to any address claiming to
be SATX.

## How to report a vulnerability

If you find a flaw in the design (DLC payout math, cross-rate formula,
oracle threshold, rollover logic, insurance fund, peg arbitrage, AMM
re-centring, forward settlement) or in `simulate.py`:

- **Do not open a public issue** for anything that could be exploited if this design is ever deployed.
- Open a **private security advisory** on GitHub (Security tab → Report a vulnerability) with:
  1. A description of the flaw and which section of `WHITEPAPER.md` it affects.
  2. A concrete numeric example (entry price, settlement price, amounts, currency pair) showing the loss or the broken invariant.
  3. Your proposed fix, if you have one.
- If private advisories are not available on the repo, open an issue titled "Security: private report requested" with no exploit details, and a maintainer will contact you to receive the details privately.

We will acknowledge receipt, assess the report, and publish a fix and a public note once it is understood. There is no bug bounty program at this stage.

## What is in scope

- The DLC vault payout and rollover formulas (`WHITEPAPER.md` §3, Appendix A).
- The cross-rate formula and the two swap paths (§4).
- The oracle threshold, FX-cross construction, and circuit-breaker design (§5).
- The mint / redeem / peg arbitrage logic (§4, §7).
- The per-currency insurance funds and phased supply caps (§7, §8, §10).
- The forward contract design (§4.4).
- `simulate.py` — any case where its output does not match the whitepaper.

## Out of scope

- Any address, website, token, or social media account claiming to be SATX. Those are scams: SATX does not exist as a token. Report them to the platform where they appear.
- Third-party projects mentioned for comparison (a permissioned stablecoin FX platform, a synthetic-asset protocol, the stableswap design, a stablecoin AMM). Report issues to their own maintainers.

## Deployment safeguards (planned, not yet implemented)

Before any real BTC is involved, the roadmap requires: a DLC prototype on Signet with no real value, a threshold-oracle testnet, two independent audits plus formal verification of the payout and cross-rate formulas, and phased per-currency supply caps in immutable code (US$ 100k → US$ 1M → US$ 10M equivalent), with scaling paused after any insurance-fund draw until a public post-mortem. See `WHITEPAPER.md` §10 and `ROADMAP.md`.
