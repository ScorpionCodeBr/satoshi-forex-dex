# SFD oracle runbook (WP3)

Signet prototype only. No mainnet key, no real funds.

## 1. Key

```bash
cd prototype/oracle
python3 attest.py keygen
```

Writes `~/.config/sfd-oracle/oracle_key.json` (mode 0600, outside the
repo) and prints only the public key. Refuses to overwrite an
existing key. Current oracle public key (generated 2026-12-11):

```
40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
```

Never copy the secret into the repo, chat, or any log. Losing it only
means generating a new prototype oracle key and recording the new
public key here; no funds are tied to it.

## 2. Attest a round

```bash
python3 attest.py attest
```

Fetches, in order: 90 minutes of BTC/USD 1-minute candles
(Coinbase/Kraken/Bitstamp) → per-minute medians → latest fully
covered 1-hour TWAP window; BTC/USD spot (Binance attempted,
region-blocked HTTP 451 in this environment — logged, not fatal);
BTC/EUR spot (Coinbase/Kraken/Bitstamp); EUR/USD (ECB daily XML +
Kraken + Bitstamp). On success writes
`runs/attestation-<UTC stamp>.json` and self-verifies. On a halt
condition (missing ECB leg, too few sources, discard fallback, cross
divergence over 50 bps, no full TWAP window) it writes
`runs/halt-<stamp>.json` with the reasons and issues **no signature**
(exit code 2). A halted round must never settle a vault.

## 3. Verify a round independently

```bash
python3 attest.py verify runs/attestation-<stamp>.json --pubkey <hex>
```

Checks signature, TWAP freshness (window ends within 600 s — so
verify promptly; an old round correctly fails), source minimums
including ECB presence (kept or recorded as discarded), divergence
within 50 bps, and that derived BTC/EUR recomputes exactly from the
two legs.

## 4. First live round — 2026-12-11 12:08 UTC

- BTC/USD spot: Coinbase 46,855.865 / Kraken 46,865.0 /
  Bitstamp 46,852.67; Binance HTTP 451 (region block, as with the
  simulator's futures funding and the SATD oracle).
- BTC/USD 1-hour TWAP: **US$ 46,874.73**, 61 minute medians.
- EUR/USD: ECB 1.0855 (reference date 2026-12-10 — the 11 Dec rate
  was not yet published at 12:08 UTC) / Kraken 1.08230 /
  Bitstamp 1.08228 → attested **1.082300**. The ECB leg sat 0.30%
  from the median: inside the 0.5% discard rule, so kept — the daily
  reference lagging live feeds by ~30 bps is normal, and exactly
  what the median is for.
- BTC/EUR spot median €43,292.39; spot-implied EUR/USD vs attested
  divergence **0.11 bps** (halt threshold 50 bps).
- Derived BTC/EUR: **€43,310.29**. Note it differs from the direct
  spot median by ~€18 because the numerator is a 1-hour TWAP, not
  spot — that is why the cross-check is done spot-vs-spot, never
  TWAP-vs-spot.
- File: `runs/attestation-2026-12-11T120831Z.json`; self-verify and
  standalone `verify --pubkey` both clean at signing time.

## 5. Failure modes met

- Binance spot: HTTP 451 from this environment (region block).
  Expected; 3-of-4 rule covers it. Do not route around the block.
- ECB rate for "today" missing before ~16:00 CET: normal; the round
  records `ecb_reference_date` so a stale anchor is visible, and the
  0.5% discard drops it if live feeds have moved away.
- No fully covered TWAP window (a candle source lagging): halt, wait
  a few minutes, re-run. Never sign a partial window.
