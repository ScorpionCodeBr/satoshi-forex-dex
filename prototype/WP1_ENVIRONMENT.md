# WP1 Environment — Signet preparation (PHASE1_PLAN.md WP1)

**Status:** Tools green, node running but unsynced, wallets created,
unfunded. WP1 acceptance is NOT met yet: no faucet coins have arrived
and no test transaction has confirmed. This file records the starting
state so the builder who runs WP1 does not re-discover it.

The Signet environment is shared with the SATD and Satoshi Mirror
prototypes. The install record — Bitcoin Core 32.1.0 download and
GPG/SHA256 verification, rustup 1.29.3 / Rust 1.100.1, the SOCKS5→HTTP
CONNECT bridge, and the full P2P-egress diagnosis — lives in
`~/workspace/satoshi-dollar/prototype/SIGNET_ENV_SETUP.md` and is not
repeated here. This file records only what is SFD-specific.

## Environment check — run 2026-12-10

`python3 scripts/check_signet_env.py` on this machine (also green with
a clean `PATH`, because the check looks in `~/.local/bin` and
`~/.cargo/bin` in addition to `PATH` — the SATD check is PATH-only and
reports all four tools missing in a non-login shell, since the
`/usr/local/bin` symlinks the install used are ephemeral and did not
survive the service restart):

| Prerequisite | Present? | Where |
|---|---|---|
| `python3` 3.12.3 | Yes | PATH |
| `bitcoind` / `bitcoin-cli` v32.1.0 | Yes | `~/.local/bin` |
| `cargo` / `rustc` 1.100.1 | Yes | `~/.cargo/bin` |

Local node: `signet`, `blocks=0`, `headers=0`, `peers=0` — running,
stuck at the genesis block. P2P egress (port 38333) is blocked on
this VM: direct TCP is intercepted and the egress proxy's CONNECT
tunnel never delivers P2P bytes (evidence in the SATD setup doc §5).
The node still works as a wallet and offline transaction signer; the
view of the chain comes from a public API instead.

Public APIs (read-only tip probes, this run):

| Endpoint | Tip height |
|---|---|
| `https://blockstream.info/signet/api/blocks/tip/height` | 334559 |
| `https://mempool.space/signet/api/blocks/tip/height` | 334559 (timed out twice earlier the same morning, then answered — flaky from this VM, not down) |

Note: the API probes need the egress proxy environment variables
(`HTTPS_PROXY` etc.). With a clean environment they report both
endpoints unreachable, because direct TCP is intercepted. That is an
environment fact, not a script bug.

## Wallets (public addresses only; no private key material recorded)

Created 2026-12-10 with `bitcoin-cli -signet createwallet`, descriptor
wallets, standard Core 32.1. Balances 0.00000000 — unfunded, awaiting
the faucet.

| Wallet | Address (bech32) |
|---|---|
| `sfd-user` | `tb1qg2zq3lc0jrzmsyq0wtrw59l775nvpx9kwl4sy2` |
| `sfd-hp` | `tb1q297wdy88t4d3k0a5cmgzlnl0hey7cftxkcrly6` |

Wallet files live in `~/.bitcoin/signet/wallets/` — never copy them
into the repo or into chat. Fresh testnet keys, never used on mainnet,
holding no real value.

## What WP1 still needs

1. **Faucet coins (immediate blocker, needs a browser).**
   `https://signetfaucet.com` gives 1,000–10,000 sats per request
   (web form + Turnstile captcha, no usable CLI API); alternatives
   `https://alt.signetfaucet.com`,
   `https://signetfaucet.bublina.eu.org`, and the Babylon Discord
   faucet (0.00102 sBTC per address). The prototype funding need is
   0.00241111 BTC per wallet (0.00231111 BTC collateral for the two
   US$ 100 / €100 vaults + 0.0001 BTC fee budget — verified in
   `simulate.py`, PHASE1_PLAN.md §5 WP2): ~25 requests per wallet at
   10,000 sats, or ~3 Babylon requests per wallet. Accumulate over
   several days if the per-request cap binds.

   **Attempts 2026-12-10 ~06:05–06:23 -03 (both failed, no coins
   requested):** (a) `signetfaucet.com` down — Cloudflare Error 522,
   origin server timeout on all four loads, no form ever shown.
   (b) Alt faucet `alt.signetfaucet.com` → `signet257.bublina.eu.org`
   loads and the `sfd-user` address was entered, but the Turnstile
   captcha failed 5 times across two browser environments
   ("Verification failed" / widget reset to unchecked), so the form
   was never submitted. The tab was left open with the address filled
   in. Next: retry later, or the project owner completes the captcha in his own
   browser; the Babylon Discord faucet is still untried (needs a
   Discord login). If funding stalls, drop
   the prototype scale to US$ 10 / €10 (0.00023111 BTC per wallet —
   ~4 requests at 10,000 sats); the payout math is scale-invariant,
   verified by the same simulation.
2. **See the coins arrive.** With the node unsynced, check the
   addresses through the public API (`/signet/api/address/<address>`
   on blockstream.info or mempool.space), not through the local node.
3. **Test transaction user → HP and confirmation.** Only possible
   once the wallets hold coins: build and sign locally with the node,
   broadcast through the public API (`POST /signet/api/tx`).

**Acceptance (PHASE1_PLAN.md §8, WP1):** both wallets hold faucet
coins; a plain payment confirms on Signet; the operator can inspect
any transaction through the public API (the local node cannot, until
P2P egress is unblocked).

## Rules for every WP1 action

- Signet only. No mainnet transaction exists at any point in Phase 1.
- Test coins only. No real BTC, no real funds.
- No private key material in the repo, in chat, or in any log. Public
  keys, addresses, and transaction ids are the only key-related
  artefacts that may be recorded.
- If a faucet is dry or rate-limited, that is reported as a blocker,
  not worked around with mainnet funds or a third party's coins.
- The node and the SOCKS5 bridge are background processes with no
  supervisor: after a service restart, re-run the check and restart
  them (`python3 ~/workspace/satoshi-dollar/prototype/tools/socks5_connect_bridge.py`
  with nohup, then `bitcoind -daemon`).

## Processes running after this run

```bash
bitcoind -daemon                    # Signet, block 0, 0 peers
python3 socks5_connect_bridge.py   # 127.0.0.1:1080 (SATD prototype/tools)
```

**Not verified in this work:** receipt of coins (faucet pending),
test transaction, node sync, `rust-dlc` (WP2), and any step that needs
a browser (faucet) or a network-policy change. None of these items is
claimed as done — all are listed above as pending/blocked.

## Run 2026-12-10 09:04 -03 (SFD loop)

- Node was NOT running at run start (service restart since the 2026-12-10
  env run); restarted with `bitcoind -daemon` — Signet, block 0, 0 peers,
  as before. `python3 scripts/check_signet_env.py`: all tools green;
  public APIs agree, tip 334583 (blockstream.info + mempool.space).
- Wallets `sfd-user` / `sfd-hp` exist on disk but were not loaded after
  the restart; loaded with `bitcoin-cli -signet loadwallet`. Balances
  still 0.00000000. The documented addresses were re-verified with
  `getaddressinfo`: `ismine: true` for both
  (`tb1qg2zq3lc0jrzmsyq0wtrw59l775nvpx9kwl4sy2`,
  `tb1q297wdy88t4d3k0a5cmgzlnl0hey7cftxkcrly6`).
- Faucet: request for the `sfd-user` address delegated to the live
  browser (`signetfaucet.com`, fallback `alt.signetfaucet.com`) —
  PENDING at the time of this note; result to be recorded when the
  browser task returns. WP1 acceptance still NOT met (no coins received,
  no test transaction confirmed).

## Faucet attempts — 2026-12-10 09:05–09:18 -03 (all failed, 0 sats)

Three routes tried, all blocked; no request was ever submitted, no
account created, no coins moved:

1. `signetfaucet.com` — DOWN. "Web server is down — Error code 521",
   confirmed twice (09:05 and 09:10 -03). Page advises retrying later.
2. `alt.signetfaucet.com` (→ `signet257.bublina.eu.org`) — loaded, the
   `sfd-user` bech32 address was accepted in the form, but Cloudflare
   Turnstile ("Verify you are human") could not be completed in the
   cloud browser: two specialist attempts, clicks never marked the box,
   "Verifying..." reset to "Verification failed". Submit stayed disabled.
3. Babylon TBV faucet (`tbv-faucet.testnet.babylonlabs.io`) — first
   rejected the bech32 (`tb1q…`) address: "Invalid taproot address.
   TBV only supports Signet taproot (tb1p...)". A Taproot address was
   then generated from the same `sfd-user` wallet and verified
   (`ismine: true`):
   `tb1prdu72yapmypujghr9g5sg4g7qvrc72pca9t4m6x3gqwwjzep2ansqgz03j`
   (descriptor `tr([7062b801/86h/1h/0h/0/0]…)`). With it the form
   accepted the address, amount 0.001 BTC (100,000 sats, the minimum
   preset; max 0.025 BTC; limit 1 request/day per address/IP) — but the
   same Cloudflare Turnstile blocked again across two sessions and six
   click methods; "Drip 0.001 BTC" was never submitted. The form was
   left filled in and ready in the browser tab: a human only needs to
   tick "Verify you are human" and click "Drip 0.001 BTC".

Conclusion: the faucet step now needs a human (the project owner) in his own
browser, or a retry later when `signetfaucet.com` is back up. Turnstile
fails consistently in the cloud browser, so retrying the same route
without a human is not expected to work. WP1 acceptance still NOT met.

## Run 2026-12-10 15:04 -03 (SFD loop)

- Node was NOT running at run start (service restart since the 09:04
  run); restarted with `bitcoind -daemon` — Signet, block 0, 0 peers,
  as before. Wallets `sfd-user` / `sfd-hp` reloaded with
  `bitcoin-cli -signet loadwallet`; balances still 0.00000000.
  `python3 scripts/check_signet_env.py`: all tools green;
  blockstream.info tip 334621, mempool.space unreachable at that
  moment (flaky, not down — it answered in earlier runs).
- Faucet: NOT retried. The 09:05–09:18 attempts and the SATD run's
  09:14–09:20 attempt already failed Turnstile repeatedly in the
  cloud browser; another identical attempt is not expected to work.
  The step still needs a human in his own browser (the Babylon form
  was left filled in and ready in the browser tab) or a retry when
  `signetfaucet.com` is back up.
- WP2 crate work in this run does not need coins; see
  `prototype/README.md`.

## Run 2026-12-10 21:04 -03 (SFD loop)

- Node was already running at run start (a `bitcoind -daemon` start
  attempt failed on the datadir lock; `getblockchaininfo` answered:
  Signet, block 0, 0 peers, as before). Wallets `satd-user` /
  `satd-hp` were loaded; `sfd-user` / `sfd-hp` were reloaded with
  `bitcoin-cli -signet loadwallet`; `sfd-user` balance still
  0.00000000.
- Public API: blockstream.info tip 334658. `signetfaucet.com` still
  unreachable (curl: 000 after 15 s — same timeout as the 06:05 and
  09:05 checks); `alt.signetfaucet.com` answers 301 (site up).
- Faucet: NOT retried — status check only, no form opened, no captcha
  attempted. Turnstile still fails in the cloud browser and the step
  still needs a human in his own browser (the Babylon form was left
  filled in and ready in the browser tab) or a retry when
  `signetfaucet.com` is back up.
- WP2 work in this run (adaptor signatures) does not need coins; see
  `prototype/README.md`.

## Run 2026-12-11 03:04 -03 (SFD loop)

- Node was DOWN at run start (`bitcoin-cli -signet` could not connect
  to 127.0.0.1:38332 — the daemon had stopped since the 2026-12-10
  21:04 run). Restarted with `bitcoind -daemon`; `getblockchaininfo`
  answers: Signet, block 0, 0 peers, as before. Wallets `sfd-user` /
  `sfd-hp` reloaded with `bitcoin-cli -signet loadwallet`; both
  balances still 0.00000000.
- Faucet: NOT retried — still needs a human in his own browser (the
  Babylon form was left filled in and ready in the browser tab) or a
  retry when `signetfaucet.com` is back up.
- WP2 work in this run (hand-rolled CET builder, `sfd-vault/src/tx.rs`)
  does not need coins; see `prototype/README.md`.

## Run 2026-12-12 03:04 -03 (SFD loop)

- Node was DOWN at run start; restarted with `bitcoind -daemon`
  (Signet, block 0, 0 peers, as before; wallet loading took
  minutes, RPC -28). Wallets `sfd-user` / `sfd-hp` reloaded; both
  balances still 0.00000000. Public APIs: blockstream.info and
  mempool.space both at tip 334819.
- Faucet: NOT retried — still needs a human in his own browser.
  `cli.py chain-status`: 0 confirmed sats in both wallets,
  shortfall 241,111 sats each (exit 3).
- WP7 work in this run (runbook draft + `preflight.py`) does not
  need coins; see `prototype/runbook.md`.

## Run 2026-12-12 15:04 -03 (SFD loop)

- Node was DOWN at run start; restarted with `bitcoind -daemon`
  (Signet, block 0, 0 peers, as before). Wallets `sfd-user` /
  `sfd-hp` reloaded; both balances still 0.00000000.
  `cli.py chain-status`: 0 confirmed sats in both wallets,
  shortfall 241,111 sats each (exit 3); `preflight.py` not ready
  for funding only (tools, ledger, oracle key green).
- Faucet: NOT retried — still needs a human in his own browser.
- WP3 work in this run (oracle verifier hardening: exact 3,600 s
  TWAP window, sane `signed_at`, distinct known venues, divergence
  in [0, 50] bps) does not need coins; see `prototype/README.md`.

## Run 2026-12-12 21:04 -03 (SFD loop)

- Node was DOWN at run start; restarted with `bitcoind -daemon`
  (Signet, block 0, 0 peers, as before). Wallets `sfd-user` /
  `sfd-hp` reloaded; both balances still 0.00000000.
- Faucet: NOT retried — still needs a human in his own browser.
- WP4/WP2 work in this run (party-key validation: real, distinct
  compressed secp256k1 points in the ledger and `VaultTerms::new`)
  does not need coins; see `prototype/README.md`.

## Faucet retry — 2026-12-13 ~06:35-06:40 -03 (SFD loop, 0 sats)

Balances re-checked via blockstream.info Signet API: both wallets
still 0 funded/spent, 0 txs. A new faucet found by search,
`bitcoinsignetfaucet.com` (1,000-10,000 sats, max 5 requests per
address/IP per rolling 24h, batched broadcast), was tried once for
the `sfd-user` address at 10,000 sats: the form rejected with
"CAPTCHA validation failed" and its Cloudflare Turnstile never
confirmed in the cloud browser, so no request was queued and the
`sfd-hp` request was not attempted. `signetfaucet.com` was still
down (Cloudflare Error 522, 2026-12-13 09:39:58 UTC). No account
created, no personal data entered. The faucet step still needs a
human completing Turnstile in his own browser; WP1 acceptance
still NOT met.
