# SFD oracle — WP3 single-oracle attestation service

Phase 1 (PHASE1_PLAN.md WP3): one oracle attests both legs of the
SATUSD + SATEUR prototype. Python standard library only; no keys, no
funds, no mainnet. The oracle never holds funds — it only attests
prices. One operator key is the deliberate Phase 1 simplification,
replaced by 5-of-7 FROST in Phase 2; the format is threshold-ready.

## What a round attests

- **BTC/USD** — 1-hour TWAP of per-minute medians over venue B,
  venue C and venue D candle closes (venue A is attempted for spot
  and is region-blocked from this environment, HTTP 451; the rule is
  at least 3 of the 4 sources, 1% outlier discard, WHITEPAPER.md §5).
- **EUR/USD** — median of the ECB daily euro reference rate and two
  live commercial feeds (venue C EUR/USD, venue D EUR/USD), 0.5%
  outlier discard (§5 cross rule). The ECB leg must be present; it
  may be discarded as an outlier for a round, and the round records
  that.
- **BTC/EUR is derived**, never attested directly:
  `BTC/EUR = BTC/USD / EUR/USD` (§3.4 — the cross is arithmetic).
  The direct BTC/EUR spot median (venue B/venue C/venue D) is the
  independent cross-check: the spot-implied EUR/USD must agree with
  the attested EUR/USD within 0.5% (50 bps), or the round **halts** —
  no signature is issued and a halt record is written instead
  (WP3/WP6: recorded, not overridden).

Prices are integers in the signed round: BTC/USD and BTC/EUR in
cents, EUR/USD in micro-units (1.08 = 1,080,000), divergence in bps.
The signature is BIP 340 Schnorr over the SHA-256 of the canonical
JSON (sorted keys, no whitespace, signature field removed).

## DLC announcement and attestation (dlc.py, 2026-12-13)

A signed price round cannot complete a pre-signed CET. The CETs are
adaptor-signed under per-outcome points `T_m = R + e_m*P` (`R` the
announced nonce point, `e_m` the BIP 340 challenge over the CET
outcome message), and the oracle attests by revealing only
`s_m = k + e_m*x` for the settled step. `dlc.py` is that half:
`make_announcement` / `verify_announcement` (signed, per vault
settlement event, even-y compressed keys), `outcome_adaptor_point`,
and `attest` / `verify_attestation` / `recover_attestation`.
Enforced rules: **one reveal per nonce ever** — `attest` requires
a used-nonce registry file (outside the repo) and burns the
nonce, recording the outcome and the attestation secret, before
the reveal leaves the process, because two reveals under one
nonce recover the oracle key (measured in `tests/test_dlc.py`).
Re-issuing the same outcome returns the identical recorded
attestation, and `recover_attestation` re-releases it with no
secret needed (re-verified against the announcement) — the
recovery path when the first output was lost after the burn and
the nonce secret already destroyed; a different outcome, a
substituted recorded secret, and a legacy burn all refuse; the outcome message binds the vault id, so
SATUSD and SATEUR are announced under **different nonces**. Even-y
keys are required because this service is x-only (parity-normalized
secrets) while the Rust pre-signing uses compressed-key parity;
`presign_all_cets` refuses odd-y oracle/nonce keys. A pinned
cross-language vector (prototype SATUSD, step 120) keeps Python and
Rust byte-identical — it caught the Rust challenge using
`Scalar::reduce_from` (`(hash mod (n-1)) + 1`) instead of the BIP
340 `hash mod n`, shifting every outcome point by exactly `P`.
Prototype limit: the vault-specific outcome message means the
oracle learns which vault it attests for; discreet price-outcome
attestation (digit decomposition) is Phase 2 design work.

## Honest limitation

The ECB leg is a **daily** reference rate (business days, ~16:00 CET,
published "for information purposes only"), so the EUR/USD leg cannot
be a 1-hour TWAP in Phase 1. It is a spot median at round time
anchored by the ECB reference; only the BTC/USD leg is a 1-hour TWAP.
A Phase 2 intraday FX TWAP needs a commercial intraday feed — a
procurement decision, not taken here. Aggregators that republish
central-bank reference rates (an ECB-rate aggregator, another reference-rate aggregator; probed
2026-12-11, both answered) are deliberately excluded: they are not
independent of the ECB leg, so counting them would fake diversity.

## Commands

```bash
cd prototype/oracle
python3 -m unittest discover -s tests   # 38 offline tests
python3 attest.py keygen                # once; key outside the repo
python3 attest.py attest                # live round -> runs/
python3 attest.py verify runs/attestation-<stamp>.json --pubkey <hex>
```

The test key lives at `~/.config/sfd-oracle/oracle_key.json`
(mode 0600), outside the repo, never committed or printed. Only the
public key is recorded (RUNBOOK.md).

## First live round (2026-12-11)

`runs/attestation-2026-12-11T120831Z.json`: BTC/USD 1-hour TWAP
US$ 46,874.73 (61 minute medians), EUR/USD 1.082300 (median of ECB
1.0855 dated 2026-12-10, venue C 1.08230, venue D 1.08228 — the ECB
leg 0.30% from the median, inside the 0.5% rule, kept), derived
BTC/EUR €43,310.29, spot-implied cross divergence **0.11 bps**,
self-verify and independent `verify` both clean. See RUNBOOK.md.
