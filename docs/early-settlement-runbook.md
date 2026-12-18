# Early-settlement operator runbook: lead time, board, transport

Status: procedure for the decided design
(`docs/early-settlement-council.md`), written in the wiring
round. Design, motor and simulations, **not a product** — no
operator runs this, no live board exists, adoption zero.
Signet/test only; no mainnet, no real funds.

## Cohort checkpoints: the standing calendar

Checkpoints attest unconditionally at 00/06/12/18 UTC, so they
must be announced before any vault that signs them is funded —
a checkpoint announced after funding cannot be in a pre-signed
set, and a vault missing its early checkpoints is silently back
to cooperative-only rolls. The rule that prevents that:

- **Rolling ten-day window.** At any moment, every checkpoint of
  the next ten days, all three currencies, is announced and
  board-published. Ten, not eight: maturity cohorts carry an
  8-day minimum lead (`MIN_LEAD_DAYS`), a vault lives 7–8 days,
  and the window must cover a vault funded at the last moment a
  cohort allows, plus a day of operator failure. A window that
  shrinks below nine days is an incident, not a backlog.
- **Daily DKG batch.** Each day the stress operators run the
  digit-nonce DKGs for the day entering the window: 4
  checkpoints × 7 digits × 3 currencies = **84 nonce DKGs a
  day**, beside the maturity cohorts' 6. This is the council's
  counted operator price; batching the ceremonies is what makes
  it a routine instead of 84 meetings. Announcements are
  FROST-signed in the same batch and published together.
- **A vault pins or refuses.** The driver funds a cohort vault
  only when every checkpoint of `checkpoints_for_vault` is
  present, signed, and under the pinned stress key. A missing
  checkpoint is a refusal to fund with early settlement
  promised, never a shorter plan signed quietly.

## The board: where reveals go, and in what order

The private-reveal free option is the design's named limit, and
procedure is the only thing bounding it today:

1. A checkpoint reveal (or a first-passage attestation) is
   published to the authenticated public board
   (`prototype/oracle/bulletin_board.py` shape) **before** it is
   sent to any party, keeper or driver, and never to one party
   alone. Private reveal needs only **one signer** once the six
   shares are released pairwise (corrected 2026-12-18, final
   adversarial M4 -- this runbook said six): that signer can
   aggregate and broadcast before the board, fixed outputs and
   the signed outcome, a head start of seconds. Six colluding
   operators attesting an outcome no price named is the larger,
   separate case. An operator asked for a private reveal refuses
   and posts the request's existence to the board.
2. Shares travel operator-to-operator over the authenticated
   transport; only the aggregated, verified reveal reaches the
   board. A share is never published: below-threshold shares are
   useless to honest readers and useful to whoever collects six.
3. Keepers poll the board, not the operators. `early_keeper.py`
   takes caller-supplied reveals precisely so the polling loop
   is replaceable, and `early_board_keeper.py` is that loop
   (whole-chain re-verification, mempool watching, party-only
   CPFP); a keeper that cannot reach the board alerts
   within one checkpoint interval, because a sleeping watcher
   is the vigilance the design assumes, absent.
4. Board entries are append-only evidence: a reveal that
   contradicts the signed hourly rounds is provably false
   against them, and the board is where that proof lives.

## Per-vault first passage

- The early event is announced with the maturity set, before
  funding, nonce distinct from both maturity nonces
  (`refuse_nonce_hexes`). No announcement, no early promise.
- Operators evaluate the existing hourly stress TWAP; the first
  close at or past ±30% inside `[starts_at, maturity)` is
  attested and board-published within the hour it closes.
  Delay inside the trigger zone settles at a real later price —
  and is visible against the signed rounds, which is why the
  deadline is stated rather than trusted.
- Nothing past the trigger, nothing attested, ever. The nonce
  stays unburned and the vault is exactly today's vault.

## Transport per operator — built in local emulation (cycle 3)

Built 2026-12-17 (DECISIONS.md section 46,
`docs/early-operator-transport-2026-12-17.md`): one operator,
one process, its own encrypted locked state; an operator attests
only its own observation; every nonce of the event burns in one
fsynced save before any share is on a wire, and a restarted
process re-sends the exact envelopes and refuses a different
outcome by name (proved across SIGKILL); shares encrypted
pairwise to every signer; aggregation atomic with the board's
write-once slot, so no function returns an unpublished reveal;
clock discipline against checkpoint times; a keeper polling the
board, watching the mempool, CPFP only where it is a party.

What the requirements above still owe, exactly: provisioning is
not the DKG ceremony (the split saw every share), so the daily
digit-nonce batches -- transcripts verifiable per digit, a day
signed only when the whole day verifies -- and a fallback
proposer schedule are not driven over these processes yet.
Noise_XX and the Joint-Feldman key bias stay declared limits;
independent operators, a live network and public board are
post-v1.0 by nature. Regtest rehearsals that hold shares in one
process still say so; the transport tests are the separate-
process evidence, on one machine.

## Failure table

| failure | result |
|---|---|
| checkpoint DKG batch missed a day | window shrinks; incident below nine days; vaults already funded keep their pinned checkpoints |
| threshold silent at a checkpoint | nothing early happens; maturity tiers and refund unchanged |
| reveal published late | CET still broadcastable (no expiry); keeper settles on sight; lateness visible on the board |
| keeper down | either party can broadcast the public reveal; the exit does not depend on the keeper |
| board down | reveals wait for the board; no private fallback channel |
| operator restart | burn state from disk or the operator stays out of that event |
