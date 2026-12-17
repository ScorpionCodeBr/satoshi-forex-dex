# Regtest rehearsal (WP5/WP6)

`rehearse_wp5.py` rehearses the exact on-chain legs on a
throwaway regtest bitcoind where coins are free. (When this file
was drafted Signet acceptance was still blocked on faucet coins;
WP5 has since run on Signet, 2026-12-15, block 335268 — the
regtest rehearsal remains the repeatable, free version, and it
has grown legs since: the tier priority window and the floor
settlement, described in the script header.)

1. SATUSD vault funded with 222,222 sats; the step-120 (+10%)
   CET adapted with the neighbouring step-121 attestation
   secret is rejected by consensus, and the correctly attested
   CET confirms paying user 101,010 / HP 121,012 sats.
2. SATEUR vault funded with 240,000 sats; the co-signed
   timelocked refund is non-final before its locktime and
   confirms after it, returning 119,900 sats to each side with
   no oracle attestation.
3. WP6 manual roll: SATEUR settles at step 40 (-30%) paying
   user 171,429 / HP 68,371 sats net of the CET fee; the roll
   transaction spends both payouts plus an HP top-up UTXO into
   the reopened vault (342,856 sats). Gross top-up exactly
   102,857 sats; HP outlay 103,256 = top-up + 200 CET fee +
   200 roll fee - the user's 1-sat rounding excess.
4. WP6 withdrawal-shape roll: SATEUR settles at step 160 (+30%)
   paying user 92,308 / HP 147,492 sats net of the CET fee; the
   two payouts alone fund the reopened vault (184,614 sats) and
   the HP excess leaves as a withdrawal output of exactly 54,986
   sats = gross HP excess 55,385 + the user's 1-sat rounding
   excess - 200 CET fee - 200 roll fee, paid to the HP payout
   address. The example runs the secret-free
   `verify_signed_roll_withdraw` gate before emitting the hex.

The Rust side is `sfd-vault/examples/regtest_cet.rs` (test keys
only). Run:

```
python3 prototype/regtest/rehearse_wp5.py
```

Run from the repository root; needs `bitcoind`/`bitcoin-cli` on
PATH and the Rust example built (the script says what is missing
rather than passing quietly). Exit code 0 only if every check it
prints passes — the printed count is the authority, not a number
copied into this file, which went stale once already. This proves
the transaction shapes and witnesses under real consensus rules
on a local chain; it proves nothing about live fees, peers,
liquidity or a peg. No mainnet, no real funds, no token.
