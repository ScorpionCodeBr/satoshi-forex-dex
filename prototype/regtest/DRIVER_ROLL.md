# WP6 roll driven by the driver itself (v1.0 slice A8)

[Português](DRIVER_ROLL.pt-BR.md)

A3 proved the roll transaction shapes through a Rust example and
A13 proved the keeper's due decision on a chain. Neither ran the
operator driver (`prototype/wp5.py`): its state machine, bound
chain reads, exact top-up PSBT and roll recording had only met
fake UTXOs and stand-in chain views in unit tests, while the
live Signet rolls wait for the 2026-12-22 maturity
(DECISIONS.md section 4 — a dated observation, not a gate).
`rehearse_driver_roll.py` runs the driver's own functions, in
the runbook's order, against a throwaway regtest bitcoind:

```
python3 prototype/regtest/rehearse_driver_roll.py
```

Wallet signing stays the operator step the runbook says it is
(`walletprocesspsbt` in two real Core wallets, combine,
finalize); everything else is the driver: setup, record-funding,
broadcast, confirm-funding, complete, confirm-cet, roll-plan,
topup-setup, record-topup, confirm-topup, roll-setup,
confirm-roll. Its two injected seams are bound to the node,
unweakened: the chain read is `regtest_chain.RegtestTxStatus`,
which applies `chainview.tx_status`'s readiness rules —
complete input/output sets, prevouts bound to the previous
transaction's actual outputs, version, locktime, sequences, an
output still unspent — over one local consensus node
(`corroborated=False` by name; 7 unit tests check that every
rule still refuses), and the broadcast POST is
`sendrawtransaction`. No "ready" stub appears anywhere.

Synthetic prices on exact grid steps, the pinned SATUSD
prototype vault ($100 at $90,000, 111,111 sats per side, each
wallet UTXO 300,000 sats). 33 checks, every amount read back
from the confirmed chain transaction:

1. **Top-up roll at −30% (step 40).** Funding 222,222 to the
   vault plus 188,689 change to each side, fee 400 (200 per
   side). CET user 158,730 / HP 63,292, the 200-sat fee out of
   the HP share. The driver's roll-plan derives the exact HP
   top-up 95,738 = gross 95,238 + 200 CET fee + 300 roll fee;
   its PSBT spends the HP funding change (188,689) into 95,738
   + 92,751 change back + 200 fee. The roll (226 vB) spends
   both CET payouts plus that UTXO into the reopened
   317,460-sat vault, fee 300, all of it the HP's. The
   reopened pre-signed grid is then exercised against the roll
   output: a fresh attestation at par completes its step-100
   CET (158,730 / 158,530) and consensus confirms it — the
   successor is a live vault, not a recording.
2. **Withdrawal roll at +30% (step 160).** CET user 85,470 /
   HP 136,552 net; topup-setup refuses by name; the two payouts
   alone fund the reopened 170,940-sat vault and 50,782 sats
   return to the HP payout script (212 vB), the 300-sat roll
   fee out of the HP excess. The reopened pre-signed refund is
   non-final before its locktime and confirms after it,
   returning 85,370 sats to each side.

Negative controls run against the real chain: a setup whose
UTXO is asserted 100 sats richer than the chain (the 2026-12-15
operator error) refuses before any file exists; confirm-funding
before broadcast and confirm-roll before mining refuse and
leave state unchanged; a second roll-setup refuses.

## Honest limits

One local node is consensus, never the corroborated public
quorum Signet acceptance uses. The test oracle attests
synthetic exact-step prices, not a threshold set or a feed.
Both party keys and both wallets live in this one rehearsal, so
co-signing is not an interactive MuSig2 session between
strangers. The driver's fixed 200/300-sat fees confirm in an
empty regtest mempool, which proves nothing about a fee market
(A12 is that slice) — at 226/212 vB the 300-sat roll fee is
about 1.3–1.4 sat/vB, so a real fee spike still needs the A12
bump path wired into the driver. The driver has no
second-cycle command: the reopened CET and refund above are
consensus checks through the Rust binary and the recorded hex,
labelled as such, not driver commands. Mocktime, regtest coins.
The Signet roll on 2026-12-22 stays a dated observation: if it
fails, A8 reopens. No mainnet, no real funds, no token.
