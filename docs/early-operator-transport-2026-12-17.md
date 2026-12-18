# Per-operator early transport built: processes, burn, board, keeper

Cycle-3 slice (2026-12-17), the one named code item the wiring
round left unbuilt (`docs/early-settlement-wiring-2026-12-17.md`,
DECISIONS.md section 44; requirements in
`docs/early-settlement-runbook.md`, whose "specified, not built"
section this record supersedes for the integrator to stitch).
Design, motor and simulations, **not a product** — adoption
zero, no live oracle or board, real stability/peg unproven.
Signet/test only; no mainnet, no real funds, no hardware.

## What exists now

`prototype/oracle/early_transport.py` — one stress operator for
one early event, both paths (cohort checkpoint, seven digit
nonces; per-vault first passage, one nonce), as a real separate
process (`python -m prototype.oracle.early_transport CONFIG`),
reusing the oracle's machinery and inventing no cryptography:
`transport.py` envelopes (pinned roster, session bound to roster
+ purpose + announcement hash, sequence/chain equivocation
evidence, ECDH + ChaCha20 + HMAC for confidential kinds),
`socket_carrier.py` loopback nodes, `operator_state.py`
encrypted locked fsynced state, `bulletin_board.py` signed
hash-chained write-once slots in one locked file.

- **An operator attests only its own observation.** No control
  channel can command a bucket; the outcome comes from local
  configuration (its price source; a stated outcome in this
  emulation). A rogue peer cannot burn an honest nonce on a
  bucket that operator did not see.
- **Proposal, verified by each signer.** A designated proposer
  that has seen six identical signed observations names the
  outcome and signer set; an operator signs only if the outcome
  is its own observation and it has itself seen every signer
  observe it. Clock discipline: silence before the checkpoint /
  `starts_at`, early or implausibly future observations refused.
- **Burn durable before any share is on a wire.** All nonces of
  the event burn in one fsynced state save — outcome, signer
  set, the exact encrypted envelope per signer, the sender
  chain — and the nonce secrets are destroyed in the snapshot.
  Restart re-sends the exact envelopes and refuses a different
  outcome, set or local observation by name.
- **Shares encrypted pairwise to every signer**, never plaintext
  (six plaintext shares are the reveal, to any observer) and
  never only to the proposer (whose death would be the nonce's).
  Any signer can aggregate; the proposer at once, others after a
  grace interval.
- **Aggregation and publication are one code path.** Per-share
  verification with identifiable abort, whole-reveal
  verification, and the board's write-once slot under lock,
  atomically renamed and fsynced, is the reveal's first and only
  destination. No function returns an unpublished reveal. A
  different reveal already standing is evidence, refused.

`prototype/early_board_keeper.py` — the watcher fed: board
polling with whole-chain re-verification (a checkpoint reveal
serves every vault that signed it; locktime waits retry at the
locktime the keeper named; a refused reveal is recorded once;
an unreadable board alerts after a stated silence), mempool
watching, and CPFP firing through `fee_market.py`. Precisely: a
third-party keeper **cannot** bump an early CET — CPFP spends a
parent output, and the outputs belong to the parties — so CPFP
exists only for a watcher that is a party, per-vault output, cap
and target stated, refusals recorded with their numbers, child
unsigned for the party's own wallet.

## Evidence

- `prototype/oracle/tests/test_early_transport.py`, **10 tests**:
  six real processes (distinct PIDs, separate state, operator 7
  down) attest a checkpoint bucket over loopback sockets, the
  reveal verifies digit by digit, and the keeper settles from
  the board alone; a process killed with SIGKILL after burning,
  restarted with a different observation and then proposed a
  different outcome, refuses the second reveal and keeps the
  exact share envelopes; rogue share (real identity, bad scalar)
  is an identifiable abort naming signer 6, nothing published;
  forged signature, foreign session, equivocating observation,
  non-proposer proposal and in-band outcome refused; an operator
  never burns on an outcome it did not see; clock silence;
  fallback publication when the proposer stops; board write-once
  conflict and tamper refused; shares confidential on the wire.
- `prototype/tests/test_early_board_keeper.py`, **6 tests**:
  locktime wait then settle once, signed-but-forged reveal
  refused once, stuck settlement bumped inside the cap and only
  once, cap refusal recorded never shrunk, confirmed needs no
  bump, unreadable board alerts once after the stated silence.

## Exact remainder, not dressed up

- **Provisioning is not the DKG ceremony.** The split into
  per-operator encrypted state starts from shares one process
  made (`frost.dkg`), as every rehearsal did; after the split no
  process holds another's share, but the split saw them all.
  `dkg_transport.py` runs a real DKG over authenticated envelopes
  for tier keys; driving the digit-nonce batches (84 a day) and
  the daily announcement signing — a day signed only when the
  whole day verifies, transcripts per digit — through these
  processes is the named next slice, not claimed here.
- **Noise_XX remains the declared limit**
  (`docs/sol10-noise-xx.md`): no vetted library in this
  environment, none hand-rolled. Authentication is the existing
  identity signatures; share encryption is the existing
  prototype-grade pure-Python envelope composition, not
  constant-time, no channel forward secrecy, metadata visible.
- **One designated proposer per event.** If it never proposes,
  the event attests nothing — safe, a liveness failure.
  Re-designation is safe only before any share burns; an
  equivocating proposer can waste a nonce, with the two signed
  proposals as evidence (FROST is not robust against
  non-cooperation). No fallback proposer schedule yet.
- **The fund setup session is not transported, with the price.**
  Its members are vault holders, not this roster. The draw table
  is more than 3,000 buckets (locked by test), two tiers,
  65-byte adaptor pre-signatures: over 390 KB a member before
  framing, over 25 MB at the 64-member cap, past the 64 KiB
  envelope cap many times over, and `verify_epoch_package`
  recomputes every pre-signature — over 384,000 adaptor
  verifications a member at the cap, in pure Python. It needs a
  chunked manifest protocol over a member roster and fast
  (Rust) signing/verification first; a subset demo would prove
  the subset, so none is offered.
- **Post-v1.0 by nature:** independent operators, a live
  network and public board, peer discovery, spam/DoS defences,
  real price sources and clock synchronisation, snapshot
  rollback anchoring (`operator_state.py`'s stated limit).
  Private reveal takes **one signer, not six** (corrected
  2026-12-18, final adversarial M4; this record said six):
  shares go pairwise to every signer, so once the six shares
  exist any single signer can aggregate privately and broadcast
  before the board -- fixed outputs, the outcome the threshold
  signed, a timing/CPFP head start of seconds. Six colluding
  operators are the larger power, attesting an outcome no price
  named. The honest path is board-first and no private channel
  exists here, which bounds procedure, not either fact. The closed envelope
  kind set in `transport.py` is mapped by contract inside this
  session (documented in the module); a named kind there is the
  integrator's call.

Judgment for the integrator: the runbook's transport
requirements — separate processes, persisted burn, authenticated
share and board channels, atomic reveal publication, clock
discipline — are built and evidenced in local emulation, and the
keeper polls, watches and bumps. What remains inside "us and
code" is named above: DKG batches over these processes, a
fallback proposer, and the fund setup protocol at its stated
price. This document closes no gate by adjective.

> **Superseded in part, 2026-12-18:** the final adversarial found
> this transport's board squattable by one rogue operator, one
> malformed entry fatal to every read, no clock ceiling, poison
> proposals standing until restart and restart amnesia for
> evidence (H1/M4). The fixes -- pinned announcements verified at
> publish and at read, author/payload-bound slots, per-entry
> quarantine, event deadlines, persisted candidates/inbox/
> equivocation -- are in `docs/early-transport-h1-m4-fixes-2026-12-18.md`.
> Where this record and that one differ, that one governs.
