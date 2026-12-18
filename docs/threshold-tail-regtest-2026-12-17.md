# Threshold-tier tail CETs on chain — regtest record (2026-12-17)

C8 remainder 1, threshold half (`GATES_C7_C8.md`): "threshold-tier
tails not rehearsed on chain (library-tested only)". They are now.
`prototype/regtest/rehearse_threshold_tail_cets.py` spent **both
tails in both tiers** — step 301 (below the floor, whole vault to
the user) and step 302 (above the cap, exactly the cap split) under
the stress 6-of-7 tier inside its window and under the normal 5-of-7
tier after maturity + 3,600 s — plus two genuine-boundary controls,
on a throwaway regtest bitcoind under real consensus rules.
**49/49 checks passed**; the full output of the run is reproduced
verbatim below. Design, motor and simulations, **NOT a product** —
adoption zero, no live liquidity, real stability/peg unproven,
mainnet only on the owner's new express decision. Regtest coins,
test party keys, mocktime; no real funds, no token.

## What was actually threshold

No test tier secret exists anywhere in the run. Every tier key and
every event nonce came from the real DKGs in
`prototype/oracle/threshold_dlc.py` (Joint-Feldman, 7 operators,
normal 5-of-7, stress 6-of-7, fresh key and event-nonce DKGs per
tier per vault, announcements before funding, `"tail_outcomes": 2`
committed in the grid descriptor). The Rust side
(`regtest_cet tier-cet-external`) received only the four pinned
public points and, on stdin, the attestation secret aggregated from
actual per-operator shares, each share verified against the DKG
verification shares before aggregation; both 303-CET tier grids
(301 steps plus the two tails) were pre-signed and run through the
secret-free receiving gates before any hex was emitted. The Rust
adaptor point and oracle_set_id equalled the Python threshold
module's independently derived point and set id for every spent
CET, and payouts were recomputed from the published formula (exact
fractions) before being compared with Rust and chain.

## The six vaults and the sats

SATUSD 2x prototype vault each time: 111,111 sats per side, 222,222
total, P0 $90,000.00, $100 mint, floor $45,000.00, cap $180,000.00,
agreed CET fee 200 sats. Outputs plus fee equal 222,222 exactly in
every leg; the regtest miner paid each funding transaction's own
network fee outside the vault ledger.

| Vault | Attested by | Confirmed outputs (sats) | Fee |
|---|---|---|---|
| stress-301 | 6 of 7 stress operators (normal 5-of-7 also attested, for the controls) | user 222,022, single output, HP none | 200 off the user (HP row 0) |
| stress-302 | 6 of 7 stress (normal also attested) | user 55,556 / HP 166,466 | 200 off the HP share |
| boundary-floor | 6 of 7 stress, step 0 | user 222,022, single output | 200 off the user |
| boundary-cap | 6 of 7 stress, step 300 | user 55,556 / HP 166,466 | 200 off the HP share |
| normal-301 | 5 of 7 normal operators | user 222,022, single output, HP none | 200 off the user (HP row 0) |
| normal-302 | 5 of 7 normal | user 55,556 / HP 166,466 | 200 off the HP share |

Locktimes were the design's and were enforced by the chain clock,
not just read back: stress CETs `lock_time = maturity`
(1,700,604,800), normal CETs `maturity + 3,600` (1,700,608,400).
Inside the stress window (maturity + 30 min of chain time, blocks
mined to move median time past) every real normal tail CET was
non-final; the normal tails settled only after the window. Nothing
here settles early: unilateral pre-maturity settlement on the
threshold path stays the separate named C8 remainder 2.

## What consensus itself refused

Each refusal is `testmempoolaccept` on a raw-adapted transaction —
our completion guard bypassed, so the node, not our code, said no:

- **Cross-tier**: the stress 301 and stress 302 tails adapted with
  the normal tier's genuine tail secret — invalid Schnorr signature.
- **Below threshold**: the stress 301 tail adapted with the sum of
  only five of the six actual stress shares, and the normal 301
  tail with only four of its five — invalid Schnorr signature. The
  library also refused the below-threshold signer set before any
  nonce share burned, and the aggregator refused five of the six
  shares by name. Honest label: these are dropped-share sums of
  actual shares, showing consensus accepts only the full aggregate;
  they are not a rogue-operator protocol run.
- **Genuine boundary secrets, the sharp controls**: in one vault six
  stress operators attested step 0 under that vault's own event
  nonce; the step-301 tail adapted with that real floor secret was
  refused although the two transactions carry identical outputs
  (the sentinel outcome message differs: `price_bps` 0 against
  5,000), and the floor CET then confirmed with the same secret,
  proving the secret was genuine and only the outcome was wrong.
  Mirrored at the cap: a genuine 6-of-7 step-300 secret does not
  open step 302 (`price_bps` 4,294,967,295 against 20,000), and
  step 300 confirmed.

## Library locks (normal suite, no chain)

`prototype/oracle/tests/test_threshold_tail_attestation.py`, 6
tests, one real DKG oracle set: tail descriptor and sentinels;
tail adaptor points distinct from the identical-payout boundary
points in **both** tiers (the chain boundary controls run on the
stress tier) and across tiers; full-share normal-301 and stress-302
aggregates verifying for exactly one outcome of exactly one tier
(not the boundary, not the other tail, not the other tier, not a
1-sat-shifted payout); below-threshold signer sets, share sets and
every dropped-share sum never attesting a tail; a burned tail signer
refusing a second outcome under the same nonce; and a guard that
the rehearsal drives only the external threshold bridge, never the
single-oracle command whose test oracle holds its secret whole.

## Honest limits, not hidden

One process held all seven operators' shares (`TierEvent`): this
proves the cryptography-to-consensus path for the threshold tails,
not operator independence, per-operator transport, or the signed
price round that would select a tail — no actual price appears,
named outcomes were attested directly, and the strict-boundary price
map stays library-tested. **The Joint-Feldman DKG bias limit and the
absence of a vetted Noise_XX transport remain real, declared limits**
(`GATES_C7_C8.md` remainder 7); this run neither hides nor closes
them. 2x USD only — the 1.5x, EUR and BRL threshold tail rows stay
library tests. The priority window remains a window, not absolute
6-of-7 L1 enforcement. A tail is a capped split, not the peg: below
the floor the whole vault is still worth less than face, and the
insurance fund still has no L1 carrier (C8 remainder 3). No cohort
tail was spent here — that is the other half of remainder 1, its own
front — and no slice closes by this record alone: the gates and the
rulers are integration's call, with the closing council still owed.
Nothing about Signet, live fees, liquidity or a real peg follows.

## The run, verbatim

Command, from the repository root (needs `bitcoind`/`bitcoin-cli`
and the Rust toolchain; the script builds the example in release
because every tier call pre-signs both 303-CET grids):

```text
python3 prototype/regtest/rehearse_threshold_tail_cets.py
```

Txids below are that throwaway regtest chain's; a re-run makes fresh
DKGs, fresh funding outputs and different txids, and must print the
same 49/49.

```text
node: /Satoshi:32.1.0/ (regtest, mocktime, threshold shares only)
PASS  independent boundary splits are 222,222/0 at the floor and 55,556/166,666 at the cap
PASS  Rust step-0 row equals the independent row (222,222/0, boundary 4,500,000 cents, price_bps 5,000)
PASS  Rust step-300 row equals the independent row (55,556/166,666, boundary 18,000,000 cents, price_bps 20,000)
PASS  Rust step-301 row equals the independent row (222,222/0, boundary 4,500,000 cents, price_bps 0)
PASS  Rust step-302 row equals the independent row (55,556/166,666, boundary 18,000,000 cents, price_bps 4,294,967,295)
PASS  stress-301: oracle set valid, 5-of-7 normal and 6-of-7 stress, tail descriptor committed
PASS  stress-301: funding output holds 222,222 sats  (222222 at 69014a20159a271440b7f0846bd9ba213f59e5148818b1ec2d123a7909db2177:0)
PASS  stress-301: 5 stress signers refused below the 6-of-7 threshold, nonce share unburned
PASS  stress-301: aggregator refuses 5 of the 6 actual stress shares; each full aggregate verifies as its own tier's tail and not the other tier's
PASS  stress-301: Rust stress step-301 CET row, outputs [222022], fee 200, locktime 1700604800, set id and adaptor point equal Python's  (outputs=1 locktime=1700604800)
PASS  stress-301: Rust normal step-301 CET row, outputs [222022], fee 200, locktime 1700608400, set id and adaptor point equal Python's  (outputs=1 locktime=1700608400)
PASS  stress-302: oracle set valid, 5-of-7 normal and 6-of-7 stress, tail descriptor committed
PASS  stress-302: funding output holds 222,222 sats  (222222 at a11433bea95a5bb28f139e9b6c2f877059b4e734e065869cb25bf7eb5dd2002e:1)
PASS  stress-302: Rust stress step-302 CET row, outputs [55556, 166466], fee 200, locktime 1700604800, set id and adaptor point equal Python's  (outputs=2 locktime=1700604800)
PASS  boundary-floor: oracle set valid, 5-of-7 normal and 6-of-7 stress, tail descriptor committed
PASS  boundary-floor: funding output holds 222,222 sats  (222222 at 70f9e1496f076557110de2d488295d59b5f0842275e539eb611904ed175a7c89:1)
PASS  boundary-floor: the step-0 aggregate verifies for step 0 and not for tail 301, identical payout or not
PASS  boundary-floor: Rust stress step-0 CET row, outputs [222022], fee 200, locktime 1700604800, set id and adaptor point equal Python's  (outputs=1 locktime=1700604800)
PASS  boundary-cap: oracle set valid, 5-of-7 normal and 6-of-7 stress, tail descriptor committed
PASS  boundary-cap: funding output holds 222,222 sats  (222222 at b6e515d0edd39932ed17d0f8cbabc3b9fab450f4991c93ac833a6d469db56661:1)
PASS  boundary-cap: the step-300 aggregate verifies for step 300 and not for tail 302, identical payout or not
PASS  boundary-cap: Rust stress step-300 CET row, outputs [55556, 166466], fee 200, locktime 1700604800, set id and adaptor point equal Python's  (outputs=2 locktime=1700604800)
PASS  normal-301: oracle set valid, 5-of-7 normal and 6-of-7 stress, tail descriptor committed
PASS  normal-301: funding output holds 222,222 sats  (222222 at 80286a7674af3d213fa0f4efcd908785f528bb3244417fe22e2d1e48731cb509:1)
PASS  normal-301: Rust normal step-301 CET row, outputs [222022], fee 200, locktime 1700608400, set id and adaptor point equal Python's  (outputs=1 locktime=1700608400)
PASS  normal-302: oracle set valid, 5-of-7 normal and 6-of-7 stress, tail descriptor committed
PASS  normal-302: funding output holds 222,222 sats  (222222 at b7684311394aa4c18a77f39009ba441642be1a79a5606aa9c9769f2e952fbd74:0)
PASS  normal-302: Rust normal step-302 CET row, outputs [55556, 166466], fee 200, locktime 1700608400, set id and adaptor point equal Python's  (outputs=2 locktime=1700608400)
PASS  stress-301: real 5-of-7 normal tail CET inside the stress window (non-final) rejected by consensus  (non-final)
PASS  stress-301: stress tail adapted with the normal tier's secret rejected by consensus  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  stress-301: stress tail adapted with only 5 of the 6 stress shares summed (below threshold) rejected by consensus  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  stress-301: threshold CET accepted by mempool
PASS  stress-301: confirmed spending exactly the funding output, outputs [222022] (+ 200 fee = 222,222), payout addresses exact, funding UTXO gone  ([222022] txid=b6dc33df9a6b8dd5131bf2e3f85199ec6cc7a3affd0b20ccc62a0a20d922672f)
PASS  stress-302: stress tail adapted with the normal tier's secret rejected by consensus  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  stress-302: threshold CET accepted by mempool
PASS  stress-302: confirmed spending exactly the funding output, outputs [55556, 166466] (+ 200 fee = 222,222), payout addresses exact, funding UTXO gone  ([55556, 166466] txid=474cd5a36ae009f0572c785fbc243967925d957703287a7e5c306b876e32ff7e)
PASS  boundary-floor: tail 301 adapted with the genuine 6-of-7 step-0 secret, identical outputs or not rejected by consensus  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  boundary-floor: threshold CET accepted by mempool
PASS  boundary-floor: confirmed spending exactly the funding output, outputs [222022] (+ 200 fee = 222,222), payout addresses exact, funding UTXO gone  ([222022] txid=5cfd7332cb92fd77227ba827e665d6110a314ed9d89ff32cb05e9c3cace04e31)
PASS  boundary-cap: tail 302 adapted with the genuine 6-of-7 step-300 secret, identical outputs or not rejected by consensus  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  boundary-cap: threshold CET accepted by mempool
PASS  boundary-cap: confirmed spending exactly the funding output, outputs [55556, 166466] (+ 200 fee = 222,222), payout addresses exact, funding UTXO gone  ([55556, 166466] txid=3e6216bcdc07d4b3eaf64128c8b549c8112a56a416d7a9c6f51111d3f567e4d7)
PASS  normal-301: 5-of-7 normal tail before maturity + 3600 (non-final) rejected by consensus  (non-final)
PASS  normal-302: 5-of-7 normal tail before maturity + 3600 (non-final) rejected by consensus  (non-final)
PASS  normal-301: normal tail adapted with only 4 of the 5 normal shares summed (below threshold) rejected by consensus  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  normal-301: threshold CET accepted by mempool
PASS  normal-301: confirmed spending exactly the funding output, outputs [222022] (+ 200 fee = 222,222), payout addresses exact, funding UTXO gone  ([222022] txid=c0309fd291b2e12e720d7599d4cfe37d4b529df110f4b87b978f072136c9fe0b)
PASS  normal-302: threshold CET accepted by mempool
PASS  normal-302: confirmed spending exactly the funding output, outputs [55556, 166466] (+ 200 fee = 222,222), payout addresses exact, funding UTXO gone  ([55556, 166466] txid=5c342ecb94e19b45b4728a94ff703f54ec152bdd30580a33fc0829f28546f8d0)

All 49/49 checks passed. Both threshold tails spent in both tiers under real regtest consensus from actual 5-of-7 / 6-of-7 DKG shares; cross-tier, below-threshold and genuine boundary secrets do not open them. One process held the operators, so operator independence, transport, the price round, cohort tails and a real peg are not proved here.
```
