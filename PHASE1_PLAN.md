# Phase 1 Implementation Plan — DLC Prototype on Signet (SFD)

## 0. Purpose

Build the first SFD vaults that actually run: one SATUSD vault and one
SATEUR vault on Bitcoin Signet, attested by a single oracle, rolled by
hand. Phase 0 proved the arithmetic on paper and in simulation
(`simulate.py`, 149 asserts, exit 0). Phase 1 proves the same
arithmetic on Bitcoin testnet, with real DLC transactions, a real
oracle signature, and a real manual roll — still with no real value
anywhere.

This plan is a working document. It makes no claim the prototype has
run. Every number in it is either quoted from `WHITEPAPER.md` /
`simulate.py` (both verified) or marked as a target to be measured.

## 1. What Phase 1 proves

1. **The payout math (§3.3) reproduces on Signet.** Every row of the
   SATEUR worked example — and the same rows for SATUSD — settles on
   chain with the payouts `simulate.py` predicts, within 1 satoshi.
2. **The cross rate is arithmetic, not a market (§3.4).** The
   SATEUR/SATUSD rate implied by the two vaults equals the oracle's
   EUR/USD within the 0.5% outlier threshold of §5. No pool is needed
   to make the cross true.
3. **The manual roll works, including the HP top-up.** At the −30%
   early-roll trigger (or at 7 days, whichever comes first) the old
   vault closes, a new vault opens at the new price, and the HP funds
   the difference out of pocket: 0.00102857 BTC on the prototype
   SATEUR vault.
4. **A single oracle can attest both legs.** One oracle publishes
   BTC/USD and EUR/USD; the DLC settles on the attestation. This is
   the prototype simplification of the 5-of-7 FROST oracle of Phase 2
   — it is not the production design, and the plan says so wherever
   it matters.
5. **The funding path is real.** The prototype is funded from a
   public Signet faucet, which bounds how big it can be and forces
   the scale decision in WP2.

## 2. Scope

**In scope:**

- 1 SATUSD vault + 1 SATEUR vault, single-oracle DLC, manual roll.
- Prototype scale: mint US$ 100 SATUSD and €100 SATEUR at the design
  rates (BTC/USD 90,000, EUR/USD 1.08, BTC/EUR 83,333.33). All
  prototype numbers are verified in `simulate.py` (prototype section,
  PHASE1_PLAN.md WP2).
- Oracle: one operator key, publishing BTC/USD and EUR/USD on a
  1-hour TWAP for settlement/roll.
- CLI driver + local JSON ledger recording every vault state.
- Runbook covering the whole lifecycle, so a second operator can
  repeat the run.

**Out of scope (later phases or the project owner's gates — not decided here):**

- AMM pool (Phase 2, first pool SATEUR/SATUSD, hybrid design already
  decided by the project owner 2026-12-07).
- Threshold oracle / FROST 5-of-7 (Phase 2).
- Auto-roll (Phase 2).
- SATBRL or any further currency (Phase 2 for SATBRL; width is frozen
  by the 2026-12-09 bottleneck plan — no new currency design in this
  loop).
- Rollup choice, BULL2 (tradable vs internal accounting), launch
  order of currencies — the project owner's decisions, untouched by this plan.
- Forwards (§4.4, Phase 4), audits, mainnet (Phase 3).

## 3. Prerequisites and tooling

The Signet environment is shared with the SATD and Satoshi Mirror
prototypes. Status at the time of writing (2026-12-10, recorded in
`prototype/WP1_ENVIRONMENT.md`):

| Item | State |
|---|---|
| `python3` 3.12.3, `bitcoind`/`bitcoin-cli` v32.1.0, `cargo`/`rustc` 1.100.1 | Present (check: `python3 scripts/check_signet_env.py` — green, including with a clean `PATH`) |
| Local node (`bitcoind -daemon`, Signet) | Running, stuck at block 0 — P2P egress (port 38333) is blocked on this VM. The node works as a wallet and offline signer; chain view comes from a public API. |
| Public APIs | `blockstream.info` and `mempool.space` Signet APIs both answer (tip 334559 at the check); mempool.space timed out twice the same morning — treat it as flaky, keep both endpoints. |
| Wallets `sfd-user`, `sfd-hp` | Created, loaded, unfunded (0.00000000 BTC). Addresses in `prototype/WP1_ENVIRONMENT.md`. |
| Faucet coins | **Not yet received — the immediate blocker.** Needs a browser (Turnstile captcha). See WP1. |
| DLC library | Evaluated 2026-12-10 (shared with the SATD run — same toolchain, same Taproot spec shape): `rust-dlc` 0.8 does not build end to end here (`dlc-manager` fails on rustc 1.100.1 via `lightning` 0.0.125) and its CET machinery is ECDSA, not the spec's Schnorr. No library choice made; the Schnorr adaptor prototype is done 2026-12-10 (`sfd-vault/src/adaptor.rs`, 7 tests — see WP2). See `~/workspace/satoshi-dollar/prototype/RUST_DLC_EVALUATION.md`. |

Install record and P2P-egress evidence:
`~/workspace/satoshi-dollar/prototype/SIGNET_ENV_SETUP.md`.

## 4. Repository layout

```
satoshi-forex/
  WHITEPAPER.md / WHITEPAPER.pt-BR.md   # spec (Phase 0, done)
  ROADMAP.md                             # Phases 0–5 (Phase 1 = this plan)
  PHASE1_PLAN.md / PHASE1_PLAN.pt-BR.md  # this plan
  simulate.py                            # all numbers, incl. prototype section
  scripts/
    audit_currency_math.py               # independent Decimal cross-check (§§3.5–3.14)
    check_signet_env.py                  # WP1 environment check (+ --self-test)
  prototype/
    WP1_ENVIRONMENT.md                   # WP1 state record
    Cargo.toml                           # Rust workspace (WP2)
    sfd-vault/                           # WP2: vault terms, CET grid, MuSig2 keys, adaptor signatures (built, 22 tests)
      src/terms.rs cet.rs keys.rs adaptor.rs lib.rs
    README.md                            # prototype status + numbers
    oracle/                              # WP3: attestation service (to be built)
    cli.py                               # WP4: lifecycle driver (to be built)
    ledger/                              # WP4: local JSON ledger (to be built)
    runbook.md                           # WP7: operator runbook (to be built)
```

## 5. Work packages

### WP1 — Signet environment

**Status: tools green, node up, wallets created, faucet pending.**

1. Run `bitcoind` in Signet mode (done — running, block 0, 0 peers)
   or connect to a public Signet RPC (fallback in use for chain view).
2. Generate fresh user and hedge-provider testnet keys, locally
   (done — wallets `sfd-user` / `sfd-hp`, addresses in
   `prototype/WP1_ENVIRONMENT.md`). Fresh testnet keys, never reused
   on mainnet, never holding real value. Record only public keys and
   addresses — never a private key, seed phrase, or wallet file.
3. Fund both wallets from the Signet faucet (OPEN — needs a browser).
   `signetfaucet.com` gives 1,000–10,000 sats per request (web form +
   Turnstile captcha, no usable CLI API); alternatives
   `alt.signetfaucet.com`, `signetfaucet.bublina.eu.org`, and the
   Babylon Discord faucet (0.00102 sBTC per address). Funding need
   per wallet: **0.00241111 BTC** (0.00231111 BTC collateral + 0.0001
   BTC fee budget) — about 25 requests per wallet at 10,000 sats, or
   3 Babylon requests per wallet (verified in `simulate.py`).
   Accumulate over several days if the per-request cap binds.
4. Send a test transaction between the two wallets and confirm it
   (OPEN — needs coins first; broadcast via the public API if the
   local node is still unsynced).

**Fallback scale:** if funding stalls, drop the prototype to US$ 10 /
€10 (0.00023111 BTC collateral per wallet — 4 requests at 10,000
sats). The payout math is scale-invariant (verified in
`simulate.py`); only the amounts change.

**Acceptance:** both wallets hold faucet coins; a plain payment
confirms on Signet; the operator can inspect any transaction through
the public API.

### WP2 — Vault terms and CET generation

**Status: vault crate done 2026-12-10 (`prototype/sfd-vault`, 22 Rust
tests, clippy + fmt clean).** `VaultTerms` in integer satoshis
(currency-tagged vault id, so a SATUSD vault and a SATEUR vault can
never collide) and the 301-CET payout grid for both prototype vaults
reproduce every section 3.3 settlement row within 1 satoshi of
`simulate.py` (SATUSD: 123,457 / 98,765 at −10%, 101,010 / 121,212 at
+10%, 222,222 / 0 at the −50% floor, 55,556 / 166,666 at the +100%
cap; SATEUR: 133,333 / 106,667, 109,091 / 130,909, 240,000 / 0,
60,000 / 180,000). MuSig2 key aggregation is order-independent and
rejects empty key sets (same two findings as the Satoshi Mirror
prototype). The manual-roll top-up is computed in the crate:
102,858 sats on the SATEUR vault at −30% (0.00102858 BTC, within 1
sat of the `simulate.py` float 0.00102857 BTC) and 95,238 sats on the
SATUSD vault. The nearest-CET grid error reproduces the whitepaper
§5.5 worst case (0.50% at the floor) from the Rust side for both
vaults. One cent-rounding note: the integer SATEUR P0 is 8,333,333
euro-cents (nearest cent to 83,333.333...), so the cross implied by
the two integer P0s is 1.08000004, not exactly 1.08 — a 4e-8
artefact, far inside the 0.5% cross tolerance of WP6.

The library evaluation is done and shared with the SATD run (same
toolchain, same Taproot spec shape — see
`~/workspace/satoshi-dollar/prototype/RUST_DLC_EVALUATION.md`):
`rust-dlc` 0.8 does not build end to end here and its CET machinery
is ECDSA, not Schnorr, so it is not a go. No library choice is made.
The Schnorr adaptor prototype is done 2026-12-10
(`sfd-vault/src/adaptor.rs`, 7 tests, same code shape as the SATD
run's `satd-vault/src/adaptor.rs`): both parties adaptor-sign the
+10% CET of each vault under the MuSig2 aggregate key, encrypted
under the oracle adaptor point; the adaptor signature verifies,
adapting with the oracle secret yields a valid BIP-340 Schnorr
signature, and the pair reveals the oracle secret. The SATUSD
signature does not verify against the SATEUR message (same step,
different vault id — the currency tag is in the hash), and a
one-satoshi payout move breaks the message. The signed message is
still the prototype CET message (SHA-256 of the canonical CET
encoding), not the BIP-341 sighash of the CET transaction: the next
WP2 step is the hand-rolled CET builder that signs the real sighash,
then WP3 (oracle service).

Prototype vaults (design rates from WHITEPAPER.md §3.3):

| Vault | Mint | P0 | Per side | Total locked |
|---|---|---|---|---|
| SATUSD | US$ 100 | BTC/USD 90,000 | 0.00111111 BTC | 0.00222222 BTC |
| SATEUR | €100 | BTC/EUR 83,333.33 | 0.00120000 BTC | 0.00240000 BTC |

Settlement rows (verified in `simulate.py`, same percentages as §3.3):

| BTC move | User gets | HP gets | HP return |
|---|---|---|---|
| −10% | mint (US$ 100 / €100) | 80% of mint | −20.0% |
| +10% | mint | 120% of mint | +20.0% |
| −50% | mint (whole vault) | 0 | −100.0% |
| +100% | mint | 300% of mint | +200.0% |

CET grid: 0.5% steps over the DLC range [0.5x, 2.0x] P0 — 301
outcomes per vault, same grid as SATD. The quantization bound is
verified for SFD's two vaults in the crate: 0.50% worst at the floor
step, 0.25% at the peg, 0.125% at the cap, mean absolute error 0.116%
(SATD PHASE1_PLAN / WHITEPAPER §5.5) — do not quote the old "at most
0.25%" claim, which was wrong.

Before building on a DLC library, evaluate it against the §3.3
vectors: the library must reproduce every settlement row above
within 1 satoshi, or WP2 grows (own CET code). This is the first test
in WP2 because a library that cannot reproduce the vectors invalidates
everything downstream.

**Acceptance:** CET tables for both vaults generated and checked
against `simulate.py` rows within 1 satoshi; library evaluation
recorded with a go/no-go.

### WP3 — Single-oracle attestation service

**Status: not built.**

- The oracle publishes two prices per round: BTC/USD (direct — median
  of the exchange set in §5: Binance, Coinbase, Kraken, Bitstamp) and
  EUR/USD (cross — ECB euro reference rate + median of two
  commercial FX feeds, 0.5% outlier rejection per §5).
- Settlement and roll prices use the **1-hour TWAP** (§5, §8).
- The oracle signs the outcome message for the CET that matches the
  settlement price (standard DLC attestation: the oracle never holds
  funds; the contract enforces the payout). One operator key for the
  prototype — this is the deliberate Phase 1 simplification, replaced
  by 5-of-7 FROST in Phase 2. The key is a fresh testnet key; its
  public key is recorded in the runbook, its private key never is.
- The oracle's EUR/USD and the vaults' implied cross are compared in
  WP6; a divergence beyond 0.5% halts settlement for that round and
  is recorded, not overridden.

**Acceptance:** the service produces a signed attestation for a
stated price; the signature verifies against the recorded public key;
the attested price matches an independent check (exchange median for
BTC/USD, ECB reference for EUR/USD) within 0.5%.

### WP4 — CLI lifecycle driver and local ledger

**Status: not built.**

Commands: `mint` (build + fund both vaults), `status` (vault states
from the ledger + chain view via the public API), `settle` (close a
vault at the oracle's attested price), `roll` (close + reopen at the
new price, with the HP top-up computed and shown before signing).
Every command appends to a local JSON ledger: vault id, currency,
mint, P0, collateral per side, oracle attestations used, transaction
ids, resulting payouts. The ledger is the audit trail for WP5/WP6; it
holds no private keys.

**Acceptance:** the full lifecycle runs from the CLI with no manual
transaction crafting; the ledger reconstructs every vault state from
its own records.

### WP5 — End-to-end acceptance run on Signet

**Status: not run (blocked on WP1 faucet coins).**

1. Fund both vaults from the two wallets (0.00231111 BTC per wallet
   collateral + fees).
2. Let the oracle attest a settlement price; settle both vaults.
3. Compare on-chain payouts with `simulate.py` rows: user receives
   exactly the mint value in BTC at the attested price; HP receives
   the remainder. Tolerance: 1 satoshi, plus documented on-chain fees.
4. Record every transaction id in the ledger and verify each one
   through the public API (the local node cannot see them while
   unsynced).

**Acceptance:** both vaults settle on Signet; payouts match the
simulation within 1 satoshi; every tx is inspectable via the public
API. This is the ROADMAP success criterion: every row in
WHITEPAPER.md §3.3 and §4.2 reproduces on Signet.

### WP6 — Cross-rate and roll demonstration

**Status: not run.**

1. Settle SATEUR and SATUSD on attestations from the same oracle
   round; compute the implied cross (BTC/USD) / (BTC/EUR) and compare
   with the oracle's EUR/USD. Pass: within 0.5% (§5 threshold).
2. Execute one manual roll on the SATEUR vault at the −30%
   early-roll trigger (or at 7 days, whichever comes first): close at
   P1 = 58,333.33, user keeps €100 (0.00171429 BTC), HP keeps €40
   (0.00068571 BTC, −60.0%), reopen at P1 with 0.00171429 BTC per
   side, HP tops up **0.00102857 BTC** from its own wallet. Verify the
   top-up amount on chain.

**Acceptance:** cross within 0.5%; roll executed with the exact
top-up the simulation predicts; no funds lost to rounding beyond 1
satoshi per leg.

### WP7 — Runbook, handover, and Phase 2 notes

**Status: not built.**

- Runbook (`prototype/runbook.md`): every command, every address,
  every transaction id, the faucet procedure, the failure modes met
  and what fixed them — written so a second operator can repeat the
  run from scratch.
- Phase 2 notes: what the FROST 5-of-7 oracle must preserve from the
  single-oracle flow (attestation format, TWAP windows, outlier
  rule), the AMM first pool (SATEUR/SATUSD, hybrid design), SATBRL
  as the next currency — all as notes, not decisions. Rollup choice,
  BULL2, and launch order stay open for the project owner.

**Acceptance:** a reader who did not build the prototype can fund,
settle, and roll a vault by following the runbook alone.

## 6. Sequencing and effort

WP1 (faucet first — everything else waits for coins) → WP2 (CETs +
library evaluation) → WP3 (oracle) → WP4 (CLI + ledger) → WP5
(acceptance run) → WP6 (cross + roll) → WP7 (runbook). WP2's library
evaluation is the first real risk gate: if the library fails the
§3.3 vectors, WP2 expands before WP3 starts. WP3 and WP4 can overlap
once the CET format is fixed. No step needs the project owner except the gates
listed in §2 — and the faucet, which needs a browser, not a decision.

## 7. Risks and mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Faucet drought / per-request caps (25 requests per wallet at 10k sats) | Medium | Accumulate over days; Babylon alternative (3 requests per wallet); fallback scale US$ 10 / €10 (4 requests per wallet); never use mainnet funds or anyone else's coins |
| Local node never syncs (P2P egress blocked) | Certain on this VM | Public API for chain view + broadcast; node kept as wallet/signer; if egress policy changes, re-test sync before relying on it |
| Public API flakiness (mempool.space timed out twice in one morning) | Medium | Two endpoints, both probed by the env check; never depend on one; record which endpoint verified each tx |
| Single-oracle trust (one key attests both legs) | High by design (prototype) | Stated as prototype-only everywhere; 5-of-7 FROST in Phase 2; divergence beyond 0.5% halts settlement |
| DLC library stale or wrong (`rust-dlc` unproven for SFD) | Medium | WP2 evaluates against §3.3 vectors first; go/no-go recorded before building on it |
| Manual-roll operator error (wrong P1, wrong top-up) | Medium | CLI computes the top-up and shows it before signing; ledger records every input; WP6 verifies the exact amount |
| Oracle price-feed error on one leg | Low–medium | Independent cross-check per leg (exchange median / ECB reference); 0.5% outlier rule; settlement halts on divergence |
| Scope creep into new currencies | Blocked by the 2026-12-09 bottleneck plan | Width frozen: no SATZAR or any other currency design until the Signet prototype runs |

## 8. Exit criteria (Phase 1 is done when all of these hold)

- [ ] Both wallets funded from the faucet; test payment confirmed.
- [x] CET tables for SATUSD + SATEUR generated, matching `simulate.py`
      rows within 1 satoshi (WP2 crate, 2026-12-10 — 22 Rust tests).
- [ ] Single-oracle attestation service signs and verifies; attested
      prices match independent checks within 0.5%.
- [ ] Both vaults funded and settled on Signet; payouts match the
      simulation within 1 satoshi.
- [ ] Implied SATEUR/SATUSD cross within 0.5% of the oracle EUR/USD.
- [ ] One manual roll executed with the exact HP top-up
      (0.00102857 BTC on the prototype scale).
- [ ] Runbook complete; a second operator can repeat the run.
- [ ] No mainnet transaction, no real funds, no private key material
      in the repo, in chat, or in any log.

## 9. Verification note

The numbers in this plan are verified, not asserted: `simulate.py`
exit 0 (149 asserts, including the prototype section),
`scripts/audit_currency_math.py` passes 167 independent Decimal
checks on the currency designs, and `prototype/sfd-vault` passes 22
Rust tests (CET tables for both vaults within 1 satoshi of
`simulate.py`, roll top-up within 1 sat, adaptor signatures
round-tripping on the +10% CET of both vaults). What Phase 1 has not done
— funding, settlement, roll on Signet — is listed as open in every
work package above. Nothing in this plan upgrades a target to a
result.
