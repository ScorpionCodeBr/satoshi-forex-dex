# Regtest rehearsal (WP5/WP6)

Signet acceptance is blocked on faucet coins, so
`rehearse_wp5.py` rehearses the exact on-chain legs on a
throwaway regtest bitcoind where coins are free:

1. SATUSD vault funded with 222,222 sats; the step-120 (+10%)
   CET adapted with the neighbouring step-121 attestation
   secret is rejected by consensus, and the correctly attested
   CET confirms paying user 101,010 / HP 121,012 sats.
2. SATEUR vault funded with 240,000 sats; the co-signed
   timelocked refund is non-final before its locktime and
   confirms after it, returning 119,900 sats to each side with
   no oracle attestation.

The Rust side is `sfd-vault/examples/regtest_cet.rs` (test keys
only). Run:

```
python3 prototype/regtest/rehearse_wp5.py
```

Exit code 0 only if all 13 checks pass. This proves the
transaction shapes and witnesses under real consensus rules; it
proves nothing about Signet — WP5 there still needs faucet
coins. No mainnet, no real funds, no token.
