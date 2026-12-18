# SFD manual — Satoshi Forex DEX

[Português brasileiro](MANUAL.pt-BR.md) · [README](README.md) ·
[v1.0 ruler](V1_RULER.md) · [Operator runbook](prototype/runbook.md)

This manual is for a reader who did not build SFD and wants to run,
check and understand what is in this tree — and, just as important,
what is not. It is a guide to a laboratory. There is no product to
install, no token to buy, no account to open, and no real money
anywhere in it.

**This manual was executed from zero.** From-zero acceptance —
starting from a clean clone and following only this manual — is
slice **C6** of [V1_RULER.md](V1_RULER.md), executed 2026-12-17
against commit `4b92ccc` and recorded, defects included, in
[ACCEPTANCE_C6.md](ACCEPTANCE_C6.md). It found real defects (the
documented suite did not build the WP5 binary it gated on; the
dry-run ledger had no runnable example), which are fixed in this
edition and locked by docs-sync. Track D (Signet) was not repeated:
it needs faucet coins and calendar time, and the report says so
plainly. If a step still fails for you, report it (section 11)
instead of assuming you made a mistake.

## 1. What SFD is, and what it is not

SFD, the Satoshi Forex DEX, is a design for bitcoin-collateralised
fiat exposure without an issuer holding your money. The vision —
every fiat backed by bitcoin, every pair tradable at any hour, every
holder their own bank — is stated in [MANIFESTO.md](MANIFESTO.md)
and [WHITEPAPER.md](WHITEPAPER.md). The vision is not the deliverable.

What exists in this tree, precisely:

- **A Tier-1 bilateral, non-fungible vault design for USD, EUR and
  BRL** (DECISIONS.md section 23). For a face amount `M` at BTC price
  `P0`, a user and a hedge provider (HP) each lock `M / P0` BTC in a
  Taproot 2-of-2 DLC (discreet log contract). Before funding, the two
  parties pre-sign **303 contract execution transactions (CETs)**: a
  301-step grid covering BTC prices from 0.5x to 2.0x of `P0`, two
  tail outcomes outside it (step 301 below the floor, step 302 above
  the cap; section 6.4), plus a timelocked refund for oracle silence.
  An oracle attestation for one outcome makes exactly the matching CET
  completable. Inside the grid, settlement pays the user `M` worth of
  BTC at the attested price, before fees and up to grid and satoshi
  rounding; the HP takes the rest, which is a 2x long BTC exposure.
  The 1.5x class has the HP lock twice the user's side and reaches
  [P0/3, 2.0x]. A second, cohort form attests one public price bucket
  per currency and day instead of naming a vault (section 6.5).
- **No transferable token is issued against these vaults.** A
  secondary holder would not hold the vault key and could not co-sign
  weekly rolls or an L1 exit, so v1.0 deliberately does not pretend
  otherwise. Fungible Tier-2 SATX, omnibus rolls and tradable BULL2
  are honest post-v1.0 limits (section 10), not features you can
  switch on.
- **A working prototype on test networks.** USD and EUR vaults were
  funded and settled on Signet under one oracle round, both CETs
  confirmed in block 335268 on 2026-12-15. The transaction set,
  refund and roll shapes pass a local regtest consensus rehearsal.
  Threshold oracle shares have completed CETs on regtest, with one
  process holding the operators — independence is not proved. The
  Signet run predates the tail CETs: both per-vault tails are
  regtest-confirmed on the single-oracle path (19/19), in both
  threshold tiers (49/49) and as cohort tails from full 5,501-bucket
  tables (47/47) — one process held the operators, mocktime, chosen
  buckets (sections 6.4–6.5, 9).
- **An emulated engine and market.** Mint/redeem/roll accounting, the
  oracle-bound AMM, the router, insurance, the cap ladder and
  bilateral forwards run as ledger numbers in one process. They test
  accounting and incentives under stated assumptions. They are not a
  DEX anyone can trade on.

What SFD is **not**:

- **Not a product.** Design, motor and simulations on a closed ruler
  — adoption is zero, there is no live liquidity, and real
  stability/peg behaviour is unproven.
- **Never mainnet, never real money, never a token.** No SATX token
  exists. Nothing here is deployed to mainnet, independently audited,
  or a promise that simulated numbers hold in production. Mainnet or
  real money would require the author's new express decision and the
  roadmap gates. **Never send funds to any address claiming to be
  SATX.**
- **Not trustless, and not "you always get face back".** A fiat price
  is external data, so the oracle is trust-minimised, never
  eliminated. Below 0.5x of `P0` there is not enough BTC in the vault
  to pay face: the shortfall is real, the insurance fund in the model
  is finite, and beyond it the design states a pro-rata haircut.
  Collateral, not a promise, is what pays.
- **Not financial, legal or tax advice**, and not a way to remove tax
  or reporting duties where you live.

The project is published by ScorpionCodeBr under the MIT licence
([LICENSE](LICENSE)) so that someone capable can check it, challenge
it, or build on it.

## 2. Status on two rulers

Both numbers are always reported together, so closing the v1.0 scope
can never look like a jump in progress. As recorded in
[V1_RULER.md](V1_RULER.md) on 2026-12-17:

| Ruler | Progress | Denominator |
|---|---|---|
| **v1.0** | **36/37 slices closed = 97.3%, C7 reopened** (DECISIONS 53 applied: the first hosted push run was unrunnable -- a workflow-file defect, zero jobs, 2026-12-18 -- so C7 reopened automatically; it closes again only on a green hosted push run, `GATES_C7_C8.md`) | Tier-1 bilateral, non-fungible design for USD/EUR/BRL — design, motor and simulations reachable offline, on regtest/Signet, and in labelled emulation. Only a closed slice counts; partial counts zero. |
| **Full vision, Phases 0–5** | **40.8%** | Everything [ROADMAP.md](ROADMAP.md) promises, including audits, guarded mainnet, years of clean operation and the long tail. Weights and arithmetic are in [README.md](README.md); a partial deliverable counts 0.5. |

Do not inflate either number, and do not quote one without the other.
The ruler file, not this manual, is the authority if the two ever
disagree; this manual copies the count, it does not recount it.

The closing council sat on 2026-12-18 (DECISIONS 53). The C8 pass
had found a reproduced critical defect — no out-of-band settlement
existed on L1 — and the tails it demanded were built, the final
adversarial's highs fixed, the hidden clients graded and the complete
suites run whole; C8 closes, and C7 closes **conditional on the first
hosted push run of `ci.yml`/`regtest.yml` being green** (red or timed
out reopens it at 36/37 automatically). Do not quote the 100% without
its condition, and do not drop the named limits in
[GATES_C7_C8.md](GATES_C7_C8.md). A15 (cohort buckets, emulation), this manual's slice C4
and the C6 from-zero acceptance closed on 2026-12-17. The WP6 Signet roll
maturing **2026-12-22** is a **dated observation, not a result**:
nobody may claim it early, and if it fails the ruler says which slice
reopens.

## 3. Prerequisites, by track

Pick the lightest track that answers your question. You do not need a
Bitcoin node to check the math, and you do not need test coins to run
the test suites. Commands in this manual assume a POSIX-style shell;
the reference environment recorded in `prototype/WP1_ENVIRONMENT.md`
is Linux. No other platform is claimed as tested here.

| Track | You can do | You need |
|---|---|---|
| **A — Python only** | Whitepaper arithmetic, docs-sync, root tests, most emulation reading | `python3`, standard library only. No package installs, no network calls in `simulate.py`. Reference environment: Python **3.12.3**. |
| **B — Python + Rust** | The full test suite in runbook section 6, including the WP5 binary gate | Track A plus `cargo` / `rustc` (reference environment records 1.100.1). The crate is Rust edition 2021; its dependencies are pinned in `prototype/Cargo.lock` (see `prototype/sfd-vault/Cargo.toml`). **The first cargo build needs those crates already in your local cargo cache or network access to fetch them**; `--offline` afterwards proves no further network is used. |
| **C — + regtest node** | Local consensus rehearsals with free coins | Track B plus `bitcoind` and `bitcoin-cli` on `PATH`. Reference environment: **v32.1.0**. Regtest only; a throwaway local chain. |
| **D — Signet operator** | Repeating the recorded Phase 1 run | Track C plus Signet wallets, faucet test coins, an oracle key kept **outside the repo** (mode 0600), corroborated public APIs for the chain view, and calendar time — rolls mature on dates, not on demand. This is an operator procedure, not a first afternoon. See [prototype/runbook.md](prototype/runbook.md). |

Exact points that bite people:

- **Python is standard library only.** If a step seems to ask you to
  install a Python package, stop and re-read; that is not this tree.
- **`bitcoind`/`bitcoin-cli` and `cargo`/`rustc` are only for the
  regtest and Rust tracks.** Track A needs neither.
- **Give the full suite a roomy `TMPDIR`, outside a small tmpfs.**
  The 24 WP5 setup/complete round-trip tests are slow — a full CET
  grid per setup — and on 2026-12-17 a 512 MB tmpfs `/tmp` filled and
  failed them with a real `No space left on device`. That is an
  environment limit, not a pass and not a code verdict. Point
  `TMPDIR` at a real disk before the full suite (section 4).
- **A skip is never a pass.** In a fresh tree the WP5 tests used to
  skip quietly when the Rust binary was missing, and a stale binary
  from an older build was accepted on existence alone. Now a missing
  or stale binary skips with the reason named, and
  `SFD_REQUIRE_WP5_BIN=1` — as written in section 4 — turns either
  into a loud failure. Keep that variable set.
- **No secrets in the tree, ever.** Oracle keys, nonce secrets,
  wallet files and registries live outside the repo. If you are about
  to paste private material into an issue, a log or a commit, stop.

## 4. From zero, track by track

### 4.1 Clone

Clone the repository from wherever you found it, then stay at the
repository root unless a step says otherwise. The root is the
directory containing `README.md`, `simulate.py` and `prototype/`.

```bash
git clone https://github.com/ScorpionCodeBr/satoshi-forex-dex.git sfd
cd sfd
```

Working-directory rule, learned from a real defect in an earlier
runbook edition that mixed roots silently: `scripts/...` paths and
all Python test discovery run **from the repository root**;
`cli.py`, `wp5.py` and `preflight.py` run **from `prototype/`**. The
cargo line below is a subshell for exactly that reason — several
oracle tests import `prototype.*`, so discovering tests from inside
`prototype/` is not the documented invocation.

### 4.2 Track A — the one-minute check

Measured about 40 seconds total on the reference machine
(2026-12-18: `simulate.py` about 3 s, docs-sync about 13 s, root
tests about 23 s); machine-dependent, not a promise. No network,
no node, no Rust:

```bash
python3 simulate.py --short
python3 scripts/check_docs_sync.py
python3 -m unittest discover -s tests
```

What you should see, and what it means:

1. `simulate.py --short` runs every section and assertion and
   prints about a dozen lines: the laboratory banner, the vault
   example, the section count, and the last line, which is the
   anchor — `OK: arithmetic checks passed (emulation only; no peg,
   liquidity, solvency or payment proved).` Exit 0 plus that line
   is a correct run. Without `--short` the same run prints the
   full tables (30 sections, roughly 680 lines: settlement,
   crosses, swaps, forward, fees, later currencies, council
   arithmetic) and ends with the same `OK:` line. Illustrative
   rates, no network, no funds, no peg/liquidity/solvency proved.
2. `scripts/check_docs_sync.py` re-derives declared counts and
   parameters from the tree (it runs the currency-math audit, counts
   Python tests by discovery and Rust tests from source) and fails
   if the docs declare anything else. A discovery count is not a
   pass; it proves the docs and the tree agree, nothing more.
3. The root `tests/` suite re-derives the simulation's numbers
   independently, from published literals, without importing the
   simulation. This is the non-circular check: if the paper and the
   script shared a mistake, this is where it should surface.

If any of the three exits non-zero on a clean clone, you have found
something real. Note the exact command, exit code and output, and
report it (section 11).

### 4.3 Track B — the full suite, in order

This is `prototype/runbook.md` section 6, run from the repository
root, in that order. Order matters, and the explicit build line is
not optional: from-zero acceptance (C6) proved `cargo test
--offline` alone does **not** leave `target/debug/wp5_setup` in a
clean tree, so the suite failed its own binary gate.

```bash
export TMPDIR="$HOME/sfd-tmp"
mkdir -p "$TMPDIR"
python3 simulate.py
python3 scripts/audit_currency_math.py
(cd prototype && cargo test --offline)
(cd prototype && cargo build --offline --bin wp5_setup)
SFD_REQUIRE_WP5_BIN=1 python3 -m unittest discover -s prototype/tests
python3 -m unittest discover -s prototype/oracle/tests
python3 -m unittest discover -s tests
python3 scripts/check_docs_sync.py
```

Notes before you run it:

- The first cargo build may need network access or a warm local cargo
  cache for the crates in `prototype/Cargo.lock` (section 3). If
  `--offline` fails on a cold cache, that is the cache, not the code:
  fetch the locked crates once, then re-run offline.
- Budget real time. Measured in C6 on the reference environment
  (shared machine, clean Rust build): cargo tests 665 s, prototype
  suite 431 s plus 263 s for the WP5 round trips, oracle suite
  717 s. Track A took under a minute (about 40 s measured 2026-12-18). Expect the prototype suite to take a while. The 24 WP5 round-trip
  tests each build a full CET grid. Slow is normal; `No space left on
  device` means your `TMPDIR` is still too small.
- Read the skips, do not just read the final word. With
  `SFD_REQUIRE_WP5_BIN=1`, a missing or stale WP5 binary fails
  loudly instead of skipping. Any other skip should name its reason;
  a skip is never a pass, and a suite you did not actually run, with
  its exit code, is not evidence.
- Test counts are deliberately not copied into this manual as
  targets. Counts move as slices close; `check_docs_sync.py` is the
  mechanism that keeps declared counts honest, and the runbook
  records the counts of its own edition with a date.

### 4.4 Track C — regtest rehearsal (labelled)

With `bitcoind`/`bitcoin-cli` on `PATH` and the Rust example built,
from the repository root:

```bash
python3 prototype/regtest/rehearse_wp5.py
```

The script rehearses the exact on-chain legs on a throwaway regtest
node where coins are free, and says what is missing rather than
passing quietly. Exit code 0 only if every check it prints passes —
the printed count is the authority, not a number copied into a
document. Legs include: a wrong-step attestation secret rejected by
consensus before the correct CET confirms; the timelocked refund
non-final before its locktime and confirming after it, with no oracle
attestation; the manual roll in both shapes (section 6); the tier
priority window; and the floor settlement. See
[prototype/regtest/README.md](prototype/regtest/README.md).

Label it correctly when you talk about it: **local consensus**. Real
consensus rules, real witnesses, a chain only you are running, free
coins, a clock you can move. It proves transaction shapes; it proves
nothing about live fees, peers, liquidity or a peg.

Sibling rehearsals live beside it, each with its own document and its
own limits — read the document before running the script:
`prototype/regtest/SATBRL.md` (BRL vault settled and rolled on
regtest with a test oracle and synthetic fixes) and
`prototype/regtest/KEEPER.md` (auto-roll keeper on regtest, including
co-sign refusal). Threshold-CET and fee-market rehearsals are in the
same directory. None of them is a live feed, a live market or a peg.

### 4.5 Dry-run ledger — the runnable replay, here

The mint / settle / roll ledger works today and broadcasts nothing.
It lives in `prototype/cli.py` and runs **from `prototype/`**. This
replay is executable as written (executed 2026-12-18, exit 0); the
operator shape with placeholders is
[prototype/runbook.md](prototype/runbook.md) section 4, and this
block is its section 4.1 with the vault ids captured instead of
copied by hand.

What the numbers are: the default mint is **10,000 cents = 100
units** a vault; `--now 1797313668` is 2026-12-15 05:47:48 UTC and
`1797334553` is 11:35:53 UTC that day — the timestamps of the two
signed rounds already in the tree, so a recorded round is not
refused as stale (labelled replay, never a live price). `U`/`H` are
test-only public keys (the curve generator and its double; never
use them for anything real).

```bash
cd prototype
K=40dc1a86a338f66ebb6a4e18beb1fee448dadc2fcba3028b52a644bc228b4738
U=0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798
H=02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5
A1=oracle/runs/attestation-2026-12-15T054748Z.json
A2=oracle/runs/attestation-2026-12-15T113553Z.json
L=ledger/replay.jsonl
id_of() { python3 -c 'import json,sys; print(json.load(sys.stdin)["vault_id"])'; }
python3 cli.py --ledger $L pin-oracle --oracle-pubkey $K
EUR=$(python3 cli.py --ledger $L mint --currency EUR --p0-cents 4156483 --attestation $A1 --oracle-pubkey $K --user-pubkey $U --hp-pubkey $H --now 1797313668 --created-at 1797313668 | id_of)
USD=$(python3 cli.py --ledger $L mint --currency USD --p0-cents 4460987 --attestation $A1 --oracle-pubkey $K --user-pubkey $U --hp-pubkey $H --now 1797313668 --created-at 1797313668 | id_of)
python3 cli.py --ledger $L status
python3 cli.py --ledger $L settle --vault-id $EUR --attestation $A2 --oracle-pubkey $K --now 1797334553
python3 cli.py --ledger $L settle --vault-id $USD --attestation $A2 --oracle-pubkey $K --now 1797334553
python3 cli.py --ledger $L cross-check
```

Expected, summarized: EUR mint 240,588 sats a side, USD 224,165
(visible in `status`); both settlements at CET step 103;
`cross-check` ends `"deviation_bps": 0, "within_tolerance": true`.
The ledger lands in `prototype/ledger/`, which `.gitignore`
covers — never commit ledger or key material. A `status` on a
ledger that does not exist refuses with a non-zero exit (a typo'd
path is not an empty book). A roll of these vaults is correctly
refused as not due; roll arithmetic is proved by the suites and
the regtest rehearsal, not by this replay.

The rules behind it: attested mint/settle/roll refuse without a
pinned oracle key and refuse any other signer; the mint price must
equal the attested price exactly, and an operator-asserted fixture
price needs an explicit flag and is labelled as such forever; roll
prints the HP top-up before anything is recorded. This layer
builds no transaction, signs nothing, broadcasts nothing —
`--broadcast` is refused explicitly (section 8).

### 4.6 Track D — Signet, for operators

Repeating the Phase 1 Signet run is an operator procedure with real
calendar time in it, and its home is
[prototype/runbook.md](prototype/runbook.md) sections 0–5, with the
oracle round in `prototype/oracle/RUNBOOK.md`. Do not improvise it
from this manual. In outline only: preflight (tools, funding gate on
confirmed sats via corroborated public APIs, ledger replay,
oracle-key presence without reading the secret); environment and
wallets; faucet funding; one oracle round and one signed announcement
per vault, with a fresh nonce per vault; funding only after the whole
CET grid is pre-signed and the signed refund is held; settlement by
revealing the attestation secret for the attested step only; and
confirmation by bound, corroborated chain reads — never by eyeballing
an explorer.

What already ran, so you can check your repetition against a record:
WP5 funding and settlement ran on **2026-12-15**, both CETs confirmed
in Signet block **335268**, under **one** oracle. The WP6 roll due
**2026-12-22** is a dated observation, not a result. Signet only, test
coins only, and a dry faucet is reported as a blocker — never worked
around with mainnet funds or someone else's coins.

## 5. The flow, in one diagram

Read the labels as part of the diagram. `PROVEN` names where;
`EMULATION` means one process and ledger numbers; `LIMIT` means not
built, however good the design text sounds.

```text
  public APIs / venues                user (own key)      hedge provider (own key)
        |                                   \                    /
        v                                    \                  /
  +-------------------+                       v                v
  | oracle round      |              +----------------------------------+
  | TWAP, outlier and |              | terms agreed: face M, price P0,  |
  | halt rules        |              | grid [0.5x, 2.0x], maturity      |
  | PROVEN: 1 oracle  |              +----------------------------------+
  | on Signet;        |                               |
  | threshold shares  |                               v
  | EMULATION /       |              +----------------------------------+
  | regtest, 1 process|              | announcement: one signed oracle  |
  +-------------------+              | announcement PER VAULT, fresh    |
        |                            | nonce, never reused              |
        +--------------------------> +----------------------------------+
                                                     |
                                                     v
                                     +----------------------------------+
                                     | pre-signing: 303 CETs (grid +    |
                                     | tails 301/302) + refund, held    |
                                     | BEFORE any funding is broadcast  |
                                     | PROVEN: regtest; Signet pre-tail |
                                     | cohort: 5,501 buckets, EMULATION |
                                     +----------------------------------+
                                                     |
                                                     v
                                     +----------------------------------+
                                     | funding: each side locks M/P0    |
                                     | BTC in a Taproot 2-of-2 DLC      |
                                     | PROVEN: regtest + Signet USD/EUR |
                                     +----------------------------------+
                                                     |
                        attestation: grid step,      |     oracle silent
                        tail 301/302, or bucket      |     (refund only)
                                   |                 |              |
                                   v                 v              v
                                     +----------------------------------+
                                     | CET settles in BTC (tail =       |
                                     | capped split, not a peg), or the |
                                     | refund returns each side, silence|
                                     | PROVEN: tails regtest 1-oracle;  |
                                     | cohort tails regtest 47/47       |
                                     +----------------------------------+
                                                     |
                                                     v
                                     +----------------------------------+
                                     | roll: 7 days, or early at +-30%  |
                                     | (threshold/cohort: cooperative   |
                                     | only; tail roll refused),        |
                                     | into a successor vault; HP       |
                                     | top-up or withdrawal, exact sats |
                                     | shapes PROVEN on regtest;        |
                                     | driver+keeper rolls regtest;   |
                                     | roll 2026-12-22 = observation    |
                                     +----------------------------------+
                                                     |
              accounting only, no coins move         |
                                   +-----------------+
                                   v
  +------------------------------------------------------------------+
  | engine + insurance + auto-roll + oracle-bound AMM + router +     |
  | forwards: EMULATION, one process, declared scenarios            |
  +------------------------------------------------------------------+
                                   |
                                   v
  +------------------------------------------------------------------+
  | fungible SATX / omnibus / rollup mint-redeem / live liquidity /  |
  | mainnet: POST-v1.0 LIMIT, not built                              |
  +------------------------------------------------------------------+
```

Two safety properties to notice. First, nobody funds anything before
the exit transactions exist: the CET grid and the refund are signed
first, so a counterparty who disappears after funding cannot trap the
coins. Second, a halt is a real outcome, not an error to retry around:
if the oracle round diverges, no signature is issued and nothing may
settle on that round.

## 6. A worked example with real numbers, and who pays each fee

These are the regtest rehearsal's own numbers
([prototype/regtest/README.md](prototype/regtest/README.md)), not an
illustration invented for this manual. A SATEUR vault is funded with
**240,000 sats: 120,000 from the user, 120,000 from the HP**. The
agreed CET fee and roll fee in the rehearsal are **200 sats each**.
Those are agreed rehearsal fees, not live fee-market quotes, and this
example contains no mint fee, funding/stability fee, spread or
protocol fee — the wider who-pays accounting is in the engine
emulation and its documents, and must not be read into these lines.

### 6.1 BTC falls 30% — step 40, then a top-up roll

| Line | Sats | Who pays / receives |
|---|---:|---|
| Vault funded | 240,000 | 120,000 user + 120,000 HP |
| User share at step 40 (−30%) | 171,429 | To the user, in full |
| HP share before fee | 68,571 | The rest of the vault |
| CET mining fee | −200 | **Taken from the HP share**, not the user's |
| HP payout, net | **68,371** | To the HP |
| Reopened vault | 342,856 | 2 x 171,428 at the new price |
| Gross top-up needed | 102,857 | The HP must add collateral: the vault grew in sats because BTC fell |
| Roll mining fee | 200 | Funded inside the HP outlay |
| User rounding excess | −1 | User share 171,429 vs new collateral 171,428; the 1 sat offsets the outlay instead of vanishing silently |
| **HP total outlay** | **103,256** | = 102,857 + 200 CET fee + 200 roll fee − 1 sat rounding |

Reading: at −30% the user is made whole in euro terms before the
fees this example excludes, and the HP — who took the 2x long side —
has lost sats and must bring 103,256 more to keep the same face alive
in the successor vault. That top-up, at exactly the moment BTC has
fallen, is the economic heart of the design and its hardest question.
The rehearsal proves the arithmetic and the transaction; it does not
prove an HP shows up with the money in a real crash.

### 6.2 BTC rises 30% — step 160, then a withdrawal roll

| Line | Sats | Who pays / receives |
|---|---:|---|
| Vault funded | 240,000 | 120,000 user + 120,000 HP |
| User share at step 160 (+30%) | 92,308 | To the user, in full |
| HP payout, net of the 200-sat CET fee | 147,492 | To the HP; CET fee again from the HP share |
| Reopened vault | 184,614 | 2 x 92,307; the two payouts alone fund it |
| Gross HP excess | 55,385 | More than the successor vault needs |
| **HP withdrawal output** | **54,986** | = 55,385 + 1 sat user rounding excess − 200 CET fee − 200 roll fee, paid to the HP payout address |

Reading: the mirror image. The user still holds face value, now in
fewer sats; the HP's 2x long has won, and the excess leaves as an
exact withdrawal output instead of being trapped in an oversized
vault. The rehearsal runs the secret-free roll verifier before
emitting the transaction.

### 6.3 The rows nobody should skip

- **Refund:** with no oracle attestation at all, the co-signed
  timelocked refund is non-final before its locktime and confirms
  after it, returning **119,900 sats to each side** of the 240,000-sat
  vault — each side bears its own 100-sat share of that fee. Silence
  from the oracle costs time and fees, not the collateral.
- **The floor:** at 0.5x the HP share is zero and the user takes the
  whole vault minus the agreed fee. Below 0.5x there is not enough BTC
  in the vault to pay face; since 2026-12-17 a tail CET (step 301,
  section 6.4) pays the user that whole vault instead of leaving the
  refund as the only exit — still less than face, before any insurance
  fund, and the fund is finite and exists on L1 only inside a closed insured cohort epoch (DECISIONS 43).
  Base cover there is **maturity-only: an early exit forfeits it**,
  unless the epoch bought the opt-in parametric early tranche
  (DECISIONS 51).
  Never quote section 6.1 without this row.

### 6.4 The tails: steps 301 and 302, and the cliff they closed

This section exists because of a critical defect, and the history is
kept so the correction stays auditable. Until 2026-12-17 no tail CET
existed in any path. On the README's example — US$ 10,000 face, `P0`
US$ 90,000, 11,111,111 sats a side at 2x — the floor CET paid 100% of
face at −50.0%, and at **−50.1% there was no CET at all**: the only L1
exit was the timelocked refund, each side's own collateral, **49.9%
of face** to the user. About 50 points rode on a 0.1% print, a direct
bribe incentive at the floor; at −60% the refund paid US$ 4,000 (40%)
while an earlier README printed the intended clamped model, US$ 8,000;
at +100.1% the refund handed the user BTC worth 200.1% of face. The
C8 adversarial pass reproduced all of it from the code
([GATES_C7_C8.md](GATES_C7_C8.md)).

What was then built (DECISIONS 37): two more announced outcomes, so
**303 CETs a tier** in the single-oracle and both threshold-tier
paths. No new cryptography and no mechanism Bitcoin does not have
today — the per-vault event is an enumerated-outcome DLC, and tails
are two more outcomes under the same announced nonce.

- **Step 301**, price strictly below the floor: the whole vault to the
  user, HP zero, one output, the mining fee off the user because the
  HP share is zero.
- **Step 302**, price strictly above the cap: exactly the cap split,
  the fee off the HP share as usual.
- The boundary prices themselves still settle steps 0/300; one cent
  outside settles the tail. The tail `price_bps` values are sentinels
  (unbounded below/above), never prices and never roll triggers.
  Pre-tail announcements and encodings fail closed, never silently
  upgraded. Conservation, user + HP = total, holds for all 303
  outcomes in both classes.

The same example after, before fund and fees: at −50.1% tail 301 pays
22,222,222 sats = **99.80% of face** (was 49.90% by refund); at −60%
the same 22,222,222 sats = **US$ 8,000 = 80%** (was 40%); at +100.1%
tail 302 pays 5,555,556 / 16,666,666 (100.05% to the user, was
200.10%); at 1.5x and −70%, 33,333,333 sats = 90.00% (was 30.00%).
Continuous at both boundaries, and the refund is again what it was
meant to be: the exit for oracle silence only.

Evidence, with its boundary: **regtest-confirmed on the single-oracle
2x USD path, 19/19 checks** (`prototype/regtest/rehearse_tail_cets.py`)
— on the US$ 100 prototype vault, 301 confirmed as one 222,022-sat
output after the 200-sat fee, 302 as 55,556 / 166,466, and consensus
itself refused the floor/cap secret on the tail, so a step-0 reveal
does not complete 301. **Threshold-tier tails have since spent in
both tiers, 49/49** (`docs/threshold-tail-regtest-2026-12-17.md`:
301/302 stress 6-of-7 in-window and normal 5-of-7 after +3,600 s,
boundary controls, actual DKG shares; one process, mocktime). A tail is a capped split, not a
peg: below the floor the vault is worth less than face, the insurance
obligation is real and the fund pays only inside an insured epoch (DECISIONS 43; uninsured strangers: proved impossible), and above
the cap the user gains past face (125% at +150%) while the HP's gain
is capped — an HP prices that in funding. Of the DECISIONS 37 wiring
gaps, WP5 tail completion (secret-free pre-check before the nonce
burns) and the 301 redeem fee (nobody pays on 301) closed in
DECISIONS 40, with the 86,400 s refund builder floor; router quote v2
(DECISIONS 42) now admits 302 flat at the cap and refuses 301 by name
(`gap_settle` is that exit; the exit-only 301 route is built and the fresh-mint
leg refused with numbers -- a measured 28,614-sat boundary cliff, escrow is
not proceeds, DECISIONS 49). Grid v2 is wired and versioned (worst 23.2/30.0
bp against v1 50.4/83.0, bilateral; early settlement on the price-zone edge
and both v2 settlements regtest-spent 12/12, DECISIONS 47), and a vault is quoted
on its pinned grid version.

### 6.5 The cohort, for real: 5,501 buckets, tails in regtest

The per-vault form has a privacy cost: the oracle announcement names
a vault. The cohort form (DECISIONS 33, 36, 38) removes the name. One
announcement per (currency, daily maturity at 00:00 UTC), with no
vault id — the verifier refuses the field — and the tiers attest one
public fact: which global 50 bp geometric bucket the settlement price
fell into. Every vault in the cohort pre-signs against that same
announcement, so one reveal settles the cohort and a refusal censors
everyone visibly or no one. Privacy, precisely: the tiers learn no
vault id, entry, notional or party and cannot single one out; funding
amounts and timing stay public, a one-vault cohort hides nothing from
a chain observer, and that is **not anonymity**.

Originally a cohort vault signed only its band — USD prototypes,
US$ 100 at 90,000: 2x buckets 3072..3349, 1.5x 2990..3349 — so one
bucket under the floor completed nothing and the refund paid 111,111
of 222,222 sats where the floor bucket paid 221,194: the same cliff,
half the 2x vault riding on one bucket edge. The council decision
(DECISIONS 38, `docs/cohort-tail-council.md`, criteria fixed before
counting) was **full enumeration: every cohort vault signs all 5,501
buckets a tier (0..5500)** — the band at its representatives exactly
as before, below the floor the whole total to the user, above the cap
the cap split (55,556/166,666 sats on the 2x prototype, 55,556/277,777
at 1.5x). Same clamp as section 6.4, so one crash never settles two
ways; one nonce, one reveal; identical counts and byte sizes for every
vault of every class and entry, which helps privacy too.

The measured price is real and stated, not hidden: about 38.5
CPU-seconds of pre-signing a vault in release, 759,340 bytes stored,
about 1.08 MB a party on the wire; a provider with 10,000 cohort
vaults signs about 53 CPU-hours a week and stores 7.6 GB. Debug setups
cost about 293 CPU-seconds each, so cohort suites belong in release.
A cheap phone was not measured — no physical hardware exists in this
project, so phone time is an unmeasured limit. Exactly one CET ever
confirms, so network fees do not differ by shape; each party pays its
own CPU, storage and wire.

What is emulation and what is chain, exactly. Cohort band and 1.5x
cushion CETs **were spent in regtest** from threshold shares (26/26
checks, DECISIONS 36), outputs checked against a plan re-derived
without importing the code under test. The whole-table tails are
implemented in Python and Rust **in emulation**: the cliff regression
failed on the old code and passes now (every bucket settles and
conserves, clamps exact, no one-bucket jump reaches 1% of the total,
band-only plans refuse by name). **Cohort tails were then spent in
regtest, 47/47** (`docs/cohort-tails-regtest-2026-12-17.md`): lower
tail, upper tail and both floor boundaries, each from the complete
5,501-bucket table pre-signed in release, actual 5-of-7/6-of-7 DKG
shares, consensus refusing the neighbour-bucket secret. Only those
buckets spent — all-5,501 conservation stays the library regression;
USD only, chosen buckets, mocktime. The cohort
operator is in memory in one process, WP5 cohort complete and roll
refuse by name, and the driver stays 2x only (DECISIONS 36).

### 6.6 Rolls, per path — who can force what

A roll needs co-signatures, and what happens on refusal depends on
the path. This is the table to quote, not a slogan about exits:

| Path | Early ±30% roll | If the other side refuses |
|---|---|---|
| Single oracle | Built; driver and keeper rolls closed on regtest | The attested CET can be settled alone; refusal is not fee-free in v1.0 (DECISIONS 35) |
| Threshold tiers | Roll **cooperative only**: tier CETs carry `lock_time = maturity` (stress) or +3,600 s (normal) | Early settlement wired and regtest-proved (11/11, grid v2 12/12); transport built in local emulation, DKG batches/fallback proposer and executed successor not |
| Cohort | Roll **cooperative only**, same tier locktimes; WP5 cohort roll refuses by name today | Same clamp at maturity (tails regtest 47/47, section 6.5); early checkpoint spent in regtest 15/15, transport in local emulation |
| Any tail (301/302, tail bucket) | **Refused by name everywhere** | The actual price is unknown, only the boundary, so no successor can be priced from it: settle the tail, reopen on fresh terms |

Unilateral early settlement: the mechanism is decided and built at the
oracle and transaction layers (DECISIONS 41,
`docs/early-settlement-council.md`) and consensus-proved on the
threshold path in regtest, 11/11 (−40% CET about seven days before
maturity, six real DKG shares); cohort six-hourly checkpoints are
spent in regtest, **15/15**. Sessions/encoding, keeper, padding and the
runbook are built (DECISIONS 44), and since cycle 3 the per-operator
transport itself (46): separate processes, burn fsynced before any share is
on a wire, board-first reveal, a keeper polling the board with party-only
CPFP -- local emulation on one machine, no independent operator. Not built:
the DKG digit-nonce batches and a fallback proposer over those processes,
and the successor is named, not executed. The WP6 Signet roll maturing
2026-12-22 is a dated observation on the single-oracle path, and the
Signet vaults it concerns predate the tails.

## 7. Map of the tree

| Path | What it is |
|---|---|
| `README.md` / `README.pt-BR.md` | Showcase: status on two rulers, diagram, worked example, full-vision weights |
| `MANUAL.md` / `MANUAL.pt-BR.md` | This manual |
| `V1_RULER.md` / `V1_RULER.pt-BR.md` | Closed v1.0 denominator: 37 slices, evidence, honest limits. The authority on progress |
| `WHITEPAPER.md` / `WHITEPAPER.pt-BR.md` | Full design, including later-currency sections |
| `MANIFESTO.md` / `MANIFESTO.pt-BR.md` | Why this exists, plain language |
| `ROADMAP.md` | Phases 0–5 and hard gates |
| `DECISIONS.md` | Numbered decision record; the file itself is the authority, no count is pinned elsewhere |
| `DECISIONS_PENDING.md` / `.pt-BR.md` | Short open list, with triggers |
| `ADVERSARIAL_AUDIT_2026-12-17.md` | Public error catalogue from the external adversarial audit |
| `ARCHITECTURE.md`, `RISKS.md`, `SECURITY.md` | Architecture, risks, reporting |
| `PHASE1_PLAN.md` / `.pt-BR.md` | Signet prototype record |
| `CHANGELOG.md` / `.pt-BR.md` | Design versions, versioning rule, honest label |
| `CONTRIBUTING.md`, `LICENSE` | How to contribute; MIT |
| `spec/params.json` | Single source of truth for decided parameters |
| `simulate.py` | Whitepaper arithmetic, offline, standard library only |
| `tests/` | Independent re-derivation of the simulation and whitepaper math |
| `scripts/` | Docs-sync, currency-math audit, property verifiers, stress ABM, environment check |
| `docs/` | Dated design notes and council records, EN/PT-BR where paired |
| `prototype/runbook.md` | Operator procedure: preflight, Signet run, dry-run ledger, full suite in section 6 |
| `prototype/sfd-vault/` | Rust crate: terms, CET grid, Taproot DLC transactions, adaptor signatures, verifiers, WP5 setup binary |
| `prototype/oracle/` | Oracle rounds, DLC attestation, threshold/FROST modules, transport, tests, recorded rounds |
| `prototype/*.py` | Lifecycle ledger, engine, AMM, router, insurance, forwards, keeper, fee market, CLI, WP5 driver — emulation unless a document says chain |
| `prototype/regtest/` | Consensus rehearsals and their documents (WP5/WP6, SATBRL, keeper, threshold, fee market) |
| `prototype/tests/`, `prototype/oracle/tests/` | The prototype and oracle suites of section 4.3 |
| `prototype/WP1_ENVIRONMENT.md` | Reference environment record: tool versions, wallets, funding history |

A reading order that works: README, this manual, the ruler, then the
whitepaper with `simulate.py` open beside it, then DECISIONS.md for
any parameter you want to argue with.

## 8. Common errors — all of these really happened

- **Wrong directory.** Test discovery or a `scripts/...` path run from
  inside `prototype/`, or `cli.py` run from the root. Several oracle
  tests import `prototype.*`, so the root is not a preference, it is
  the documented invocation. An earlier runbook edition mixed roots
  silently; that was a defect in the document, and it is why every
  block now states where it runs.
- **`No space left on device` in the WP5 tests.** Your `TMPDIR` is a
  small tmpfs. This failed the 24 round-trip tests for real on
  2026-12-17. Point `TMPDIR` at a roomy real disk (section 4.3) and
  re-run; do not record the run as a pass or as a code failure.
- **A stale or missing WP5 binary.** A binary left over from an older
  build can make the suite pass against Rust code no longer in the
  tree. Keep `SFD_REQUIRE_WP5_BIN=1` set so missing or stale fails
  loudly, and rebuild through the cargo line instead of deleting the
  gate.
- **An oracle round older than 600 seconds fails verification.**
  Correctly. The freshness window is a safety rule, not flakiness:
  verify promptly, or take a fresh round. Never widen the window to
  make an old round pass.
- **Halt, exit 2.** A halt file means no signature was issued and
  nothing may settle on that round. It is the oracle refusing to
  attest a divergent price. Investigate the divergence; do not retry
  until it signs.
- **RPC error -28, "Loading wallet…".** Wait. After a restart the
  daemon is down and wallets are unloaded, and wallet loading can
  take minutes. -28 means not yet, not failure.
- **A UTXO copied by hand.** A value wrong by 100 sats signs fine and
  only fails at broadcast — this happened, and setup now verifies
  each UTXO specification on chain before building. Take outpoints
  from the corroborated chain view, never by hand from an explorer or
  a transaction hex.
- **Reusing an oracle nonce.** Never. Two reveals under one nonce
  recover the oracle key, which is also why two vaults never share a
  nonce. The registry burns the nonce before the reveal leaves the
  process and refuses any different attestation under it; if the
  output is lost after the burn, the recorded identical attestation
  can be recovered — a different outcome never can. Do not work
  around a refusal here, and never overwrite a nonce whose
  announcement may already have been shared.
- **`--broadcast` refused by `cli.py`.** By design. The dry-run ledger
  builds no transaction, signs nothing and broadcasts nothing;
  on-chain steps belong to the WP5 driver and the runbook, with their
  confirmation gates. A refusal is the boundary working.
- **Reading a skip, a count or a status as a result.** A skip is never
  a pass, a discovery count is not a run, a broadcast is not a
  confirmation, and a completed-but-never-broadcast CET is not a
  settlement. This tree is pedantic about those words because each
  one was once nearly claimed early.

## 9. What each proof proves, and what it does not

| Evidence | Proves | Does not prove |
|---|---|---|
| `simulate.py` | The stated arithmetic on illustrative rates, reproducibly | A peg, liquidity, solvency, or that anyone pays |
| Root `tests/` + currency-math audit | The numbers re-derived independently; shared mistakes surface | That declared scenarios resemble a real market |
| `check_docs_sync.py` | Docs, parameters and declared counts agree with the tree | That any suite passed; counts are not runs |
| Rust tests | Terms, CET grid, transaction shapes, adaptor signatures and verifiers behave as specified, including refusals | Consensus acceptance, relay, or live fees |
| Prototype / oracle suites | Accounting, state machines, threshold crypto and transport logic under stated assumptions | Independence: one process holds the operators; loopback is emulation |
| Regtest rehearsals | Real consensus rules accept the correct transactions and reject the wrong-step, early and cross-tier ones, on a local chain | Live fees, peers, mempool behaviour at scale, liquidity, a peg. Free coins, movable clock, test oracle where stated |
| Signet WP5, block 335268 | USD and EUR vaults funded and settled on a public test network under **one** oracle round, payouts checked against the arithmetic | Threshold operation, independent operators, a roll (due 2026-12-22, an observation), real capital, a peg |
| Threshold CETs on regtest | Actual DKG 5-of-7 / 6-of-7 shares can complete both tier CETs; consensus rejects the cross-tier secret | That seven independent operators exist, a real network, or a commercial feed. One process held the operators |
| Tail rehearsals (19/19, 49/49, 47/47) | Steps 301/302 single-oracle; both threshold tiers; cohort lower/upper/boundary buckets from full tables — real consensus, actual DKG shares, wrong secrets refused | Operator independence (one process), a live feed, Signet tails, a real gap, live fees, or that the fund pays outside an insured epoch (closed cohort fund: regtest 24/24, Rust v2 fee output built 18/18 and early transport built in local emulation, DECISIONS 48/46; chunked fund-setup protocol and roll-tx fee output still open) |
| Cohort band/cushion regtest (26/26) | Threshold shares spent cohort band and 1.5x cushion CETs; outputs checked against an independently re-derived plan | Operator independence or a live cohort (tails: the row above) |
| Cohort whole-table emulation | All 5,501 buckets a tier settle and conserve; clamps exact; no one-bucket jump reaches 1% of the total; band-only plans refuse by name | All 5,501 buckets spent on chain (four tail buckets did), phone cost (unmeasured — no physical hardware), liquidity or a peg |
| Stress ABM and who-pays ledger | Consequences of **declared scenarios**: haircuts quantified, small-vault fee breakevens, conservation per path | Measurements. Daily steps, constant funding, no HP hedging or capital cost where the document says so |
| Oracle liveness harness | Fail-closed behaviour under the stated fault bound, in emulation | Full Byzantine liveness, real sockets, clock skew, denial of service |

The one-sentence version: the prototype path on test networks is
proved; a peg, solvency under a real gap, hedge-provider or LP
capital showing up, and seven independent operators existing are not.

## 10. Honest post-v1.0 limits

Summarised here; the authority, with triggers, is the limits section
of [V1_RULER.md](V1_RULER.md). Open C7/C8 gate remainders —
DKG batches and a fallback proposer, the chunked fund-setup protocol, the
roll-tx v2 fee output, the 28,614-sat cliff and first-come ledger draw, the
complete run, green hosted CI,
hidden clients, the closing council — are **not** in this
list: they are open gate items in [GATES_C7_C8.md](GATES_C7_C8.md),
and calling them post-v1.0 limits to close a percentage would be a
false 100%. These are limits, never gates dressed
as progress and never "waiting" items that make the percentage look
blocked rather than bounded:

- **Mainnet and real money** — only on the author's new express
  decision, plus the roadmap gates. Nothing in this manual is a step
  towards deploying real funds.
- **Fungible Tier-2 SATX, omnibus vaults, passive self-custody,
  tradable BULL2** — reopened only on evidence: a mature verifiable
  bridge or demonstrated demand, plus the DECISIONS 23 gates.
- **Rollup mint/redeem and its contract layer** — trigger: a
  target-testnet forced-exit demonstration.
- **Absolute 6-of-7 L1 enforcement** beyond the 3,600-second priority
  window — trigger: new covenant or introspection capability in
  production Bitcoin.
- **Seven independent operators, a real network, a vetted secure
  channel, commercial intraday FX** — trigger: real operators and
  real feeds. Today: one oracle on Signet, threshold shares in one
  process.
- **Independent external audits and formal proof.** Property grids
  and adversarial passes are evidence, not an audit and not a proof.
- **Adoption, live liquidity, real HP/LP capital, peg and solvency
  under a real gap, the cap ladder over real months, live forwards, a
  public testnet or bug bounty with third parties.**
- **Phase 4 scale and Phase 5 long-tail currencies** beyond
  USD/EUR/BRL, and a non-BTC tranche unless a design answers custody
  and issuer, or fee revenue grows by an order of magnitude.

And the mandatory label, whenever v1.0 closes: **100% of the
design/motor/simulations on the closed ruler, NOT a product —
adoption zero, no live liquidity, real stability/peg unproven,
mainnet only on the author's new express decision.** A false 100% is
prohibited. Today the count is 36/37 = 97.3%, C7 reopened because the first
hosted push run was unrunnable (DECISIONS 53 applied, 2026-12-18;
it closes again only on a green hosted push run), with the full
vision at 40.8%.

## 11. Reporting a defect, or contributing

The full rules are in [CONTRIBUTING.md](CONTRIBUTING.md); this is the
short form. At this stage the most useful contributions are checking
the math, challenging the trust assumptions and the AMM design,
adding a currency with its oracle diversity review, improving the
simulation with reproducible numbers, and fixing documentation or
translation drift. A short, checked correction beats a long,
unverified proposal.

For a defect — including "this manual told me to do X and X failed",
which stays a first-class defect after C6 — include:

- the track (A, B, C or D), the exact command, the directory you ran
  it from, the exit code, and the output, trimmed to the failure;
- your platform and tool versions, and whether `TMPDIR` was a tmpfs;
- the exact tree you ran, so the failure can be reproduced or shown
  already fixed;
- what you expected, and which document led you to expect it.

```bash
python3 --version
git rev-parse HEAD
```

Then, per [CONTRIBUTING.md](CONTRIBUTING.md): open an issue first for
anything larger than a typo, describing the problem and the proposed
change; fork, branch, and open a pull request against `main`; keep
public docs in American English and update the Portuguese version in
the same pull request when you change a paired document; and never
change numbers, parameters or payout logic without showing the
recomputed simulation output that supports the change. If your change
alters any printed number, say so explicitly and explain why.

Ground rules that do not bend: no real funds, ever, at this stage, and
never ask others to send any; no promises that SFD is live, audited,
trustless or certain to hold a peg; no financial, legal or tax
advice; no private keys, nonce secrets, wallet files or personal data
in issues, logs or commits. Security-sensitive reports follow
[SECURITY.md](SECURITY.md).

Thank you for checking instead of believing. That is what this
laboratory is for.
