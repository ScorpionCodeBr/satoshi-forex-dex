# SFD Signet prototype — Rust workspace (PHASE1_PLAN.md)

Phase 1 is the smallest end-to-end slice of SFD: one SATUSD vault and
one SATEUR vault on Bitcoin Signet, one oracle, manual roll, no real
value. This workspace holds the Rust vault crate (WP2), the Python
oracle service (WP3), and the Python CLI driver + local ledger
(WP4, dry-run only so far), reusing `simulate.py` as the reference
implementation.

Signet only. No mainnet transaction, no real BTC, no token.

## Layout

```
prototype/
  Cargo.toml                 # workspace
  sfd-vault/                 # WP2: vault terms, CET payouts, MuSig2 keys
    src/
      lib.rs
      terms.rs               # VaultTerms, Currency (WHITEPAPER.md section 3.3)
      cet.rs                 # 301-CET payout grid + manual-roll top-up
      keys.rs                # MuSig2 aggregation (WHITEPAPER.md section 4.1)
      adaptor.rs             # Schnorr adaptor signatures (WHITEPAPER.md section 4.2)
  oracle/                    # WP3: single-oracle attestation (built 2026-12-11)
    oracle.py dlc.py attest.py bip340.py tests/ runs/ README.md RUNBOOK.md
  cli.py lifecycle.py chainview.py tests/ # WP4: lifecycle driver + ledger + read-only chain view (built 2026-12-11, dry-run only)
  runbook.md preflight.py            # WP7: operator runbook + WP5 preflight (drafted 2026-12-12)
  WP1_ENVIRONMENT.md         # Signet environment record (WP1)
  README.md                  # this file
```

## Status (2026-12-10)

- **WP1 environment: green, node not syncing.** All tools present
  (`bitcoind`/`bitcoin-cli` 32.1.0, `cargo`/`rustc` 1.100.1); node
  running, Signet, block 0, 0 peers (structural egress block — see
  `WP1_ENVIRONMENT.md`); wallets `sfd-user` / `sfd-hp` loaded,
  balances 0. **Faucet coins are the WP1 blocker:** the Turnstile
  captcha on the faucets failed repeatedly on 2026-12-10 in the cloud
  browser; do not retry the automated attempts — a human in his own
  browser, or a retry when `signetfaucet.com` is back up. See
  `WP1_ENVIRONMENT.md`.
- **WP2 vault crate done.** `VaultTerms` (integer satoshis,
  `vault_id = sha256(...)`, currency-tagged so a SATUSD vault and a
  SATEUR vault can never collide) and the 301-CET payout grid for
  both prototype vaults reproduce the section 3.3 settlement rows
  within 1 satoshi of `simulate.py`; MuSig2 aggregation is
  order-independent and rejects empty key sets; the manual-roll
  top-up is computed (102,857 sats on the SATEUR vault at −30%,
  exactly the `simulate.py` float 0.00102857 BTC; the new side is
  the floor collateral 171,428, not the user's 171,429 share).
  **Adaptor signatures prototyped 2026-12-10** in
  `sfd-vault/src/adaptor.rs` (7 tests, 36 Rust tests total — same
  code shape as the sibling SATD prototype): both parties
  adaptor-sign the +10% CET of each vault under the MuSig2 aggregate
  key, encrypted under the oracle point; the adaptor signature
  verifies, adapting with the oracle secret yields a valid Schnorr
  signature, and the pair reveals the oracle secret. The SATUSD
  signature does not verify against the SATEUR message (same step,
  different vault id), and a one-satoshi payout move breaks the
  message. The hand-rolled CET builder is done 2026-12-11 in
  `sfd-vault/src/tx.rs` (12 tests): the funding output and the CET
  transactions are built on `rust-bitcoin`, the BIP-341 Taproot
  sighash is computed two ways (the `bitcoin` crate and a hand-built
  preimage, agreeing exactly) and pinned against the BIP 341 wallet
  test vector, and both parties adaptor-sign that sighash under the
  Taproot-tweaked aggregate key — adapting with the oracle secret
  yields a valid key-path witness. The CET size is measured: 137 vB
  unsigned / 154 vB signed for both vaults. A fixture fix along the
  way: the `HP_PK` test constant was not a curve point (same bad
  fixture the SATD run found), corrected to the real 2G and pinned
  by a regression test.

- **WP3 oracle service done 2026-12-11** (`prototype/oracle/`,
  Python stdlib only, 30 offline tests): BTC/USD 1-hour TWAP of
  per-minute medians, EUR/USD median of the ECB daily reference +
  Kraken + Bitstamp live feeds (0.5% discard), BTC/EUR derived, and
  the direct BTC/EUR spot median as the independent cross-check —
  divergence over 0.5% halts the round unsigned. First live round
  2026-12-11 12:08 UTC: TWAP US$ 46,874.73, EUR/USD 1.082300,
  derived BTC/EUR €43,310.29, cross divergence 0.11 bps, signature
  verifies. Verifier hardening 2026-12-12: the window is pinned
  to exactly 3,600 s (a signed 60-second or 24-hour window verified
  before), `signed_at` must satisfy `twap_end <= signed_at <= now`,
  source minimums count distinct known venues, and divergence must
  lie in [0, 50] bps; the producer halts on a non-hour window.
  DLC announcement/attestation landed 2026-12-13 (`oracle/dlc.py`,
  7 tests): signed per-vault announcement (fresh nonce, even-y
  keys) plus the per-outcome reveal `s_m = k + e_m*x`, one reveal
  per nonce ever via a used-nonce registry (two reveals recover
  the oracle key; SATUSD and SATEUR need separate nonces). The
  cross-language pinned vector caught the Rust challenge using
  `Scalar::reduce_from` (`(hash mod (n-1)) + 1`, not BIP 340
  `hash mod n`), shifting every outcome point by exactly `P`
  versus a standard oracle reveal; fixed, Python and Rust now
  agree byte-for-byte. See `oracle/README.md` / `oracle/RUNBOOK.md`.
  Durable nonce burn 2026-12-14 (37 oracle tests): the registry
  write went through a predictable `<registry>.tmp` with no lock
  and no fsync -- a planted symlink there was followed and its
  target overwritten, concurrent attestations could both reveal
  under one nonce, and a power loss could resurrect the pre-burn
  book. The burn now runs load-check-write under an exclusive
  directory flock, writes an exclusive 0600 temp file, fsyncs it,
  renames, and fsyncs the directory; a symlinked registry refuses.
  Attestation recovery 2026-12-14 (38 oracle tests): the burn
  recorded only event/vault/message and a second `attest()` --
  even for the same outcome -- refused, so a crash or lost output
  after the burn, with the nonce secret destroyed as the runbook
  requires, stranded the vault on its refund timelock although
  the oracle had attested (reproduced). The burn now records the
  outcome and the attestation secret (public once revealed;
  never the oracle/nonce secret), re-issuing the same outcome
  returns the identical recorded attestation, and
  `recover_attestation` re-releases it with no secret needed,
  re-verified against the announcement; a substituted recorded
  secret, an outcome whose message does not recompute, a legacy
  burn, and any different outcome all refuse.
  Exclusive key/evidence writes 2026-12-14 (39 oracle tests):
  `keygen` checked `exists()` then wrote the secret with
  `write_text` -- a dangling symlink at the key path read as
  absent and the secret was written through the link, the file
  sat at the umask mode until a later chmod, and a second
  keygen could replace the key just printed for pinning; run
  evidence overwrote on a same-second rerun (all reproduced).
  Creation is now the check (`O_EXCL|O_NOFOLLOW`, 0600 from the
  first byte, fsynced file + directory), evidence takes the
  next free suffix, and loading the secret refuses a symlinked
  or group/other-accessible key file.
- **WP4 lifecycle driver, first slice done 2026-12-11**
  (`cli.py` + `lifecycle.py` + `chainview.py`, 19 offline tests):
  `mint` / `status` / `chain-status` /
  `settle` / `roll` over an append-only, hash-chained JSONL ledger
  that reconstructs every vault state by replay and detects
  tampering on load. Integer math mirrors the Rust crate; settle
  and roll require a signed oracle round passing
  `oracle.verify_round`; the SATEUR −30% roll records the WP6 HP
  top-up of exactly 102,857 sats before any signing. Second slice
  2026-12-12 (26 WP4 tests): attested mint (P0 must equal the
  verified round's price; fixture P0s are labelled, never pass as
  attested), mint/redeem fee accounting at 0.10% each recorded in
  satoshis with the user net (CET split stays gross; fee recipient
  and roll-fee policy stay open), roll-up HP withdraw (55,385 sats
  excess at +30%), and `cli.py cross-check`, the offline WP6
  implied-cross harness over same-round closes. Oracle pinning
  2026-12-12 (30 WP4 tests): `cli.py pin-oracle` fixes the oracle
  key in the ledger; attested operations refuse unpinned ledgers
  and non-pinned signers, re-pinning a different key is refused.
  A spot-window oracle round settles nothing (31 WP4 tests,
  2026-12-12). Party keys must be real, distinct compressed
  secp256k1 points in both the ledger and `VaultTerms::new` --
  identical keys would collapse the 2-of-2 to one party, garbage
  keys have no MuSig2 aggregate (32 WP4 tests,
  2026-12-12); `status` flags legacy mints that break the rule.
  Mint records re-derive on replay 2026-12-13 (42 WP4 tests): the
  hash chain alone let a 10x-inflated collateral/total (chain
  recomputed) settle 2,121,210 sats to the HP out of a 222,222-sat
  vault; vault id/collateral/total/maturity/fee now recompute from
  the terms, `status` flags `mint_record_mismatch_vaults`, and
  settle/roll/cross-check refuse a mismatched vault. Close
  records re-derive too 2026-12-13 (44 WP4 tests): a rewritten
  payout (user 222,222 / HP 0, chain recomputed) replayed cleanly
  and cross-check still passed, and a second hand-appended close
  overwrote the first; CET step/price/payouts, exact split, grid
  deviation, redeem fee, pinned signer and -- for a roll -- the
  top-up/excess figures and successor mint now recompute from
  the mint terms and attested price, `status` flags
  `close_record_mismatch_vaults`, and cross-check / a mismatched
  roll's successor refuse. Pin record and mint provenance
  re-derive too 2026-12-13 (46 WP4 tests): a hand-appended second
  `pin-oracle` replaced the trust root (the last pin won) and an
  attacker's attested mint/settle were accepted, and a fixture
  relabelled attested with an invented funding txid replayed
  clean; now the first pin is the pin, a second/malformed pin
  flags `oracle_pin_mismatch_entries` and every transition
  refuses, and provenance must match the exact shapes `mint()`
  writes. Unknown kinds and extra fields re-derive too
  2026-12-13 (50 WP4 tests): a hand-appended live-mode "transfer"
  replayed invisibly, and so did a mint hand-edited to carry
  "beneficiary" / "live_payout_address" / "private_key" (chain
  recomputed past `append()`'s secret check); unknown kinds flag
  `unknown_record_entries`, known records must carry exactly
  their writer's fields (legacy fee fields may be absent, never
  extra, settlement sub-record included) or flag
  `unaudited_field_entries`, and every transition refuses while
  either exists. Roll-trigger gate 2026-12-13 (52 WP4 tests):
  `roll()` accepted any attested price anytime, so a +1% roll
  one day after minting reset P0/maturity outside the
  whitepaper cycle (7 days, early roll at +-30%) with a
  backdatable successor; now a roll is due only at the trigger
  or at/after maturity, the successor cannot predate the
  attestation, close re-derivation flags a hand-appended early
  roll, and settle stays anytime (section 4.1 redeem).
  Preflight ledger soundness 2026-12-13 (54 WP4 tests):
  `preflight.py` judged the ledger on its hash chain alone, so a
  hand-appended live-mode "transfer" (chain recomputed) passed
  the WP5 gate while every transition refused the ledger; the
  ledger check now requires every `status()` flag empty and
  names the flags when it blocks. Funding-gate identity
  2026-12-13 (58 WP4 tests): the same funded address in both
  wallet roles read ready with half the coins, an empty or
  single-wallet mapping was vacuously ready, and the preflight
  trusted the claimed `ready` flag; the gate now requires
  exactly `sfd-user` + `sfd-hp` at two distinct checksum-valid
  Signet `tb1` addresses, refuses confirmed-spent-above-funded
  payloads, and re-derives readiness from the figures.
  Funding-payload consistency 2026-12-13 (61 WP4 tests): a
  payload claiming the full need in zero transactions / zero
  funded outputs read ready, txo counts could be missing, the
  mempool could spend more than ever funded the address, and
  the preflight accepted the same address in both roles or an
  invented source; sums now need their outputs and
  transactions, spends cannot exceed the funding that could
  pay for them (confirmed, and with mempool together), the
  balance cannot exceed total supply, and the preflight
  re-derives each role's WP1 address, exact need, and known
  endpoint. Cross-endpoint corroboration 2026-12-13 (64 WP4
  tests): the first valid endpoint answer used to decide, so one
  endpoint claiming the full need green-lit WP5 while the other
  -- never asked -- reported an empty wallet; every endpoint is
  asked now, the lowest confirmed figure decides, per-endpoint
  figures travel in `sources`, and the preflight re-derives that
  minimum. Full-corroboration gate 2026-12-13 (67 WP4 tests):
  silence did not block -- one endpoint claiming the full need
  while the other errored still read ready, against the plan's
  "never depend on one" mitigation; a lone answer now reports
  balance and shortfall but never reads ready, duplicate
  endpoint labels/bases are refused, and the preflight
  re-derives that `sources` covers every known endpoint.
  Strict JSON load 2026-12-13 (68 WP4 + 31 oracle tests): the
  parser was last-wins on duplicate names, so a ledger line
  hiding `"kind": "transfer"` before the real pin loaded as the
  pin, and a used-nonce registry with an empty book written
  second loaded empty -- un-burning a nonce toward a second,
  key-recovering reveal (both reproduced); ledger lines, CLI
  attestation files, and the registry now refuse duplicate
  names at any depth and NaN/Infinity, and the registry must
  match its writer's exact shape with canonical nonce keys.
  Strict parsing at every remaining boundary 2026-12-13
  (69 WP4 + 33 oracle tests): endpoint payloads, exchange
  feeds, the oracle key file, and `attest verify` still parsed
  last-wins -- a funded second `"chain_stats"` read ready at
  exactly 241,111 sats, `{"last": NaN}` poisoned the median
  into a NaN fallback, a duplicated `"secret_hex"` signed
  under the last secret (all reproduced); all now parse
  strictly, the ECB parser requires exactly one dated and one
  USD cube, and the canonical signers refuse to emit NaN.
  Oracle-artifact exact shape + ECB freshness 2026-12-13
  (69 WP4 + 35 oracle tests): `ecb_reference_date` was carried
  but never judged, so a signed round anchored to a 2015 (or
  null, or garbage) ECB reference verified clean, as did extra
  fields and invented/overlapping discarded venues; the DLC
  announcement likewise accepted extra fields, a missing
  `event_id`, `announced_at` at/after maturity, and uppercase
  hex that `attest`/the nonce registry compare against
  lowercase (all reproduced). Rounds and announcements must
  now match their writer's exact canonical shape, source books
  must be consistent, and the ECB date must be real and within
  7 days of signing (TARGET working-day publication; longest
  ordinary gap is Easter at 5 days) -- the producer halts on a
  stale reference. `attest` refuses non-integer outcomes
  instead of truncating them.
  Durable exclusive append 2026-12-14 (73 WP4 tests): the append
  itself was a buffered `open("a")` with no lock and no fsync,
  so two CLI processes from the same snapshot both appended the
  same `seq` on the same `prev_hash` and forked the chain until
  the ledger no longer loaded, a dangling symlink at the ledger
  path was followed, and a power loss could drop the last entry
  (all reproduced); append now flocks the ledger directory,
  re-reads disk and refuses from stale state, writes one
  `O_APPEND|O_NOFOLLOW` line (new ledger 0600), and fsyncs file
  and directory before claiming the entry.
  Preflight path-shape gate 2026-12-14 (74 WP4 tests):
  `preflight.py` judged the oracle key and ledger with
  `exists()` + `stat()`, which follow links -- a symlink to a
  0600 key passed while `load_secret` refuses it
  (`O_NOFOLLOW`), a FIFO at 0600 passed while the signer would
  block on it, and a dangling symlink at the ledger path read
  as "absent" while the first append refuses it (all
  reproduced); both checks now `lstat` and refuse symlinks and
  non-regular files.
  Corroborated UTXO view 2026-12-14 (75 WP4 tests): the chain
  view read balances only, so the corroborated source
  `funding_psbt`'s gate names for its inputs did not exist and
  outpoints could only be copied by hand from an explorer
  (reproduced); `cli.py chain-utxos` now asks every endpoint
  for stats + UTXO set, requires the confirmed set to sum and
  count exactly to that endpoint's own balance and all
  endpoints to agree on it exactly, derives the scriptPubKey
  from the address, reports mempool UTXOs (intersection) without
  counting them, and refuses an outpoint claimed by both
  wallets. Live: both wallets corroborated at 0 sats, exit 3.
  Corroborated transaction view 2026-12-14 (78 WP4 tests): WP5
  must verify every txid and that the funding output is still
  unspent before a CET/refund broadcast, but no tool read a
  transaction (`chain-tx` was not a command; reproduced);
  `cli.py chain-tx <txid> [--require-unspent-vout 0]` now asks
  every endpoint for tx + outspends + tip, re-derives the fee
  (inputs minus outputs) and confirmations (tip minus block
  height plus one), and reads ready only when all endpoints
  agree exactly, the tx is confirmed, and the named output is
  unspent (mempool spends count as spent). Live: a real Signet
  tx at tip 335117 corroborated by both endpoints, exit 0;
  SFD wallets still 0 sats. Expected-output binding 2026-12-14
  (79 WP4 tests): `--expect-vout/--expect-script/
  --expect-value-sats` (all three together) binds one output to
  the agreed script and value, so a confirmed output 0 paying a
  different Taproot program or 2*C minus a sat is corroborated
  but never ready. Exact output-set binding 2026-12-14 (80 WP4
  tests): one bound output was not the agreed transaction -- a
  CET with the user payout exact and the HP payout diverted read
  ready (reproduced); repeatable `--expect-output
  VOUT:SCRIPT:VALUE_SATS` must now name every output exactly
  (same count, all vouts, each script/value), so a diverted
  second payout or an unnamed extra output is never ready. Use
  it for CET/refund/roll and funding-with-change acceptance.
  Exact input-set binding 2026-12-14 (81 WP4 tests): exact
  outputs did not say the agreed coins were spent -- a CET
  paying both payouts exactly from an unrelated UTXO, or from
  the funding outpoint plus an extra 100,000-sat input burned
  into the fee, read ready (both reproduced); repeatable
  `--expect-input VIN:PREV_TXID:PREV_VOUT:SCRIPT:VALUE_SATS`
  must now name every input exactly (same count, all vins and
  outpoints, each prevout script/value), so a wrong or unnamed
  extra input is never ready and the fee is pinned. Pair it
  with `--expect-output` for WP5 acceptance.
  Header binding 2026-12-14 (82 WP4 tests): exact inputs and
  outputs did not say the agreed timing held -- a refund
  spending the funding outpoint and paying both sides exactly
  under locktime 0 with a final sequence (which disables
  nLockTime) instead of the maturity locktime + `0xfffffffe`
  read ready, an early unwind at par (reproduced);
  `--expect-version` / `--expect-locktime` / repeatable
  `--expect-sequence` (once per input, complete set) now bind
  the header exactly (version 2; locktime 0 + final sequences
  funding/CET/roll; maturity + `0xfffffffe` refund), so an
  early refund or RBF-signalling funding/CET is never ready.
  UTXO chronology 2026-12-14 (83 WP4 tests): the corroborated
  UTXO read never asked for the tip, so a "confirmed" faucet
  UTXO at height 999,999,999 read ready on both endpoints
  (reproduced); `chain-utxos` now also asks every endpoint for
  its tip height and fails that endpoint when a confirmed UTXO
  sits above it, reporting per-endpoint `tip_heights`. Live:
  both endpoints at tip 335141, wallets corroborated at 0
  sats, exit 3. Block identity binding 2026-12-14 (84 WP4
  tests): chronology did not say the blocks were the same
  blocks -- one faucet tx confirmed at two heights, and two
  UTXOs at one height under two hashes, read ready on both
  endpoints (reproduced); one height is now one (hash, time)
  and one txid one status, bound within a UTXO set, across
  both wallets, and between a tx and its spenders, and one
  spender input claimed for two outputs refuses. Live: both
  endpoints at tip 335144, wallets corroborated at 0 sats,
  exit 3. Dry-run only:
  no transaction is built, signed, or broadcast (`--broadcast` is
  refused); funding and on-chain settlement are WP5, still gated
  on faucet coins.
- **WP5 funding PSBT builder done 2026-12-13**
  (`sfd-vault/src/tx.rs::funding_psbt`, 5 tests):
  the unsigned funding transaction as a BIP 174 PSBT, built
  offline so WP5 starts at signing once faucet coins arrive. User
  inputs first, then HP; output 0 fixed as the funding output
  (`2 * C` to the vault Taproot key, the CET outpoint); each side
  covers its own collateral plus its own explicit fee share (a
  short side is refused even if the other overfunds), the same
  UTXO offered twice is refused, dust change (P2WPKH 294 /
  P2WSH/P2TR 330 sats) and change into the vault key are refused,
  every input carries its `witness_utxo` for the two wallets to
  sign their own inputs, final sequence (no RBF — a replacement
  would invalidate the pre-signed CETs). A zero total fee is
  refused (one side may pay zero if the other covers). Signs and
  broadcasts nothing; WP5 on chain still waits for faucet coins.
- **Received funding-PSBT verification done 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_funding_psbt`, 2 tests — 67 Rust
  total): the CET set, refund, and roll had secret-free receiving
  gates, but the funding PSBT — the first thing either wallet
  signs — had none. The expected PSBT is re-derived from the
  agreed terms, inputs, change scripts, and fee shares and the
  received PSBT must equal it exactly (unsigned transaction, each
  input map only the agreed `witness_utxo`, empty output maps, no
  extra global fields); redirected or shaved change, an extra
  output, RBF sequence, swapped inputs, an inflated witness UTXO,
  a `SIGHASH_SINGLE` type, and unknown key-values are refused.
  Pre-signing gate: both parties verify the same unsigned PSBT,
  then each signs its own copy. Limit: it proves the PSBT spends
  the supplied UTXOs exactly, not that they exist or are unspent —
  take your own inputs from your own wallet or the corroborated
  chain view, never from the received PSBT.
- **Terms-bound CET completion done 2026-12-13**
  (`sfd-vault/src/tx.rs::complete_cet`, 1 test — 68 Rust total):
  completion was the one completer not bound to the agreement —
  it took no terms and checked only internal consistency, so a
  CET pre-signed at ten times the agreed fee, an edited payout
  record, or the other vault's CET between the same parties
  completed as happily as the agreed one. It now re-derives the
  grid row, agreed fee capped at the HP share, the step's oracle
  outcome point, and the rebuilt CET for the agreed funding
  outpoint/output before attaching the witness, mirroring
  `complete_signed_refund`. The regtest example completes through
  the bound signature.
- **Per-party roll signing done 2026-12-13**
  (`sfd-vault/src/tx.rs::sign_roll_as_party` /
  `sign_roll_withdraw_as_party`, 2 tests — 70 Rust total): the
  roll signers held both secrets, so the real two-party exchange
  had no code path. Each party now signs only its own inputs of
  a received roll (either order, both shapes), after the
  transaction is re-derived from the agreed terms and shape —
  a shaved or redirected reopened/withdrawal output is refused
  before signing, the secret must match the claimed role's key
  in the terms, own inputs must arrive unsigned, and a
  counterparty witness already present must verify first. The
  completed roll passes the secret-free verification gate.
- **Two-party setup co-signing done 2026-12-13**
  (`sfd-vault/src/tx.rs::begin_vault_signing` /
  `VaultSigningSession::sign` / `aggregate_vault_signatures`,
  3 tests — 73 Rust total): `presign_all_cets` + `sign_refund_tx`
  held both party secrets in one process, so the real setup
  exchange had no code path. Each party now sessions with only
  its own secret (role-checked; funding output, oracle parity,
  refund parameters validated first), exchanges 302 public
  nonces (301 CET steps + refund) and partial signatures, and
  either side aggregates with no secrets — every partial
  verified by party and step, copied/repeated/truncated nonce
  sets and forged or misattributed partials refused, result
  passed through `verify_presigned_cets` +
  `verify_signed_refund` before return. `sign` consumes the
  session, so secret nonces sign exactly once; the seed must be
  fresh secret randomness per session.
- **Setup wire/storage encoding done 2026-12-13**
  (`sfd-vault/src/tx.rs::encode_vault_pubnonces` /
  `decode_vault_pubnonces`, `encode_vault_partial_signatures` /
  `decode_vault_partial_signatures`, `encode_presigned_setup` /
  `decode_presigned_setup`, 3 tests — 76 Rust total): the
  nonces, partials, and aggregated pre-signed set existed only
  in-process, so the exchange could not cross machines and the
  grid could not be persisted before funding (a restart after
  funding would lose every CET, leaving only the refund
  timelock). Exact-length `SFD1` binary bound to vault and party
  role (nonces 19,970 bytes, partials 9,702, pre-signed setup
  19,796); wrong vault/role, kind confusion, truncation,
  trailing bytes, invalid/repeated nonces, and out-of-range
  partials refused. The stored setup keeps only the 301 adaptor
  signatures + refund signature and public rebuild parameters;
  decoding rebuilds from the terms and returns only after
  `verify_presigned_cets` + `verify_signed_refund` accept, so
  swapped/corrupted signatures and header tampering refuse at
  load. Whole exchange tested as bytes only; attested CET and
  refund complete from the reloaded set. No secret material.
- **Final funding-transaction verification done 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_final_funding_tx`, 2 tests — 78
  Rust total): the unsigned PSBT had a receiving gate, but the
  finalized transaction coming back from two wallets'
  `walletprocesspsbt` + `combinepsbt` + `finalizepsbt` had none —
  a redirected change or 1-sat fee shave there moves the txid off
  the outpoint the CET grid and refund were pre-signed against.
  Secret-free: agreed tx re-derived, witness-stripped received tx
  must equal it exactly, and every witness must spend its agreed
  UTXO under a full-commitment sighash (P2WPKH `[DER||0x01,
  pubkey]` low-S over BIP 143; P2TR one 64-byte
  `SIGHASH_DEFAULT` over BIP 341). Weaker sighash bytes and other
  witness programs (P2WSH) refused by name; unsigned/half-signed,
  RBF sequence, swapped witnesses, foreign pubkey refused.
- **Completed-CET verification done 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_completed_cet`, 1 test — 79 Rust
  total): `complete_cet` gated the CET it completes itself, but a
  finalized settlement arriving as raw hex from the counterparty
  had no gate — neighbouring step, 1-sat fee shave, redirected
  payout, or a 65-byte explicit-sighash witness would surface only
  at consensus, or settle at a price the oracle never attested.
  Secret-free: agreed CET re-derived from terms, attested step,
  funding outpoint, and agreed fee (capped at the HP share, zero
  refused); witness-stripped received tx must equal it exactly;
  witness exactly one 64-byte `SIGHASH_DEFAULT` signature verifying
  under the tweaked aggregate key.
- **Completed-refund verification done 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_completed_refund`, 1 test — 80 Rust
  total): the last broadcast-ready artifact without a secret-free
  receiving gate. The completed refund is meant to survive storage
  and cross machines, broadcast when the oracle has gone silent;
  an earlier locktime, the final sequence disabling `nLockTime`, a
  redirected output, or a shaved satoshi in a stored copy would
  surface only at consensus — or as an early unwind. Secret-free:
  agreed refund re-derived from terms, funding outpoint, locktime
  and fee shares (zero total refused); witness-stripped received tx
  must equal it exactly; witness exactly one 64-byte
  `SIGHASH_DEFAULT` signature verifying under the tweaked aggregate
  key. Limit: proves the agreed refund, not unspent funding or a
  passed locktime.
- **Funding-pair gates done 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_funding_psbt_pair` +
  `verify_final_funding_tx_pair` over `VaultFundingPlan`, 1 test —
  81 Rust total): both vaults are funded from the same two
  wallets, but each leg was gated in isolation, so one wallet UTXO
  offered to both vaults passed every gate twice yet only one
  funding tx could confirm — the other vault's CET grid would
  spend an outpoint that never exists. Each leg still passes its
  own gate; the pair must be distinct vaults/transactions, share
  no input, and neither leg may chain on the other's outputs.
- **Setup-pair gate done 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_presigned_setup_pair`, 1 test —
  82 Rust total): each pre-signed setup was gated in isolation, so
  both vaults announced under one oracle nonce verified twice —
  yet settling both reveals two attestation secrets under one `k`
  with different challenges (the outcome message binds the vault
  id) and recovers the oracle key. The pair must now be distinct
  vaults under one oracle key with distinct oracle nonce points
  and distinct funding outpoints (the same funding transaction at
  two vouts stays legitimate), each leg re-verified against its
  own terms, before either funding broadcast.
- **Terms self-consistency done 2026-12-13**
  (`sfd-vault/src/terms.rs::VaultTerms::validate`, 3 tests —
  85 Rust total): `VaultTerms` fields are public, so the agreed
  SATUSD economics with `collateral_sats` doubled passed funding,
  refund, and the CET grid — funding output 444,444 sats instead
  of 222,222, user +10% share unchanged at 101,010, HP share
  121,212 → 343,434, the proposer keeping the invented excess; a
  fake `vault_id` and a moved `maturity` passed too. Every
  builder, signer, and gate now re-derives collateral, maturity,
  and vault id from the defining fields first, and
  `VaultTerms::new` refuses collateral past half the 21M BTC money
  cap (previously truncated into `u64`) and maturity overflow.
- **Pubnonce-pair gate done 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_pubnonce_pair`, 1 test —
  86 Rust total): every nonce check stopped at one vault, so the
  HP's SATUSD round-1 nonce set handed verbatim to the user's
  SATEUR session was partial-signed without refusal (reproduced).
  Both WP5 setups share the same two party keys, and one secret
  MuSig2 nonce signing both legs solves for that party's secret
  key. All four round-1 sets (user and HP, both vaults) must now
  be pairwise distinct before either session signs — the
  setup-pair gate runs after the partials are exchanged, too
  late to stop the leak.
- **WP5 pair-identity gate done 2026-12-13**
  (`sfd-vault/src/tx.rs::check_wp5_pair`, shared by the funding,
  setup, and pubnonce pair gates, 1 test — 87 Rust total): the
  pair gates checked only that the vault ids differ, so a second
  SATUSD vault (same parties, created one second later) paired
  with the first and passed (reproduced) — SATEUR would never be
  built and the WP6 cross would have no euro leg. A SATEUR leg
  naming a different HP, or the parties swapped, passed too.
  Every pair gate now requires one USD vault and one EUR vault
  naming the same user and HP keys, in either order.
- **Roll-pair gate done 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_signed_roll_pair` over
  `VaultRollPlan`, 1 test — 88 Rust total): the received-roll
  gates judged each leg alone, so the same HP top-up UTXO
  offered to both rolls passed both (reproduced — the
  103,256-sat SATEUR top-up at roll fee 200 is the exact
  SATUSD top-up at roll fee 7,818), yet only one roll could
  confirm. Both legs naming one CET txid, and a top-up chained
  on the sibling roll, passed too. Both legs are now judged
  together: each passes its own gate (mixed top-up/withdrawal
  pairs included), the pair is the WP5 pair, no shared input
  outpoint, no chained leg.
- **Completed-pair gates done 2026-12-14**
  (`sfd-vault/src/tx.rs::verify_completed_cet_pair` over
  `VaultCetPlan` and `verify_completed_refund_pair` over
  `VaultRefundPlan`, 1 test — 89 Rust total): the completed-CET
  and completed-refund gates judged each leg alone, each
  re-deriving from a claimed funding outpoint and output it
  cannot prove exist on chain, so one shared outpoint offered
  to both vaults passed twice under each vault's own funding
  value (reproduced — both +10% CETs and both refunds spending
  it verified clean), yet only one leg of each pair could
  confirm. Both exits are now judged together: each leg passes
  its own gate, the pair is the WP5 pair, no shared input
  outpoint, no chained leg; the same funding transaction at two
  vouts stays legitimate.
- **Funding+setup pair gates done 2026-12-14**
  (`sfd-vault/src/tx.rs::verify_funding_psbt_setup_pair` +
  `verify_final_funding_setup_pair`, 1 test — 90 Rust total): the
  funding pair gate never saw the setups and the setup pair gate
  accepted any distinct outpoints, so a SATUSD grid pre-signed
  against the SATEUR funding output (and vice versa) passed every
  gate (reproduced). Both vaults share one aggregate key, so the
  swapped output carries the right script — only the amount
  differs (222,222 vs 240,000 sats) — and the BIP 341 sighash
  commits to the prevout amount, so every CET and the refund
  would fail at consensus with the collateral locked and no
  protocol exit. The combined gates run the funding pair gate,
  bind each setup to output 0 of its own leg's funding
  transaction, and run the setup pair gate against the funding
  plans' terms, at both the PSBT (pre-signing) and finalized
  (pre-broadcast) stages.
- **Completed-CET+roll pair gate done 2026-12-14**
  (`sfd-vault/src/tx.rs::verify_completed_cet_roll_pair`, 1 test
  — 91 Rust total): the completed-CET pair gate never saw the
  rolls and the roll pair gate accepted any distinct CET txids,
  so rolls naming each other's CET, a roll built for a different
  step, or a roll assuming a different CET fee passed every gate
  (reproduced). Both vaults pay the same two payout scripts —
  only amounts differ, and the BIP 341 sighash commits to
  prevout amounts, so such a roll fails at consensus after
  settlement with the pair unrolled. The combined gate runs the
  completed-CET pair gate, binds each roll leg to its own leg's
  completed CET (same vault, step, CET fee, exact txid), and
  runs the roll pair gate, before either CET is broadcast.
- **Signed-roll+reopened-setup pair gate done 2026-12-14**
  (`sfd-vault/src/tx.rs::verify_signed_roll_setup_pair`, 1 test
  — 92 Rust total): a roll is the reopened vault's funding
  transaction (output 0 is the new `2 * C` aggregate output),
  but the roll pair gate never saw the reopened setups and the
  setup pair gate accepted any distinct outpoints, so reopened
  grids pre-signed against each other's roll output, or
  against the withdrawal output, passed every gate
  (reproduced). Both reopened vaults share one aggregate key —
  only amounts differ (202,020 vs 218,180 sats at +10%) — and
  the BIP 341 sighash commits to prevout amounts, so every
  reopened CET and refund would fail at consensus with the
  rolled collateral locked and no protocol exit. The combined
  gate runs the roll pair gate, binds each reopened setup to
  output 0 of its own leg's roll, and runs the setup pair gate
  against the reopened terms the rolls re-derive, before
  either roll is broadcast.
- **Cross-generation oracle-nonce freshness gate done
  2026-12-14** (`sfd-vault/src/tx.rs::verify_signed_roll_setup_pair_fresh`,
  1 test — 93 Rust total): the setup pair gate compares only
  the two reopened legs, so a reopened vault re-announcing the
  settled generation's oracle nonce point passed every gate
  (reproduced). Settling it would reveal a second attestation
  secret under one nonce — the outcome message binds a
  different vault id, so the challenges differ — recovering
  the oracle key; the WP3 used-nonce registry would instead
  refuse the second reveal and strand the reopened vault on
  its refund timelock. The fresh gate takes every earlier
  generation's announced nonce points, refuses any repeat in
  either reopened leg, then runs the roll+setup pair gate,
  before either roll is broadcast.
- **Cross-generation party-pubnonce freshness gate done
  2026-12-14** (`sfd-vault/src/tx.rs::verify_pubnonce_pair_fresh`,
  1 test — 94 Rust total): the pubnonce pair gate compares only
  the four sets of one generation, so the settled generation's
  round-1 message replayed into the reopened setup (restored
  backup, reused seed, counterparty handing back the old set)
  passed every gate (reproduced in the test). The reopened CETs
  bind a different vault id and sighashes, so the second
  partial under one secret MuSig2 nonce would solve for that
  party's secret key. The fresh gate takes every earlier
  generation's round-1 nonces, refuses any repeat and any
  malformed registry entry, then runs the pubnonce pair gate,
  before either reopened session signs.
- **Fresh-pair oracle-nonce freshness gates done 2026-12-14**
  (`sfd-vault/src/tx.rs::verify_presigned_setup_pair_fresh` +
  `verify_funding_psbt_setup_pair_fresh` +
  `verify_final_funding_setup_pair_fresh`, 1 test — 95 Rust
  total): oracle-nonce freshness sat only on the WP6 roll path,
  so a brand-new pair opened after the previous one settled
  without rolling, re-announcing the settled vault's oracle
  nonce, passed the setup pair gate and both funding+setup pair
  gates (reproduced in the test). Settling it would reveal a
  second attestation secret under one nonce and recover the
  oracle key, or strand the vault on its refund timelock. The
  fresh gates take every earlier generation's announced nonce
  points, refuse any repeat in either leg, then run their
  stage's pair gate — at setup, before either wallet signs, and
  before either funding transaction is broadcast. The roll gate
  shares the same reuse check.
- **Backdated reopened vault refused 2026-12-14**
  (`sfd-vault/src/tx.rs::reopened_terms`, 1 test — 97 Rust
  total): `reopened_created_at` is not committed in the roll
  transaction and was checked only for a fresh vault id, so a
  roll could reopen the vault in 1985 (reproduced in the
  test); its maturity and a refund locktime one second after
  it pass the refund gate decades in the past, making the
  reopened refund broadcastable the moment the roll confirms.
  The successor now cannot predate the settled vault's
  creation, and inside the +-30% band — where a roll is due
  only at maturity — cannot be created before maturity
  either, mirroring the Python ledger's successor/roll-due
  gates. Trigger steps stay early-rollable.
- **Refund locktime ceiling done 2026-12-14**
  (`sfd-vault/src/tx.rs::refund_tx`, same test extended — 97
  Rust total): the maturity gate bounded the locktime only
  from below, so a locktime ten years past maturity built,
  co-signed, and verified (reproduced in the test) — with a
  silent oracle both collaterals would stay locked for a
  decade, the refund being the only exit. The locktime must
  now sit in (maturity, maturity + 7 days], one more vault
  cycle; maturity plus a grace day stays the natural shape.
- **Refund locktime bound to maturity done 2026-12-14**
  (`sfd-vault/src/tx.rs::refund_tx`, 1 test — 96 Rust total):
  only a zero `refund_locktime` was refused, so a locktime at or
  before maturity — or a block height the chain had already
  passed — built, co-signed, and verified (reproduced in the
  test), making the refund broadcastable from funding and
  letting the losing party unwind at par instead of settling.
  The locktime must now be a Unix timestamp strictly after
  `terms.maturity` (dlcspecs: well after the expected
  attestation); height locktimes refuse outright, since no
  height can be proven offline to sit after maturity. The gate
  sits in `refund_tx`, so signing, received-refund
  verification, completion, and setup storage inherit it. The
  regtest rehearsal now runs on mocktime anchored at
  `created_at` with a maturity-plus-one-hour locktime, 36/36
  checks.
- **Bounded, pinned network reads done 2026-12-14**
  (`chainview.py`, `oracle/oracle.py`, `scripts/check_signet_env.py`;
  70 WP4 + 36 oracle tests): all three fetchers followed redirects
  and read unbounded — another host could answer as the named
  endpoint/venue and a 5 MiB body buffered whole (reproduced; live
  bodies 272 B / 57,176 B / 6 B, no redirects). Redirects refuse,
  final URL must match the URL asked, chunk-read caps (64 KiB /
  1 MiB / 64 B) plus a total deadline against slow-drip, invalid
  UTF-8 refuses. Both endpoints still corroborate both wallets at
  0, shortfall 241,111 each.
- **Refund transaction built 2026-12-13**
  (`sfd-vault/src/tx.rs::refund_tx` + `sign_refund_tx`, 4 tests —
  45 Rust total): the DLC liveness leg the CETs cannot provide. If
  the oracle never attests, no CET can be completed, so each vault
  is co-signed at setup with a plain MuSig2 refund returning
  exactly `C` per side (SATUSD 111,111 / SATEUR 120,000 sats, minus
  each side's explicit fee share; dust outputs refused),
  timelocked to a caller-chosen `refund_locktime` well after the
  expected attestation (zero refused then; bound to maturity
  2026-12-14, see above). Input sequence is
  `0xFFFFFFFE` (`ENABLE_LOCKTIME`) — a final sequence would disable
  `nLockTime` and make the refund broadcastable immediately. The
  signature verifies at setup with no oracle secret, moving the
  locktime earlier invalidates it, signed size 154 vB like a CET.
  Both parties must hold the signed refund before funding is
  broadcast.
- **CET completion built 2026-12-13**
  (`sfd-vault/src/tx.rs::complete_cet`, 2 tests — 51 Rust total):
  a pre-signed CET plus the oracle's revealed attestation secret
  becomes the broadcast-ready transaction (key-path witness
  attached, verified against the tweaked aggregate key and the
  BIP-341 sighash; +10% SATUSD CET at a 200-sat fee measures
  154 vB, user 101,010 / HP 121,012 sats). Wrong-outcome secrets,
  a non-vault funding script, an already-signed CET, and
  zero-fee/below-dust CETs (the floor) are refused fail-closed.
  Broadcasts nothing; WP5 on chain still waits for faucet coins.
- **Received-set verification built 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_presigned_cets`, 2 tests — 53 Rust
  total): the party receiving the pre-signed CET set verifies it
  with no secrets before funding — exactly 301 steps in order,
  payouts equal to the grid rows, fees equal to the agreed fee
  capped at the HP share, adaptor points equal to each step's
  oracle outcome point, transactions equal to the rebuilt CETs,
  funding output this vault's own for exactly `2 * C` sats, every
  adaptor signature verified. A 300-CET set, swapped neighbours,
  one-satoshi payout/fee/output tampering, a neighbouring step's
  point or signature, and an odd-y announced oracle key are all
  refused.
- **Received-refund verification built 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_signed_refund`, 2 tests — 55 Rust
  total): the party receiving the co-signed refund verifies it
  with no secrets before funding — funding output this vault's own
  for exactly `2 * C` sats, transaction byte-equal to the rebuilt
  refund for the agreed locktime/fee shares, signature verified
  against the tweaked aggregate key. Earlier locktime, moved fees,
  final sequence, another script's funding, wrong outpoint, and
  the other vault's signature are refused.
- **Refund completion built 2026-12-13**
  (`sfd-vault/src/tx.rs::complete_signed_refund`, 2 tests — 57 Rust
  total): verify-then-witness for the refund, mirroring
  `complete_cet` — the regtest example previously hand-attached
  the witness with no verification. Zero total fee (non-relaying),
  earlier agreed locktime, and one-satoshi redirects are refused;
  locktime/sequence/outputs are preserved (154 vB signed). The
  regtest example now completes through this function.
- **Terms binding built 2026-12-13** (`sfd-vault/src/tx.rs`,
  2 tests — 59 Rust total): funding builders refuse an internal
  key that is not the MuSig2 aggregate of the terms' party keys,
  and CET/refund signing refuses swapped or foreign signer secrets
  and a funding output that is not this vault's `2 * C` Taproot
  output — previously both trusted caller-supplied keys/outputs.
  `verify_presigned_cets` is exported from the crate root.
- **Roll builder/signer built 2026-12-13**
  (`sfd-vault/src/tx.rs::roll_tx`/`sign_roll_tx`, 2 tests — 61 Rust
  total): the WP6 roll transaction was previously hand-built and
  hand-signed in the regtest example, fee implicit in the funded
  top-up amount, panic on a short top-up. The library builder
  re-derives the payout row and reopened terms and requires the
  top-up UTXO to carry exactly the satoshis still needed after
  both payout inputs and the explicit roll fee (WP6: 103,256);
  one satoshi off, wrong top-up script, reused CET outpoint, zero
  roll fee, same vault id, and the no-top-up withdrawal shape are
  refused. The regtest example now rolls through the library
  (25 checks pass). `funding_psbt`/`FundingInput` exported from
  the crate root too.
- **Withdrawal-roll builder/signer built 2026-12-13**
  (`sfd-vault/src/tx.rs::roll_withdraw_tx`/`sign_roll_withdraw_tx`,
  2 tests — 63 Rust total): the shape `roll_tx` refused. At the
  +30% trigger (step 160) the payout outputs (user 92,308, HP
  147,492 net of the 200-sat CET fee) fund the reopened vault
  (184,614) plus one HP withdrawal of exactly 54,986 sats (gross
  excess 55,385 + user rounding excess 1 - 200 CET fee - 200 roll
  fee), derived never caller-supplied. Top-up shape, zero roll
  fee, dust withdrawal, CET fee above the HP share, off-grid step,
  and swapped/foreign signers refused.
- **Received-roll verification built 2026-12-13**
  (`sfd-vault/src/tx.rs::verify_signed_roll`/
  `verify_signed_roll_withdraw`, 2 tests — 65 Rust total): the
  secret-free gate before broadcast that the CET set and the
  refund already had. The witness-stripped transaction must equal
  the rebuilt roll for the agreed terms/step/CET txid/fees/top-up
  or withdrawal, and every witness must be exactly one 64-byte
  `SIGHASH_DEFAULT` signature verifying against that input's party
  payout key. One-satoshi shaves folded into the fee, redirected
  reopened/withdrawal outputs, swapped user/HP witnesses, unsigned
  inputs, extra witness items, and 65-byte sighash-typed
  signatures refused. `reopened_created_at` is not committed in
  the transaction — agreed out of band, pinned by test.
- **Regtest rehearsal done 2026-12-13**
  (`regtest/rehearse_wp5.py` + `sfd-vault/examples/regtest_cet.rs`,
  36 checks): throwaway regtest bitcoind funds SATUSD (222,222
  sats); consensus rejects the +10% CET adapted with the
  neighbouring step's attestation secret; the attested CET
  confirms at user 101,010 / HP 121,012 sats. SATEUR (240,000
  sats) refund is non-final before its locktime and confirms
  after it at 119,900 sats per side, no attestation. The WP6
  manual roll is rehearsed too: SATEUR settles at step 40
  (−30%) paying user 171,429 / HP 68,371 sats net of the CET
  fee, and the roll transaction spends both payouts plus the HP
  top-up UTXO into the reopened vault (342,856 sats) — gross
  top-up exactly 102,857 sats, HP wallet outlay 103,256 =
  top-up + 200 CET fee + 200 roll fee − the user's 1-sat
  rounding excess. The withdrawal-shape roll is rehearsed too
  (leg 4, 2026-12-13): SATEUR settles at step 160 (+30%) paying
  user 92,308 / HP 147,492 sats net of the CET fee, and the two
  payouts alone fund the reopened vault (184,614 sats) with the
  HP excess leaving as a 54,986-sat withdrawal to the HP payout
  address — gross excess 55,385 + user excess 1 − 200 CET fee
  − 200 roll fee; the example runs the secret-free
  `verify_signed_roll_withdraw` gate before emitting the hex.
  Same test keys, same funding address for
  both vaults (Phase 1 shape). Proves shapes/witnesses under
  real consensus; Signet WP5/WP6 still wait for faucet coins.
- **WP7 runbook drafted 2026-12-12** (`runbook.md` +
  `preflight.py`, 10 offline tests): every command that exists
  today, on-chain WP5/WP6 steps marked PENDING with their exact
  blocker, Phase 2 notes as notes. `preflight.py` is the one-
  command WP5 gate (tools, funding, ledger replay, oracle-key
  presence; fail-closed, exit 0/3). First live run: not ready for
  exactly one reason — both wallets at 0 confirmed sats. WP7
  acceptance (second operator repeats fund/settle/roll) is not
  claimed until WP5/WP6 run on chain.

## Build and test

```bash
cd prototype
cargo test --offline   # 55 tests; dependencies are in the local cargo cache
cargo clippy --offline --all-targets
cargo fmt --check
```

Builds that pull new crates must set `CARGO_TARGET_DIR` under `$HOME`
(e.g. `CARGO_TARGET_DIR=$HOME/.cargo-target/sfd-prototype`): `/tmp`
is a 512 MB tmpfs and a dependency-heavy build exhausts it (see the
SATD evaluation doc). `/usr/local/bin` is ephemeral on this VM —
installs live in `$HOME` (`~/.local/bin`, `~/.cargo/bin`).

## Numbers

Every figure in this workspace comes from `simulate.py` (run
`python3 simulate.py` in the repo root). The Rust code uses integer
satoshis; the Python simulation uses floats and is the reference, not
the implementation.

SATUSD — US$ 100 at BTC/USD 90,000 (P0 9,000,000 cents, C 111,111
sats per side, total 222,222 sats):

| P1 | User | HP |
|---|---|---|
| $81,000 (−10%) | 123,457 | 98,765 |
| $99,000 (+10%) | 101,010 | 121,212 |
| $45,000 (−50%, floor) | 222,222 | 0 |
| $180,000 (+100%, cap) | 55,556 | 166,666 |
| $63,000 (−30%, roll) | 158,730 | 63,492 (top-up 95,238) |

SATEUR — EUR 100 at BTC/EUR 83,333.33 (P0 8,333,333 euro-cents, C
120,000 sats per side, total 240,000 sats):

| P1 | User | HP |
|---|---|---|
| €75,000 (−10%) | 133,333 | 106,667 |
| €91,666.67 (+10%) | 109,091 | 130,909 |
| €41,666.67 (−50%, floor) | 240,000 | 0 |
| €166,666.67 (+100%, cap) | 60,000 | 180,000 |
| €58,333.33 (−30%, roll) | 171,429 | 68,571 (top-up 102,857) |

The CET grid is 301 steps at 0.5% across [0.5x, 2.0x]; the nearest
CET is within half a step of the price — 0.25% at the peg, 0.50% at
the floor (whitepaper section 5.5). One cent-rounding note: BTC/EUR
83,333.33 is the rounded display of 90,000/1.08, so the integer P0
is 8,333,333 euro-cents and the cross implied by the two integer P0s
is 1.08000004, not exactly 1.08 — a 4e-8 artefact, far inside the
0.5% cross tolerance of WP6.
