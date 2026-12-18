# Contributing to Satoshi Forex DEX (SFD)

Thank you for your interest. SFD is a design-stage project: there is no
deployed token, no mainnet, and no real funds involved. Contributions at
this stage are about making the design correct, honest, and verifiable.

## What is most useful now

- **Check the math.** Reproduce the DLC payout, cross-rate, swap, cost
  comparison, forward, and fee numbers in `WHITEPAPER.md` (§3.3, §4.2,
  §4.4, §6, §7) and report any mismatch. Run `python3 simulate.py`
  first — every number in the paper must come out of that script.
- **Challenge the trust assumptions.** The oracle design (§5) — one
  BTC/USD feed corrupting every currency at once — and the rollup /
  BitVM2 bridge are the weakest points. Concrete attacks or better
  constructions are welcome.
- **Challenge the AMM design.** Oracle-re-centred concentrated
  liquidity vs stableswap-style stableswap: build the simulation shoot-out
  the whitepaper calls for in §12.
- **Add a currency.** A new SATX is a price feed and a parameter set,
  not a new trusted system — but it needs its oracle diversity review:
  which exchanges quote BTC/X directly, which central-bank reference
  covers USD/X, and what the local FX costs are today.
- **Improve the simulation.** Extend `simulate.py` with new price paths
  (gap crashes, oracle delays, HP liquidity droughts, thin-pool
  slippage), as long as every new number is reproducible from the
  script output.
- **Fix the docs.** Typos, unclear explanations, and translation drift
  between the English and Portuguese versions.

## How to contribute

1. Open an issue first for anything larger than a typo, describing the
   problem and the proposed change.
2. Fork the repo, make your change on a branch, and open a pull request
   against `main`.
3. Keep the public docs in American English. If you change the English
   whitepaper, README, or manifesto, update the Portuguese version in
   the same pull request.
4. Do not change numbers, parameters, or payout logic without showing
   the recomputed simulation output that supports the change.

## Running the simulation

No dependencies beyond Python 3. No network calls, no real funds.

```bash
python3 simulate.py
```

Expected output: the SATEUR settlement table, the three AMM swaps
(10,794.60 USD / 53,973.00 BRL / 58,290.84 BRL), the mint/redeem swap
(10,778.41 USD), the US$ 545 bank-vs-SFD comparison, the € 100,000
forward hedge (R$ 583,200), and the € 44.66 fee total — all matching
the whitepaper. If your change alters any printed number, say so
explicitly in the pull request and explain why.

## Ground rules

- **No real funds, ever, at this stage.** Do not send BTC or any other
  asset to any address claiming to be SATX. Do not ask others to.
- **No promises.** Do not claim SFD is live, audited, trustless, or
  guaranteed to hold its peg. It is trust-minimized by design, with the
  residual risks stated in `WHITEPAPER.md` §9 and `RISKS.md`.
- **No financial, legal, or tax advice** in issues or pull requests.
  In particular, do not present on-chain swaps as a way to remove tax
  obligations.
- Be direct and specific. A short, checked correction beats a long,
  unverified proposal.

## Code of conduct

Be respectful and assume good faith. Disagreement about the design is
expected — keep it about the math and the trust model, with numbers
attached.
