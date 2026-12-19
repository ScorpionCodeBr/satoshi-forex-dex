# SFD Phase 1 operator runbook (WP7)

[Português](runbook.pt-BR.md) · New reader? Start with the
[manual](../MANUAL.md); this file is the operator procedure for the
recorded Signet run and its repetition.

Working-directory rule (a real defect in an earlier edition, which
mixed roots silently): every block below states where it runs.
`scripts/…` paths are from the repository root; `cli.py`, `wp5.py`
and `preflight.py` are from `prototype/`. When a block does not say
`cd`, it continues in the previous block's directory.

Signet only. No mainnet transaction, no real BTC, no token. This
runbook is written so a second operator can repeat the Phase 1 run
from scratch: one SATUSD vault and one SATEUR vault, one oracle,
manual roll (PHASE1_PLAN.md). Steps that cannot run yet are marked
**PENDING** with the exact blocker — nothing here upgrades a target
to a result. WP7 acceptance ("a reader who did not build the
prototype can fund, settle, and roll a vault by following this
runbook alone") is **not** claimed until the WP6 rolls have run on
chain (due 2026-12-22; WP5 funding/settlement ran 2026-12-15, block
335268) and a second operator has repeated them.

## 0. Preflight — can WP5 start?

```bash
cd prototype
python3 preflight.py        # exit 0 = ready, exit 3 = not ready
```

Checks tools (`bitcoind`/`bitcoin-cli`/`cargo`/`rustc`), the
funding gate (both wallets >= 241,111 confirmed sats via public
API; mempool never counts), ledger replay, and oracle-key presence
(mode 0600, secret never read). Corroboration is a two-of-three
quorum over explorer A, explorer B, and explorer C
(2026-12-15): any two answering validly and agreeing pass, a lone
answer or any disagreement does not. Every read carries an
explicit User-Agent (`sfd-prototype/0.1 (Signet chain view)`):
explorer C answers HTTP 403 to urllib's default
Python-urllib agent and 200 to an identified client
(2026-12-15). An endpoint whose binding routes (`/tx/*`) fail
in transport still corroborates by agreement -- explorer C
serves address/utxo/tip/block-height but its `/tx/*` routes
hang (2026-12-15) -- provided at least one quorum member
completed the binding reads (`bound_sources`); agreement with
no bound view never reads ready, and the funding detail names
every `endpoint_errors` entry. As of 2026-12-15 both wallets
hold exactly 241,111 confirmed sats each (faucet distribution
confirmed in Signet block 335210) and the full preflight exits
0 (`ready_for_wp5: true`, tip 335238: explorer A bound,
explorer C agreeing, explorer B timed out). Note the
run takes ~200 s while explorer B and the explorer C
binding routes time out through their retries. Everything else
is green.

## 1. Environment (WP1)

```bash
cd ..                                   # repository root
python3 scripts/check_signet_env.py     # tools, node, public APIs
bitcoind -daemon                        # Signet; block 0 / 0 peers is
                                        # expected on this VM (P2P
                                        # egress blocked) — the node
                                        # is wallet + offline signer,
                                        # chain view is the public API
bitcoin-cli -signet loadwallet sfd-user
bitcoin-cli -signet loadwallet sfd-hp
```

Wallets (public addresses only; never record private material):

| Wallet | Address |
|---|---|
| `sfd-user` | `tb1qg2zq3lc0jrzmsyq0wtrw59l775nvpx9kwl4sy2` |
| `sfd-hp` | `tb1q297wdy88t4d3k0a5cmgzlnl0hey7cftxkcrly6` |

Failure mode met: after a VM restart the daemon is down and the
wallets are unloaded; `bitcoind -daemon` then `loadwallet` restores
both (wallet loading can take minutes — RPC error -28 "Loading
wallet…" means wait, not failure).

## 2. Funding (WP1, **done 2026-12-14**)

Each wallet needs 241,111 sats (231,111 collateral: 111,111 SATUSD
+ 120,000 SATEUR, plus a 10,000-sat fee budget) and now holds
exactly that, one confirmed UTXO per wallet from the distribution
transaction confirmed in block 335210. Faucet options and the
Turnstile failure history are in `WP1_ENVIRONMENT.md`. Check the
corroborated view with:

```bash
cd prototype
python3 cli.py chain-status   # exit 0 only when both wallets ready
python3 cli.py chain-utxos    # corroborated UTXO sets for the
                              # funding PSBT (exit 0 only when both
                              # wallets ready on agreed confirmed
                              # UTXOs; never copy outpoints by hand
                              # from an explorer)
```

Fallback scale if funding stalls: US$ 10 / €10 vaults (23,111 sats
collateral per wallet). The payout math is scale-invariant
(`simulate.py`); only the amounts change.

## 3. Oracle round (WP3)

Full procedure in `oracle/RUNBOOK.md`. Short form:

```bash
cd prototype/oracle && python3 attest.py attest   # from the repository root   # writes runs/attestation-*.json
python3 attest.py verify runs/attestation-<stamp>.json \
    --pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
```

Verify promptly: a round older than the 600 s freshness window
correctly fails. A halt file (`runs/halt-*.json`, exit 2) means no
signature was issued and nothing may settle on that round.

DLC announcement (WP3/WP5, `oracle/dlc.py`): before funding, the
oracle publishes one signed announcement **per vault** — fresh nonce
secret per vault, stored with the oracle key outside the repo
(mode 0600), even-y compressed keys in the announcement. The
parties pre-sign the whole CET grid under that announcement's
per-outcome points and hold the signed refund before broadcasting
funding. At settlement the oracle reveals `s_m` for the attested
step only, through `dlc.attest` with the used-nonce registry file
(outside the repo): the registry burns the nonce, recording the
outcome and the attestation secret, before the reveal leaves the
process, and refuses any different attestation under it — two
reveals under one nonce recover the oracle key, which is also why
SATUSD and SATEUR never share a nonce. Destroy each nonce secret
after its single attestation. If the attestation output is lost
after the burn, `dlc.recover_attestation(announcement,
registry_path)` re-releases the identical recorded attestation
with no secret needed (re-verified against the announcement); it
can never produce a different outcome.

## 4. Mint, settle, roll — dry-run ledger (WP4, works today)

Pin the oracle key in the ledger first — attested mint/settle/roll
refuse without a pin and refuse any other signer (a per-call key
would pin itself):

```bash
cd prototype
python3 cli.py --ledger ledger/sfd.jsonl pin-oracle \
    --oracle-pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
python3 cli.py --ledger ledger/sfd.jsonl mint --currency EUR \
    --p0-cents <attested BTC/EUR cents> \
    --attestation oracle/runs/attestation-<stamp>.json \
    --oracle-pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738 \
    --user-pubkey <66 hex> --hp-pubkey <66 hex>
python3 cli.py --ledger ledger/sfd.jsonl status
python3 cli.py --ledger ledger/sfd.jsonl settle --vault-id <64 hex> \
    --attestation oracle/runs/attestation-<stamp>.json \
    --oracle-pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
python3 cli.py --ledger ledger/sfd.jsonl roll --vault-id <64 hex> \
    --attestation oracle/runs/attestation-<stamp>.json \
    --oracle-pubkey 40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
python3 cli.py --ledger ledger/sfd.jsonl cross-check
```

Mint P0 must equal the attested price exactly; an operator-asserted
fixture P0 needs `--operator-p0` and is labelled as such forever.
Roll prints the HP top-up before anything is recorded (102,857
sats on the prototype SATEUR vault at −30%). This layer builds no
transaction, signs nothing, broadcasts nothing; `--broadcast` is
refused explicitly.

### 4.1 Runnable replay, no operator needed (added by C6)

The block above is the operator shape; its placeholders cannot be
run from zero, a recorded round is refused as stale without
`--now`, `cross-check` refuses unless one USD **and** one EUR vault
are closed, and a roll is refused unless due (maturity or +-30%) —
all found by executing it in slice C6. This replay uses the signed
rounds already in the tree, historical `--now`/`--created-at`
(labelled replay, never a live price) and two test-only public keys
(the curve generator and its double; never use them for anything
real). Measured 2026-12-17: EUR 240,588 sats/side, USD 224,165
sats/side, both settled at CET step 103, cross-check deviation 0 bps
within the 50 bps tolerance. A roll of these vaults is correctly
refused as not due; roll arithmetic is proved by the suites and the
regtest rehearsal, not by this replay.

```bash
cd prototype
K=40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
U=0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798
H=02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5
A1=oracle/runs/attestation-2026-12-15T054748Z.json
A2=oracle/runs/attestation-2026-12-15T113553Z.json
python3 cli.py --ledger ledger/replay.jsonl pin-oracle --oracle-pubkey $K
python3 cli.py --ledger ledger/replay.jsonl mint --currency EUR --p0-cents 4156483 --attestation $A1 --oracle-pubkey $K --user-pubkey $U --hp-pubkey $H --now 1797313668 --created-at 1797313668
python3 cli.py --ledger ledger/replay.jsonl mint --currency USD --p0-cents 4460987 --attestation $A1 --oracle-pubkey $K --user-pubkey $U --hp-pubkey $H --now 1797313668 --created-at 1797313668
python3 cli.py --ledger ledger/replay.jsonl status
# settle with the vault_id each mint printed (EUR, then USD):
python3 cli.py --ledger ledger/replay.jsonl settle --vault-id <EUR vault_id> --attestation $A2 --oracle-pubkey $K --now 1797334553
python3 cli.py --ledger ledger/replay.jsonl settle --vault-id <USD vault_id> --attestation $A2 --oracle-pubkey $K --now 1797334553
python3 cli.py --ledger ledger/replay.jsonl cross-check
```

## 5. On-chain acceptance (WP5 done 2026-12-15; WP6 rolls due 2026-12-22)

Coins landed (§2) and the corroborated chain view is green
(preflight exit 0, 2026-12-15 -- see §0). Acceptance started
2026-12-15: SATUSD funding tx
4963b6b7c41a12720a47a72681c4b1ed304d0f9ef69234b5d69382389b0ffe47
verified (P0 44,609.87, mint US$ 49.56, 111,096 sats/side),
broadcast 2026-12-15 07:35 -03 via explorer A
(recorded in state, already-known false) and confirmed in
Signet block 335263 (`confirm-funding`, three sources
agreeing). Never
trust /tx/<txid>/status alone for broadcast: it
answers confirmed:false for nonexistent txids too. SATEUR
was then built against the funding change (129,815 sats per
side -- a first attempt asserting 129,915 passed setup,
signing and record-funding and was rejected by the network
at broadcast, so setup now verifies each UTXO spec on chain
before building, and `wp5.py discard` recovers a
never-broadcast setup): P0 BTC/EUR 42,139.01, mint EUR 50.56,
119,983 sats/side, funding txid
03b08ea2a308f274cc2399af3899ef0630d522b1b4bfb5a35248f7d685840776
broadcast via explorer A and confirmed in Signet block
335267 (`confirm-funding --currency EUR`, three sources
agreeing). Both vaults then settled on one oracle round
(2026-12-15T113553Z: BTC/USD TWAP 45,323.66, EUR/USD
1.073320, derived BTC/EUR 42,227.54, cross divergence
0.66 bps): SATUSD step 103 paying user 109,455 / HP 112,537
sats net (CET
c602dfe443987e5420fe57a483e66d32b3f5c81044c307b2483a7db593d4041c),
SATEUR step 100 paying user 119,984 / HP 119,782 sats net
(CET
54fe9e8e7acd29f08cc3451fca79ba792cff8b9903751fccc37ce009cdf848b0),
both broadcast via explorer A, seen in the mempool on
the bound corroborated read, and confirmed in Signet block
335268 (`confirm-cet` each, 2 confirmations, three sources
agreeing; both vaults `cet-confirmed`). The WP5 round trip
is closed on chain; next is the manual roll.

Driver (2026-12-15, `prototype/wp5.py` +
`sfd-vault/src/bin/wp5_setup.rs`): the design-rate scale
(US$ 100 / EUR 100 at BTC/USD 90,000) does not fit the funded
wallets at a real attested price (~44,775 on 2026-12-15: the
US$ 100 mint alone would need ~223,000 sats per side), so WP5
mints at the attested P0 scaled to the 111,111 / 120,000-sat
collateral caps (~US$ 49.75 / EUR 49.75 at that price). Per vault,
in sequence (both vaults share one wallet UTXO each; build the
second setup against the first funding's change after it
confirms):

```bash
cd prototype
cargo build --offline --bin wp5_setup
python3 oracle/attest.py attest        # fresh attested P0s
python3 wp5.py plan --p0-usd-cents <twap> --p0-eur-cents <derived>
python3 cli.py chain-utxos             # corroborated UTXOs/scripts
python3 wp5.py setup --currency USD --p0-cents <twap> \
    --user-utxo <txid:vout:value:script> --hp-utxo <...> \
    --user-change-script <hex> --hp-change-script <hex>
# state, keys, announcement, setup file: ~/.config/sfd-wp5-run (0600)
# setup first verifies both UTXO specs on chain (bound
# corroborated read: prev tx confirmed, that vout paying exactly
# the asserted script/value, unspent) -- never copy a UTXO value
# by hand from a tx hex/explorer: a value wrong by 100 sats
# signs fine and only fails at broadcast
# a refused setup (e.g. UTXO below collateral + fee share)
# removes the per-vault files it created, so fix the input and
# re-run setup; orphaned partial-setup files refuse by name --
# inspect/remove them by hand, never overwrite a nonce whose
# announcement may already have been shared
# a built setup that was never broadcast (wrong input, stale
# price) is recovered explicitly, never by hand-editing state:
python3 wp5.py discard --currency EUR   # refuses once broadcast
python3 wp5.py status   # read-only summary + next operator step;
# allowlisted fields only -- never prints tx hex, the funding
# PSBT, scripts or the attestation secret held in state.json, so
# it is safe to paste into a log; check it before guessing which
# command comes next
bitcoin-cli -signet -rpcwallet=sfd-user walletprocesspsbt <psbt>
bitcoin-cli -signet -rpcwallet=sfd-hp walletprocesspsbt <psbt>
bitcoin-cli -signet combinepsbt '[...]'   # then finalizepsbt
python3 wp5.py record-funding --currency USD --tx-hex <finalized hex>
# verifies the finalized tx against the agreed setup (exact
# inputs/outputs/fees, every witness) and marks it verified/
# awaiting broadcast (not broadcast); then broadcast the
# recorded hex (status-gated; an already-known 400 on a re-post
# after an unknown outcome records instead of failing; the POST
# never confirms -- only the bound read below does), wait for
# confirmation, and record it:
python3 wp5.py broadcast --currency USD --what funding
python3 wp5.py confirm-funding --currency USD
# bound corroborated chain read (quorum, confirmed, complete
# input/output sets, header/sequences exact, vout 0 unspent;
# expectations derived from the setup) -> funding-confirmed;
# a not-ready view refuses and leaves state unchanged
python3 wp5.py complete --currency USD --p1-cents <settlement twap>
# refuses before confirm-funding (attesting burns the oracle
# nonce; verified-but-never-broadcast is not enough); records
# the completed CET in state, same-price repeat
# returns the recording, different price refuses; prints the
# completed CET hex; broadcast it, wait for confirmation, and
# record settlement -- a completed-but-never-broadcast CET (or a
# refund spend instead) is not settled:
python3 wp5.py broadcast --currency USD --what cet
python3 wp5.py confirm-cet --currency USD
# refund exit (oracle never attests / price outside the grid):
# broadcast --what refund refuses before maturity + 1 day
# (the refund locktime) and against an unconfirmed or settled
# vault; once posted, complete refuses (no nonce burn against a
# conflicting spend), and confirm-refund records the terminal
# exit by the same bound read (funding outpoint in, collateral
# minus fee share to each payout script out, locktime
# maturity+grace, sequence 0xfffffffe) -> refund-confirmed;
# whichever of CET/refund confirms first is the exit and the
# other confirm then refuses
python3 wp5.py roll-plan --currency EUR
# WP6 (2026-12-15): read-only exact HP top-up + shape + due
# date for a cet-confirmed vault (SATEUR: 500 sats to the HP
# payout script at the 300-sat roll fee, due only at maturity
# epoch 1797938074 -- settled at par, inside the +-30% band;
# SATUSD is the withdrawal shape, HP excess 2,784 sats, so it
# has no top-up to fund). Fund the exact top-up output with
# the driver, never by hand-building a transaction (the manual
# roll's named operator error): take the HP change UTXO spec
# (txid:vout:value:script) from the corroborated chain view --
# for the live SATEUR vault that is the HP change output of
# the EUR funding tx -- never copy a value from an explorer:
python3 wp5.py topup-setup --currency EUR --change-utxo <txid:vout:value:script>
# only a cet-confirmed top-up-shape vault, only once (a second
# topup-setup refuses naming the recorded status); the change
# UTXO is verified on chain first (confirmed, exact
# script/value, unspent) before any state write, and the
# remainder back to the change script must clear the 330-sat
# dust limit or it refuses with the numbers. Prints the
# recorded top-up summary including the BIP 174 PSBT (output 0:
# the exact 500 sats to the HP payout script; output 1: change
# back; --fee-sats defaults to 200). The PSBT carries the
# change UTXO as witnessUtxo, which is what the block-0 wallet
# node signs against, like the funding PSBT. Sign it in the HP
# wallet only, finalize, and record the finalized hex:
bitcoin-cli -signet -rpcwallet=sfd-hp walletprocesspsbt <psbt_b64>
bitcoin-cli -signet finalizepsbt <signed psbt>
python3 wp5.py record-topup --currency EUR --tx-hex <finalized hex>
# verifies the finalized tx exactly against the recording
# (version 2, locktime 0, the single change outpoint at final
# sequence, non-empty witness, implied fee exactly the
# recorded fee, outputs exactly [500 sats to the HP payout
# script, change back] in order); any mismatch refuses by
# name, state unchanged. Same tx again returns the recording,
# a different tx after recording refuses. Then broadcast the
# recorded hex and record confirmation on the bound read:
python3 wp5.py broadcast --currency EUR --what topup
python3 wp5.py confirm-topup --currency EUR
# bound corroborated chain read (quorum, confirmed, the single
# change outpoint in, exact outputs out, header/sequence
# exact, output 0 unspent) -> top-up confirmed, UTXO spec
# stored in state. This funding can run any time after
# settlement; the roll itself is due only at maturity epoch
# 1797938074, when roll-setup consumes the confirmed spec by
# default (pass --topup-utxo only to override explicitly):
python3 wp5.py roll-setup --currency EUR
# due-gated; top-up and both CET payout outputs re-verified
# confirmed/unspent on chain first; fresh oracle announcement,
# reopened CET grid + refund pre-signed, signed roll recorded
# in state. The SATUSD leg settled at step 103 is the
# withdrawal shape (HP excess 2,784 sats, no top-up to fund):
python3 wp5.py roll-setup --currency USD
# same due gate and payout verification; Rust
# roll-withdraw-setup returns the exact excess as output 1
# to the HP payout script. Then, either shape:
python3 wp5.py broadcast --currency EUR --what roll
python3 wp5.py confirm-roll --currency EUR
# bound corroborated chain read (exact inputs per shape --
# both CET payouts, plus the top-up -- exact outputs --
# reopened vault, plus the HP withdrawal -- header/sequences
# exact, reopened output unspent) -> roll-confirmed, the
# reopened vault is live
# refund exit, instead of a roll (oracle never attested): only
# at/after the refund locktime (maturity + 1 day); broadcast
# refuses earlier and against an unconfirmed or settled vault
python3 wp5.py broadcast --currency USD --what refund
python3 wp5.py confirm-refund --currency USD
# bound corroborated chain read (quorum, confirmed, the single
# funding outpoint in, collateral minus fee share to each payout
# script out, locktime maturity+grace, sequence 0xfffffffe)
# -> refund-confirmed, the terminal exit. (An earlier edition of
# this runbook printed the CET confirmation comment under this
# command and omitted the broadcast line; corrected 2026-12-17.)
```

That sequence is what ran: both vaults were funded from the two
wallets and settled on one oracle round (record above); on-chain
payouts are compared with `simulate.py` (tolerance 1 satoshi plus
documented fees), every txid is verified through the public API,
and the WP6 cross check (implied EUR/USD within 0.5%) plus the
manual rolls fall due at maturity, 2026-12-22 — a dated
observation, not a result claimed here. The funding transaction
construction exists since 2026-12-13 (`funding_psbt` in
`sfd-vault/src/tx.rs`: BIP 174 PSBT from wallet UTXOs, output 0
fixed as the funding output, per-side collateral + explicit fee
shares, duplicate-UTXO and dust-change refusals); the operator steps around it are signing it in both wallets
(`walletprocesspsbt`), combining, finalizing, verifying the
finalized transaction with `verify_final_funding_tx` (agreed tx
re-derived, every witness checked — never broadcast a finalizer
return that has not passed it), broadcasting via
the public API, verifying each broadcast txid with
`python3 cli.py chain-tx <txid>` (exit 0 only when both
endpoints agree exactly and the tx is confirmed; fee and
confirmations re-derived, never eyeballed on an explorer) --
for the funding transaction add `--expect-vout 0
--expect-script <vault scriptPubKey hex> --expect-value-sats
<2*C>` so exit 0 also proves output 0 pays the agreed vault
script the agreed amount; for every other acceptance check
(CET, refund, roll, funding with change) repeat
`--expect-output <vout>:<scriptPubKey hex>:<value sats>` once
per output so exit 0 proves the complete output set -- a
diverted second payout or an unnamed extra output exits
non-zero; likewise repeat `--expect-input
<vin>:<prev txid>:<prev vout>:<scriptPubKey hex>:<value sats>`
once per input so exit 0 also proves the agreed coins were
spent (CET/refund: the single funding outpoint; funding: the
agreed wallet UTXOs) -- a wrong or extra input burned into the
fee exits non-zero; and bind the header too --
`--expect-version 2 --expect-locktime <0 for funding/CET/roll,
maturity locktime for a refund>` plus `--expect-sequence
<sequence>` once per input in vin order (`0xffffffff`
funding/CET/roll, `0xfffffffe` refund) -- so an early refund
under locktime 0 / final sequence, or an RBF-signalling
funding/CET, exits non-zero -- and,
before any CET/refund broadcast, `chain-tx <funding-txid>
--require-unspent-vout 0` proving the funding output is still
unspent, and the CET broadcast — a finalized CET received
from the counterparty (or another machine) must first pass
`verify_completed_cet` for the attested step (agreed CET
re-derived, witness checked — never broadcast a settlement hex
that has not passed it). The CET builder is the
same file (137 vB unsigned / 154 vB signed, BIP-341 sighash
verified two ways). Record every txid in the ledger and in this
file.

## 6. Test suite (run before trusting any change)

```bash
python3 simulate.py                                   # exit 0
python3 scripts/audit_currency_math.py                # 167 checks, 0 failures (2026-12-17)
(cd prototype && cargo test --offline)                # 165 Rust #[test] fns counted in source (2026-12-18 final-corrections integration; run cohort-heavy suites in release -- a debug cohort setup is about 293 CPU-seconds against 38.5 in release, DECISIONS 38); does NOT leave target/debug/wp5_setup (C6)
(cd prototype && cargo build --offline --bin wp5_setup)  # required by the gate below
SFD_REQUIRE_WP5_BIN=1 python3 -m unittest discover -s prototype/tests  # 1280 tests counted from repo root (2026-12-18, 0.11.3: +7 ledger streaming/fail-fast regressions, +4 cap-ladder progress, binary gate included)
python3 -m unittest discover -s prototype/oracle/tests # 539 tests counted from repo root (2026-12-18, 0.11.2: +1 deep-nesting boundary regression)
python3 -m unittest discover -s tests                  # 113 root tests (independent simulate/whitepaper math plus the gate-surface regressions) (2026-12-17; the 14 isolated simulate.py defects are fixed and their regressions pass at full strength, slice B9 closed); omitted here until the 2026-12-17 correction pass
```

Order matters. The 24 WP5 setup/complete round-trip tests need the
Rust `wp5_setup` binary: in a fresh tree they used to skip quietly
(24 of the skips in the 2026-12-17 hard-mode run were exactly
these), and a binary left over from an older build was accepted on
existence alone, so the suite could pass against Rust code no
longer in the tree. Now a missing or stale (older than the Rust
sources) binary skips with the reason named, and
`SFD_REQUIRE_WP5_BIN=1` -- as written above -- turns either into a
loud failure. Those 24 are slow (a full CET grid per setup) and
need a roomy `TMPDIR`; a 512 MB tmpfs `/tmp` filled and failed
them with `No space left on device` on 2026-12-17, which is an
environment limit, not a pass.

Counts above are not hand-maintained impressions:
`python3 scripts/check_docs_sync.py` (from the repository root)
re-derives the audit check count by running it, the Python counts
by unittest discovery and the Rust count from `#[test]` functions
in source, and fails if this file declares anything else — it
passed 114/114 when this edition was checked (2026-12-17, C6 regressions included),
including the manual-parity and documented-command checks it adds. A discovery count is
not a pass: only a suite you actually ran, with its exit code, is
evidence, and a skip is never a pass. Run the Python suites from
the repository root, as written above: several oracle tests import
`prototype.*`, so running discovery from inside `prototype/` is not
the documented invocation (the cargo line is a subshell for exactly
that reason). First cargo build needs the crates in
`prototype/Cargo.lock` already in the local cargo cache or network
access to fetch them; `--offline` then proves no further network
is used. Full from-zero acceptance by a reader following only the
manual is slice C6 of `V1_RULER.md` and is not claimed here.

## 7. Phase 2 notes (decisions recorded in DECISIONS.md)

- Threshold oracle must preserve: attestation format, 1-hour TWAP
  windows (15-minute TWAP in a stress hour, DECISIONS.md §3), 0.5%
  outlier/discard rule, halt-on-divergence — under **two distinct
  FROST group keys** (normal 5-of-7, stress 6-of-7), each tier with
  its own CET grid and a fresh per-vault-event nonce DKG
  (PHASE1_PLAN.md WP7). Stress CETs are final at maturity,
  normal at maturity+3,600 s (one-hour L1 priority window, not
  absolute 6-of-7 enforcement).
- AMM first pool SATEUR/SATUSD, hybrid design (owner decision
  2026-12-07; genesis A = 25, CL range 50 bps vol-scaled, fee split
  80/20/0, reserves 50/50 — DECISIONS.md §§8–9). SATBRL has since settled and rolled on regtest
  with a test oracle (`regtest/SATBRL.md`, ruler slice A11); that is
  a rehearsal, not a live feed or a peg.
- Decided since this runbook was drafted (DECISIONS.md §§1–36 at
  this edition; the file itself is the authority, not this list;
  `spec/params.json`): the decided rollup target (DECISIONS.md section 1; names kept out by convention), BULL2 per currency and class,
  tradability gated on the omnibus pool (§2 as amended by §21), oracle lag (§3), protocol roll fee 1 bp with
  50% insurance / 50% keeper split (§5), breaker swap pause (§10),
  re-centring cadence/keeper pay (§§11, 14–15), insurance
  claim/draw rules (§§12–13, 16–19), PTAX midpoint (§20), audit economics (§§21-22, Phase 2,
  disabled candidates). Still open: launch order, deployment/audit,
  absolute L1 enforcement of the stress tier, omnibus/Tier-2 build
  (SOL-09 decided §23: Tier 1 bilateral for now; build is a
  post-v1.0 limit, not a pending decision).
