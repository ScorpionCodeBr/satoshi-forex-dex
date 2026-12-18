# Cohort tails spent in regtest: C8 remainder 1a (2026-12-17)

[Português](cohort-tails-regtest-2026-12-17.pt-BR.md) ·
Script: `prototype/regtest/rehearse_cohort_tails.py` · Offline
locks: `prototype/regtest/test_rehearse_cohort_tails.py` (6 tests)
· Decision: `DECISIONS.md` section 38 · Gate: `GATES_C7_C8.md`,
C8 remainder 1

Design, motor and simulations, NOT a product — adoption zero, no
live liquidity, real stability/peg unproven. Regtest coins only,
never mainnet, no token, no deploy, no hardware.

## What was missing, and what now exists

DECISIONS 38 closed the cohort refund cliff by full enumeration
(5,501 buckets a tier, clamped tails) in emulation and library
tests, and `GATES_C7_C8.md` kept C8 open on it: "no cohort tail
spend in regtest". The A15 rehearsal spends band and cushion rows.
This run spends the tails themselves under real Bitcoin consensus
rules (bitcoind 32.1.0, throwaway regtest, emulated mocktime
clock — no real time elapses), completed from actual threshold
shares: real Joint-Feldman DKGs per cohort, 5-of-7 normal and
6-of-7 stress, no vault named in anything the oracle signs, no
tier secret whole anywhere.

**Nothing was reduced.** Each of the five Rust calls pre-signed
the real complete table — both tiers, 5,501 buckets each, plus the
refund — through the real two-party sessions and the secret-free
receiving gate, then completed one bucket from the threshold
reveal. The only economy is the one DECISIONS 38 recommends:
release build (about 38.5 CPU-seconds a vault against about 293
in debug). Wall times below (318–455 s a call, 2,103 s the run)
were measured on a heavily loaded shared machine and measure the
neighbours as much as the code; they are recorded, not quoted as
the cost of a vault.

## The four spends (USD prototype, US$ 100 at P0 9,000,000 cents)

| leg | bucket | representative | tier | confirmed outputs (sats) | effective fee |
|---|---|---|---|---|---|
| lower tail, 2x | 3026 | 3,594,076 c (about 0.399x P0) | normal 5-of-7 | 222,022 to the user alone | 200 |
| upper tail, 2x | 3488 | 36,000,438 c (about 4.000x P0) | stress 6-of-7 | 55,556 / 166,466 | 200 |
| floor boundary, 2x | 3072 | 4,520,912 c | stress 6-of-7 | 221,194 / 828 | 200 |
| 1.5x floor boundary | 2990 | 3,003,371 c | normal 5-of-7 | 332,959 to the user alone | 374 |

Conservation is exact in every leg: outputs plus the effective
fee equal the funding value read back from the chain (222,222
sats at 2x, 333,333 at 1.5x), each CET spending exactly its
funding output, at its tier locktime, non-final a week before it.

Who pays, every line. Agreed fee 200 sats throughout. Lower tail:
the provider row is 0, so the user carries the whole 200 out of
the whole vault (222,222 − 200) and the provider gets no output.
Upper tail and 2x boundary: the fee comes out of the provider
share (166,666 − 200; 1,028 − 200) and the user row is exact.
1.5x boundary: the provider row is 374 sats, below agreed fee
plus the 330-sat dust threshold, so the dust rule omits the
provider output and miners take the 374 — the one leg where
effective and agreed fee differ, asserted on chain, user row
exact at 332,959. The regtest miner pays each funding
transaction's own network fee outside the vault ledger.

The negative control is consensus, not our guard: inside the
stress window, so finality cannot be the reason, the bucket-3026
stress CET raw-adapted with a real 6-of-7 attestation of the
neighbouring bucket 3027 was refused by bitcoind itself
(`mempool-script-verify-flag-failed (Invalid Schnorr signature)`).
Both buckets clamp to byte-identical outputs, so only the adaptor
point differs — the wrong bucket's secret does not open the tail.
The divergent stress attestation is a stated control
construction; its own 3027 CET would have been valid and was
deliberately not broadcast.

Continuity on chain, not only in a table: bucket 3071 clamps to
222,222 gross and the confirmed 3072 pays 221,194 gross, a
1,028-sat step (0.46% of the vault) where the old refund cliff
was 110,083 sats for one bucket edge; 3349 to 3350 steps 6 sats.
Before the tails, bucket 3026 refunded the user 111,111 sats; it
now confirms 222,022 net. The tails remove the cliff, they do not
create collateral: at 3026 the whole vault is still worth about
80% of face at the actual price, before any fund.

## Honest limits

One process held all seven operators' shares, so operator
independence is not proved here. Prototype test party keys (one
funding address for every vault), grids pre-signed once the
funding outpoint is known, buckets chosen rather than measured
from a live feed, no price round selecting them, USD only. Of the
tails only these buckets spend: that all 5,501 rows conserve and
clamp is the library regression plus this script's independent
re-derivation, not 5,501 regtest spends. The insurance fund
still has no L1 carrier, unilateral early settlement on the
cohort path stays open (C8 remainder 2), the threshold-tier
(per-vault) tails on chain are the other half of remainder 1 and
are not claimed here, and nothing about Signet, live fees,
liquidity, adoption or a real peg follows. This record closes the
cohort-tail-spend evidence item; whether C8 closes is the closing
council's call, not this run's.

## The run, verbatim (47/47 checks, exit 0)

`python3 prototype/regtest/rehearse_cohort_tails.py`

```text
node: /Satoshi:32.1.0/ (regtest, emulated mocktime clock, rpcport 50735)
PASS  independent 2x plan: 5,501 buckets, every row conserves 222,222, buckets 0..3071 clamp to the whole vault, 3350..5500 to the 55,556/166,666 cap split, no one-bucket step reaches 1% of the total  (3071=(4498420, 222222, 0) 3072=(4520912, 221194, 1028) 3349=(17998040, 55562, 166660) 3350=(18088030, 55556, 166666))
PASS  independent 1.5x plan: 5,501 buckets, every row conserves 333,333, buckets 0..2989 clamp to the whole vault, 3350..5500 to 55,556/277,777  (2989=(2988429, 333333, 0) 2990=(3003371, 332959, 374))
PASS  continuity where the cliff was: 3071 to 3072 steps 1,028 sats gross, not the old 110,083-sat refund cliff; 3349 to 3350 steps 6
PASS  lower tail: pinned row is the independent bucket-3026 row and the pinned outputs/fee are the dust rule applied to it  (row=(3594076, 222222, 0) outputs=(222022,) fee=200)
PASS  upper tail: pinned row is the independent bucket-3488 row and the pinned outputs/fee are the dust rule applied to it  (row=(36000438, 55556, 166666) outputs=(55556, 166466) fee=200)
PASS  floor boundary: pinned row is the independent bucket-3072 row and the pinned outputs/fee are the dust rule applied to it  (row=(4520912, 221194, 1028) outputs=(221194, 828) fee=200)
PASS  1.5x floor boundary (dust): pinned row is the independent bucket-2990 row and the pinned outputs/fee are the dust rule applied to it  (row=(3003371, 332959, 374) outputs=(332959,) fee=374)

leg 1: lower tail, 2x bucket 3026, normal tier, maturity 1799971200
PASS  lower tail: Rust cohort-info equals the independent plan (5,501 CETs, 0..5500) and row, created one week before maturity
PASS  lower tail: cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=e3c6b440683741ec...)
PASS  lower tail: funding UTXO on chain is exactly 222222 sats at the cohort funding address  (0585bdc10da01432ac8af28250c9e1e93455c04b01c0f688f9ddefad1894c5db:0)
PASS  lower tail: the aggregate of the named normal shares verifies as bucket 3026 only, and its wire reveal verifies against the pinned cohort
PASS  lower tail: control secret is a real 6-of-7 stress attestation of neighbour bucket 3027, not of 3026, and both buckets clamp to identical rows
  pre-signed both 5,501-bucket tiers and completed bucket 3026 (stress, raw control) in 389 s wall, release
PASS  lower tail: control transaction is the bucket-3026 stress CET itself (same single output, stress locktime, bucket-3026 adaptor point), only the secret is the neighbour's
  pre-signed both 5,501-bucket tiers and completed bucket 3026 (normal) in 455 s wall, release
PASS  lower tail: Rust pre-signed 5,501 CETs a tier under the pinned cohort and emitted the independent row, outputs, effective fee, locktime and adaptor point  (outputs=1 fee=200)
PASS  lower tail: completed CET is non-final at funding time, a week before its locktime (consensus)  (non-final)
PASS  lower tail: bucket-3026 stress CET adapted with the real neighbour-bucket 3027 threshold secret rejected in its own window, identical outputs or not (consensus, guard bypassed)  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  lower tail: the normal CET is still non-final inside the stress window (consensus)  (non-final)
PASS  lower tail: normal CET accepted in its window (consensus)
PASS  lower tail: confirmed paying [222022] sats to exactly the user address alone, no provider output, locktime 1799974800  ([222022] confirmations=1 txid=3e8d45104732178eea9dbd034006aa055d972b160598d314cd35ef197f7928c5)
PASS  lower tail: spends exactly its funding output and conserves to the sat: outputs + 200 effective fee == 222222 funding, and the funding UTXO is gone

leg 2: upper tail, 2x bucket 3488, stress tier, maturity 1801180800
PASS  upper tail: Rust cohort-info equals the independent plan (5,501 CETs, 0..5500) and row, created one week before maturity
PASS  upper tail: cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=aecf8696d6e98207...)
PASS  upper tail: funding UTXO on chain is exactly 222222 sats at the cohort funding address  (12452e79d4fbdabf57e44c1645474284494e65e51bac264c1a131fcbfd713d3f:1)
PASS  upper tail: the aggregate of the named stress shares verifies as bucket 3488 only, and its wire reveal verifies against the pinned cohort
  pre-signed both 5,501-bucket tiers and completed bucket 3488 (stress) in 318 s wall, release
PASS  upper tail: Rust pre-signed 5,501 CETs a tier under the pinned cohort and emitted the independent row, outputs, effective fee, locktime and adaptor point  (outputs=2 fee=200)
PASS  upper tail: completed CET is non-final at funding time, a week before its locktime (consensus)  (non-final)
PASS  upper tail: stress CET accepted in its window (consensus)
PASS  upper tail: confirmed paying [55556, 166466] sats to exactly the user and provider payout addresses, locktime 1801180800  ([55556, 166466] confirmations=1 txid=550410727e555c1de26ef2c3dafabe5cf8c0bb93bcc7c5022e7b9cb11e1be310)
PASS  upper tail: spends exactly its funding output and conserves to the sat: outputs + 200 effective fee == 222222 funding, and the funding UTXO is gone

leg 3: floor boundary, 2x bucket 3072, stress tier, maturity 1802390400
PASS  floor boundary: Rust cohort-info equals the independent plan (5,501 CETs, 0..5500) and row, created one week before maturity
PASS  floor boundary: cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=4e67ee07738ab302...)
PASS  floor boundary: funding UTXO on chain is exactly 222222 sats at the cohort funding address  (0793f5a3377e906c837b492904527cf255ac627d7b239b0bc48ed7c615bd25aa:0)
PASS  floor boundary: the aggregate of the named stress shares verifies as bucket 3072 only, and its wire reveal verifies against the pinned cohort
  pre-signed both 5,501-bucket tiers and completed bucket 3072 (stress) in 401 s wall, release
PASS  floor boundary: Rust pre-signed 5,501 CETs a tier under the pinned cohort and emitted the independent row, outputs, effective fee, locktime and adaptor point  (outputs=2 fee=200)
PASS  floor boundary: completed CET is non-final at funding time, a week before its locktime (consensus)  (non-final)
PASS  floor boundary: stress CET accepted in its window (consensus)
PASS  floor boundary: confirmed paying [221194, 828] sats to exactly the user and provider payout addresses, locktime 1802390400  ([221194, 828] confirmations=1 txid=5f17b756b03b012768241a5850d67be6e68ba191583d82de7916729f67e9f384)
PASS  floor boundary: spends exactly its funding output and conserves to the sat: outputs + 200 effective fee == 222222 funding, and the funding UTXO is gone

leg 4: 1.5x floor boundary (dust), 1.5x bucket 2990, normal tier, maturity 1803600000
PASS  1.5x floor boundary (dust): Rust cohort-info equals the independent plan (5,501 CETs, 0..5500) and row, created one week before maturity
PASS  1.5x floor boundary (dust): cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=cf44685b4a4ad97e...)
PASS  1.5x floor boundary (dust): funding UTXO on chain is exactly 333333 sats at the cohort funding address  (bf1027ab1358a8c97d5b111b8e3354a5fc10730609071b0d260aeb76dbb36131:1)
PASS  1.5x floor boundary (dust): the aggregate of the named normal shares verifies as bucket 2990 only, and its wire reveal verifies against the pinned cohort
  pre-signed both 5,501-bucket tiers and completed bucket 2990 (normal) in 425 s wall, release
PASS  1.5x floor boundary (dust): Rust pre-signed 5,501 CETs a tier under the pinned cohort and emitted the independent row, outputs, effective fee, locktime and adaptor point  (outputs=1 fee=374)
PASS  1.5x floor boundary (dust): completed CET is non-final at funding time, a week before its locktime (consensus)  (non-final)
PASS  1.5x floor boundary (dust): normal CET accepted in its window (consensus)
PASS  1.5x floor boundary (dust): confirmed paying [332959] sats to exactly the user address alone, no provider output, locktime 1803603600  ([332959] confirmations=1 txid=2535a9875c8d92018abbba1be4a1d405e93b94d9d014252f3d5a2df2000ff9a0)
PASS  1.5x floor boundary (dust): spends exactly its funding output and conserves to the sat: outputs + 374 effective fee == 333333 funding, and the funding UTXO is gone

All 47/47 checks passed in 2103 s. Actual 5-of-7 and 6-of-7 cohort DKG shares spent the lower tail (bucket 3026, whole vault to the user), the upper tail (3488, cap split) and both floor boundaries (3072 and the 1.5x dust bucket 2990) under real regtest consensus on an emulated mocktime clock, each from the complete 5,501-bucket table pre-signed in release, and consensus refused the neighbour-bucket secret on the tail. One process held the operators, so operator independence is not proved here; no fund, Signet, live fee or peg claim follows.
```

Offline locks, run the same day:
`python3 -m unittest prototype.regtest.test_rehearse_cohort_tails`
— 6 tests, OK. They judge the rehearsal's independent plan
against the production Python plan row for row (both classes),
the pinned legs, the dust rule over every bucket, and the
control's same-row/different-message shape, with no node and no
Rust build; like every rehearsal here, neither file is part of
the normal suites' declared counts.
