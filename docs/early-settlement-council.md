# Unilateral early settlement: council decision with numbers (2026-12-17)

Status: decided by the internal council, implemented and tested the
same day; the integrator numbers it in `DECISIONS.md`. This is
`GATES_C7_C8.md` C8 remainder 2. Design, motor and simulations,
**not a product** — adoption zero, no live liquidity, real
stability/peg unproven. Signet/test only; no mainnet, no real
funds, no token, no hardware or external actor in the denominator.

## The defect, and the sentence that governs everything below

Tier CETs carry absolute locktimes — stress at maturity, normal at
maturity + 3,600 s — so the ±30% early roll was cooperative only.
A counterparty who refuses at −35%, plus a fall to −70%, settled
at the tail clamp at maturity (60% of face at 2x) instead of
locking in near the trigger. Only the single-oracle path settled
an attested CET alone.

**Bitcoin today has no covenant, no price and no transaction
expiry.** A pre-signed CET can be non-final before a time
(nLockTime), never invalid after one, and encrypted under an
oracle outcome point, never conditioned on the market. Therefore
every real shape depends on the threshold oracle attesting. This
decision does not remove oracle trust; it removes the
*counterparty* from the exit, at the lowest nonce, CET and
discretion cost the council could count. Any claim stronger than
that would be false, and none is made here.

## Criteria, fixed before counting

1. **Unilateral in fact:** after a public attestation, one party
   alone (or a keeper) completes and broadcasts; no counterparty
   signature, no new interactive round.
2. **No new trust amount:** the bribe ceiling and threshold must
   not exceed the maturity stress attestation's; new *timing*
   discretion must be named and bounded, never hidden.
3. **Completeness:** every price past the trigger, tails included,
   completes exactly one CET; nothing in the band completes
   anything; no cliff at a rounding edge.
4. **Delay:** worst-case time from trigger to a broadcastable CET,
   against stated crash paths (arithmetic, not forecasts).
5. **Recurring cost, measured units:** CETs, pre-signing CPU,
   receiving gate, storage, wire, nonce DKGs, on-chain fees and who
   pays each line.
6. **Races and expiry:** early vs maturity vs refund, stale CETs,
   private reveals, fee bumping, refund grace.
7. **Privacy kept where it existed:** the cohort oracle still
   learns no vault.
8. **Implementable and provable in the existing code** — library
   tests plus consensus, not a paper shape.

Unit costs are the measured ones of `docs/cohort-tail-council.md`
(3.5 ms pre-signing a CET both parties in release, 0.35 ms gate,
69 stored bytes, 98 wire bytes a party). Full output:
`scripts/early_settle_options.py`. Declared examples: USD
prototypes, US$ 100 at 90,000, 7-day vault.

## Per-vault threshold: the options, counted

| shape (2x / 1.5x) | new CETs | sign s | stored B | nonce DKGs | delay |
|---|---|---|---|---|---|
| unlock the stress maturity grid | 0 | 0 | 0 | 0 | hourly |
| **first-passage early event** | **184 / 196** | **0.64 / 0.69** | **12,696 / 13,524** | **1 a vault** | **hourly** |
| checkpoint-bound messages, 6 h | 4,968 / 5,292 | 17.4 / 18.5 | 342,792 / 365,148 | 1 a vault | 6 h |
| separate nonce a checkpoint, 6 h | 4,968 / 5,292 | 17.4 / 18.5 | same | 27 a vault | 6 h |
| checkpoint-bound, hourly | 30,728 / 32,732 | 107.6 / 114.6 | 2.12 / 2.26 MB | 1 a vault | hourly |
| UTXO-advance chain, 6 h | 4,996 / 5,320 | 17.5 / 18.6 | 344,724 / 367,080 | 1–27 | 6 h + advances |
| early tail attestation only | 2 | ~0 | 138 | 1 | hourly, tails only |

The insight the table turns on: an enumerated DLC event need not
name a time. "Which trigger step does the hourly TWAP first reach,
if any" is one event with 184/196 outcomes and one nonce — ordinary
DLC, no new cryptography, the one-shot burn unchanged. Binding a
checkpoint into every message multiplies CETs by the checkpoint
count to buy timestamp auditability the signed hourly rounds
already give: an attested step no hourly TWAP reached is provably
false against them. A separate nonce a checkpoint adds 27 DKGs a
vault for the same CETs and lets a threshold attest several
checkpoints, which is worse. Unlocking the stress maturity grid is
free and was rejected on criterion 2: six colluding operators
could settle *any* step, in-band included, at any time, and the
early reveal would burn the maturity attestation. A tail-only
event locks in nothing between −30% and the floor, which is most
of the protection. CSV clawbacks and tapscript variants fail for
the reasons `oracle_set.rs` already records (a CSV from funding is
satisfied long before settlement; a commit that spends the output
invalidates the CET meant to claw it back), and covenant shapes
are not Bitcoin today.

**Decided, per-vault:** one extra stress-tier (6-of-7) event a
vault, fresh nonce distinct from both maturity nonces, outcomes =
steps at or past ±30% plus both tails (2x: steps 0–40, 160–300,
301, 302; 1.5x: 0–66, 174–300, 301, 302), CET locktime =
`starts_at` (one TWAP hour after creation), domain-separated
message binding vault, step, split and window, FROST-signed
announcement. The operators evaluate the existing hourly round
price (the stress-TWAP selection) and attest the first close at or
past the trigger inside `[starts_at, maturity)`, or nothing ever.
Normal tier gets no early event: five operators must not be able to
settle a vault mid-life, and a second early nonce would only add a
race.

Delay, stated paths: a log-linear fall from −30% to the −50% floor
in 24 h, worst phasing, settles at 0.690 P0 with hourly evaluation,
0.644 at six-hourly, 0.500 daily. In a 6 h crash to the floor,
hourly still catches 0.662 P0; six-hourly can miss to the floor.
Past the floor the tail pays the whole vault (80% of face at −60%,
60% at −70%), so bounding delay is exactly bounding that loss —
within the TWAP's own lag, which no checkpoint schedule removes.

## Cohort: why the same trick is impossible, and what replaces it

A shared, vault-agnostic nonce cannot attest the first passage of
a trigger it does not know, for a vault it cannot see, and its one
reveal must serve everyone. Cohort checkpoints must therefore
attest **unconditionally** on a standing schedule, and the vault
pre-signs only what should settle it. Then enumeration is the
killer: 5,377 of the 5,501 pinned buckets are outside ±30% of the
prototype entry, because the clamped tails are thousands of
buckets wide. Reusing the intermediate daily cohort events costs
32,262 CETs a vault (112.9 sign-seconds, 2.23 MB) for daily delay.
A windowed event around a reference price re-opens the refusal in
a volatile week that the cohort-tail council rejected, and still
enumerates every fine bucket below the floor inside the window.

**Decided, cohort:** six-hourly stress checkpoints (00/06/12/18
UTC), each attesting the checkpoint TWAP bucket digit by digit —
base-4, 7 digits, 7 nonce DKGs a checkpoint a currency (84 a day
over three currencies, batched ceremonies; the maturity cohorts
already run 6 a day, and this is the real operator price, stated).
A vault signs the in-band trigger buckets finely, at the maturity
split of the representative, and the tails as dyadic digit
prefixes at the clamped split: **171 rows a checkpoint at 2x**
(154 fine + 17 prefixes), **264 at 1.5x** (236 + 28). An in-band
reveal completes nothing because nothing was signed for it. CET
locktime is the checkpoint, so leaked digits cannot settle early.
An exact week signs 28 checkpoints (a 7–8 day cohort vault up to
31): 4,788 CETs at 2x (16.8 sign-seconds, 330,372 B) beside the
11,002 maturity CETs already accepted, 7,392 at 1.5x. Daily would
quarter that and settle a 24 h crash at the floor; hourly would
cost 28,557 CETs and 504 DKGs a day. Six-hourly is the council's
balance, and the asymmetry is declared: **a cohort vault can wait
up to six hours plus TWAP lag where a per-vault vault waits up to
one.** That is the price of the oracle not knowing the vault.
Counts move a little with entry price (prefix alignment, band
position), so cohort early sizes leak roughly what the maturity
band sizes leaked before full enumeration — a privacy regression
against criterion 7, bounded to size metadata, named rather than
padded away in this round.

Base-4 against its neighbours: base-2 needs 13 DKGs a checkpoint
for a few fewer prefixes; base-16 needs 4 and pays 207/312 rows.
Seven DKGs and 171/264 rows is the measured middle.

## Adversarial pass on the chosen design

- **Oracle attests early or lies.** Six of seven can fabricate a
  trigger step at any time after `starts_at` (per-vault) or a false
  bucket at a checkpoint (cohort; the locktime still holds it to
  its checkpoint). The ceiling is the counterparty share — 111,111
  sats on the 2x prototype, 222,222 at 1.5x — exactly the fabricated
  maturity attestation's ceiling, same threshold. New: timing, and
  per-vault the choice of step inside the trigger zone if the
  threshold delays. A delayed attestation settles at a real later
  price; a fabricated one is provably false against the signed
  hourly rounds, which is evidence, not prevention. No in-band
  outcome exists to fabricate.
- **Grinding.** The trigger edge is continuous to one grid step
  (the tails removed the cliff; the early sets inherit it), the
  TWAP is the existing stress selection, and the grid deviation
  already on record (50.4/83.0 bp worst) bounds what nudging a
  close across a step can earn. Cohort trigger reads the bucket
  representative: half a bucket, about 25 bp, of edge fuzz,
  declared.
- **Double spend, early vs maturity vs refund.** Three spends of
  one UTXO; at most one confirms, by consensus. Proved in regtest:
  after the early CET confirms, the refund past its locktime is
  refused as spending a gone output. The library tests assert one
  shared input and conservation on every early CET.
- **Stale CETs and the free option.** No early CET expires; Bitcoin
  has no expiry. With a *public* reveal either side can broadcast,
  and waiting is weakly dominated for the losing side in sats
  (recovery lets the winner use the stale CET, a further fall lets
  the winner take the maturity tail), so a vigilant party or keeper
  settles at once. Vigilance is not new: the 3,600 s stress window
  and the day of refund grace already assume a watcher. The hard-expiry alternative — pre-signed advance transactions moving the
  UTXO each epoch — needs the same vigilance (someone must confirm
  each advance), pays an on-chain fee an epoch if walked, and
  multiplies the set, to expire a CET either party could have
  broadcast; rejected with its numbers above. What remains real: a
  threshold revealing **privately** to one party hands it a free
  option until maturity, and a sleeping party can lose a race it
  could have won. Corrected 2026-12-18 (DECISIONS 50): once the six
  shares are released pairwise, **any one signer** can aggregate
  privately -- the private reveal needs one signer, not six; six
  colluding operators are the larger power, and could already fabricate
  maturity, so the trust amount is unchanged; the reveal must go to
  the public board, and no script today removes this.
- **Refusal.** User, provider or both can refuse everything after
  funding; the attested CET needs none of them. If the *oracle*
  refuses or is silent, nothing early happens and the vault is
  exactly today's vault: maturity tiers, then refund. Early
  settlement is an added exit, never a new dependency for the old
  ones — the maturity nonces are separate and unburned by it.
- **Fees.** Fixed agreed fee, sequence `0xFFFFFFFE` (locktime on,
  no RBF), CPFP through the broadcaster's own payout
  (`fee_market.py`). The user output always exists; on the
  single-output floor tail the provider has no output to bump
  through and is paid nothing by that CET anyway. An early CET has
  the remaining life plus the refund grace day to confirm, a far
  wider window than the maturity stress hour. Who pays: the agreed
  fee from the HP share, the user only the floor shortfall, a CPFP
  bump the bumper alone; each party its own CPU/storage/wire;
  operators the DKGs counted above.
- **Nonce discipline.** One reveal a nonce, per signer, burn before
  release, below-threshold refused before the burn, per-share
  verification, announcement R distinct from every pinned point,
  duplicate adaptor points refused in the transaction layer (one
  reveal must never complete two CETs), MuSig2 seeds bound to the
  CET sighash. A second attestation share refuses in tests on both
  paths.
- **Re-timing and replay.** Locktime and window are in the sighash
  and the per-vault message; domains separate early, maturity,
  digit and announcement bytes; a re-timed or tail-missing received
  set refuses at the secret-free gate.

## What was built, and its evidence

- `prototype/oracle/early_settlement.py` — both events, signed
  announcements, first-passage rule as code, digit checkpoints,
  cohort plan and completion from a public reveal.
- `prototype/sfd-vault/src/early_settle.rs` — per-vault plan judged
  in Rust (byte-identical messages), generic early outcomes,
  pre-sign, receiving gate, completion from the reveal alone.
- `prototype/oracle/tests/test_early_settlement.py` (12 tests) and
  the Rust module tests (4) — outcome sets, price sweep, coverage of every
  attestable bucket, conservation, in-band nothing, forged share,
  second reveal, hostile plans.
- `prototype/regtest/rehearse_early_settlement.py` — threshold
  path under consensus: non-final before locktime, wrong-step
  reveal refused by consensus, −40% CET confirmed about seven days
  before maturity from six real DKG shares, refund dead afterwards.
  **11/11 checks passed** on the run of 2026-12-17 (non-final
  before locktime, wrong-step reveal `Invalid Schnorr signature`
  from consensus, outputs 185,185 / 36,837, refund
  `missing-inputs`).

## Exact trust model and what remains

Trusted: at least two of seven stress operators honest enough not
to fabricate or privately reveal (6-of-7 to attest), the hourly
TWAP inputs as already trusted, a watcher for the party who wants
the exit, and Bitcoin consensus. Not trusted: the counterparty,
after funding. Not proved: operator independence or transport (one
process holds shares here, as in `threshold_dlc.py`), the two-party
signing sessions and encoding for early sets, driver/keeper/autoroll
wiring (an early settlement pays out; reopening a successor is
still a cooperative roll or a fresh vault), a cohort checkpoint
spend in regtest, checkpoint announcement lead time and board
publication in the operator runbooks, padding cohort early sizes,
and any live price, liquidity or peg. The cohort delay asymmetry
and the private-reveal option are limits of Bitcoin today plus this
trust model, not TODOs dressed as limits.

Judgment for the integrator: the mechanism of C8 remainder 2 —
unilateral early settlement on both paths, in Bitcoin today — is
designed, implemented at the oracle and transaction layers, and
consensus-proved on the threshold path. Whether the remainder
*closes* on the v1.0 ruler depends on whether the ruler demands the
sessions/encoding/driver wiring and a cohort regtest spend inside
it; those are named above, unbuilt, and this document does not
close them by adjective.
