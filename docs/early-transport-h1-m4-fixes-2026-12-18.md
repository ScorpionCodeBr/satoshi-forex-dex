# H1 and M4 fixed: a board that verifies, a clock with a ceiling

Hard19 board/transport front (2026-12-18), answering
`docs/final-adversarial-2026-12-18.md` H1 and M4 in
`prototype/oracle/early_transport.py` and
`prototype/early_board_keeper.py`. Design, motor and simulations,
**not a product** — adoption zero, no live oracle or board, real
stability/peg unproven. Signet/test only; no mainnet, no real
funds, no hardware. No percentage moves on this record; C7/C8
stay the integrator's to judge, with H2–H5 and the rest of that
record untouched here.

## H1 — one rogue operator no longer kills an event, or the board

The reproduction was exact: `BoardFile.publish` verified nothing,
the write-once slot was the bare `event_id`, operator 7's fake
secret stood forever, `reveals()` returned it unverified (and one
non-JSON signed entry made `reveals()` raise for all events), and
`_maybe_publish` counted any standing slot as success.

The fix is three layers, because publish-side verification alone
is not a boundary when the board is a file a rogue can append
signed entries to directly:

1. **Pinned announcements, verified before any slot exists.** A
   `BoardFile` holds announcements pinned by whoever constructs
   it — an operator pins its own from its verified state, a keeper
   pins what it watches (`watch(announcements=...)` or at board
   construction). `publish` refuses an author outside the roster,
   an unpinned event, the wrong path, and a reveal that does not
   attest the pinned announcement's exact outcome, **without
   touching any slot**, so the honest reveal that follows still
   publishes. Pinning is named as the trust act: announcement
   crypto is self-asserted (the oracle key signs itself), so a
   board accepting caller-supplied announcements at publish time
   would verify a rogue's reveal against the rogue's own event
   under the same `event_id`. Re-pinning an event to a different
   announcement refuses.
2. **Slots bound to event, author and payload hash**
   (`reveal:<sha256(event)>:<author>:<sha256(payload)[:32]>`).
   Squatting the slot a valid reveal will occupy requires already
   holding that exact reveal — not through `publish`, and not by
   writing the file directly. Legacy bare slots quarantine as
   mis-slotted; there is no live board to migrate.
3. **Readers verify per entry.** `reveals()` returns only reveals
   verified against a pinned announcement; malformed, unpinned,
   mis-slotted or non-attesting signed entries are quarantined per
   entry (`quarantined()` names author, sequence and reason) and
   take no other event down. Two different *verified* reveals —
   a threshold that attested twice — keep the first in the chain
   standing and name the second as evidence. Only a broken signed
   chain refuses the board whole, as before.

`_maybe_publish` no longer counts a refusal as success: it
aggregates first, then `_publish_aggregated` returns
`already_on_board` only for the identical verified reveal, and
`board_refused` — recorded by name, and judged before
`reveal_on_board` in the process loop — for a different verified
reveal or a board refusal. The keeper still verifies the reveal
against its registered rows before broadcasting: two
verifications, neither trusting the other. One honest
consequence: an event watched without its announcement pinned
never reads as a reveal; the board quarantines it by name instead
of trusting its publisher.

## M4 — ceiling, poison, amnesia, and the one-signer reveal

- **Clock ceiling.** `event_deadline`: a threshold event accepts
  no observation dated after **maturity plus one TWAP hour** (the
  hour in which the last pre-maturity hourly close is honestly
  observed; after it the maturity event owns the vault and an
  early burn only races its CETs), a checkpoint none after the
  **next checkpoint**. The bound binds peers' `observed_at`, this
  operator's own observation, and **any new burn** — agreement
  completed too late does not burn. Publishing shares burned
  inside the window stays allowed: late delivery of a genuine
  passage is real, and the keeper verifies the reveal. Stated
  limit: `observed_at` is still the signer's own claim; this
  bounds honest and careless clocks and a rogue's useful window,
  it does not prove when a price was seen. The process tests,
  whose 2023 events used to run years past maturity on the real
  clock (how nobody noticed), now shift every operator into the
  window together through a labelled emulation
  `clock_offset_seconds`; absent is the real clock, and a
  deployment has no business setting it.
- **Poison proposals do not stand.** Proposals are persisted
  *candidates*; the standing one is selected deterministically
  among those this operator can itself verify (its own
  observation, itself named, every signer seen observing that
  outcome). A poison proposal — unobserved outcome, a set with an
  unseen signer, the proposer included or not — is never viable
  and blocks nothing; the correct proposal after it still burns.
  Only a burn fixes the binding, and a different proposal after a
  burn is still refused as the second-reveal attempt. Declared
  residue: two viable sets known to different operators at burn
  time can still waste a nonce (FROST non-robustness under an
  equivocating proposer, one rogue share in the named set
  included), with both signed proposals persisted as evidence; a
  fallback proposer schedule remains future work.
- **Restart keeps the evidence.** The inbox's seen/chain slots
  and chain equivocations, peer observations, every proposal
  candidate, peer shares and observation/share/proposal
  equivocation evidence persist in the same encrypted state, on
  the receive that learned them — accepted or refused. A restart
  forgets neither an equivocation nor a poison proposal, and a
  fresh chain from a peer equivocates against the persisted slot
  by name. Pre-M4 state loads with those fields empty, never
  invented.
- **Private reveal is one signer, not six.** Corrected in the
  module header, `docs/early-operator-transport-2026-12-17.md`
  and `docs/early-settlement-runbook.md`: shares go pairwise to
  every signer, so once the six shares exist any single signer
  can aggregate privately and broadcast before the board — fixed
  outputs, the outcome the threshold signed, a timing/CPFP head
  start of seconds. Six colluding operators are the larger power:
  attesting an outcome no price named. For the integrator: the
  same "six" wording still stands in DECISIONS.md section 46 and
  `docs/early-settlement-council.md`, left untouched here because
  parallel fronts own the surface.

Not fixed, named: M4's last bullet stands — `validate_outcome`
accepts any user/hp sats for a valid step, because the
announcement carries no P0, mint or total to judge them against.
A misconfigured cohort can burn the nonce on a reveal no CET
spends; binding the rows into the announcement is a shape change
for the council, not a transport patch. The keeper does refuse
such a reveal against its registered rows, after the nonce is
already spent.

## Evidence

- `prototype/tests/test_final_adversarial.py`, `BoardDefects` —
  the two `expectedFailure` reproductions retired and now
  asserting the fix with a real event and a reveal that really
  attests, plus the malformed-entry isolation and the poison
  proposal: rogue fake refused with zero entries on the board,
  rogue-minted event refused at re-pin, honest reveal publishes;
  non-JSON and squatted-bare-slot entries appended directly to
  the file quarantine alone while the reveal reads; observation
  30 days past maturity refused at the deadline. The five fund
  `expectedFailure` tests are untouched.
- `prototype/oracle/tests/test_early_transport.py`, **13 tests**
  (3 new): clock ceiling for observation and burn, poison
  proposal plus inbox/observation/proposal evidence across a
  restart ending in a correct burn, board refusal never counted
  as success; the board test now publishes a real reveal (the old
  one published `secret="11"*32` successfully, which was the
  defect), and the six-process checkpoint and SIGKILL scenarios
  run inside their event windows.
- `prototype/tests/test_early_board_keeper.py`, **6 tests**: the
  forged reveal is refused by the board without a slot and the
  honest reveal after it still settles.

All targeted tests above were run green on this branch; the full
suite and every count on the surface are the integrator's to
re-measure.
