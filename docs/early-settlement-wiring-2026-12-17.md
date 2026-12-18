# Early settlement wired: cohort regtest, sessions, keeper, padding

C8 remainder 2, wiring round (2026-12-17), on the design of
`docs/early-settlement-council.md`. Design, motor and
simulations, **not a product** — adoption zero, no live
liquidity, real stability/peg unproven. Signet/test only; no
mainnet, no real funds, no token, no hardware.

## 1. Cohort checkpoint spent under consensus — 15/15

`prototype/regtest/rehearse_cohort_early.py`: one stress key,
three standing six-hourly checkpoints, 171 rows each at 2x, two
funding outputs each signing the whole 513-row plan (gated in
Rust, adaptor points equal to Python's digit sums).

- In-band checkpoint (bucket 3210): reveal verifies digit by
  digit and completes **no row**, checked row by row.
- About −40% (bucket 3108, representative 5,410,088 cents):
  non-final before its checkpoint; the same digit secret
  raw-adapted onto the neighbouring bucket refused by consensus
  (`Invalid Schnorr signature`); confirmed at 184,840 / 37,182
  (fee 200 from the HP share), days before maturity.
- Below the floor (bucket 2969): spent as a **2-digit tail
  prefix**, single output 222,022 — the prefix shape is
  consensus-proved, not only the fine one.
- Past the refund locktime the refund is `missing-inputs`: one
  UTXO, one spend.

## 2. Two-party sessions and encoding (`early_wire.rs`)

The cohort exchange shape, for the generic early plan both paths
share: session bound at creation to terms, plan and parameters;
`sign` consumes; nonce seeds bound to vault, plan id, outcome,
point and sighash under a session-only domain; received nonces
complete, valid, unrepeated, not copied; aggregation secret-free,
every partial verified, result returned only through the
receiving gate. `SFDE` magic (neither `SFD1` nor `SFDC`), exact
lengths, `early_plan_id` binding vault/outpoint/fee/every outcome
field, role tags, stored records refused by id on reorder.
Tests: full 184-row exchange over encoded bytes → storage round
trip → unilateral completion from the reveal alone; hostile
bytes by name (truncated, foreign magic, lying count, reordered,
another fee, wrong role, copied/repeated nonce); tampered partial
never aggregates.

## 3. Keeper/driver wiring (`prototype/early_keeper.py`)

Chain-agnostic as `keeper_chain.py`: injected
`broadcast_early_cet`, every reported amount checked against the
row and fee rule before journaling. Both paths watched; forged,
foreign or in-band threshold reveals refuse; in-band checkpoint
is a journaled no-op; a reveal before its locktime waits; a
settled vault refuses a second spend; two completions refuse the
plan. Settlement pays out and names the cooperative successor in
the same entry (`root#r<generation+1>`, attested price on a real
row, **priceless fresh vault on a tail** — no sentinel ever
becomes a reopening price). No counterparty input exists in any
signature. 5 tests over real DKGs.

## 4. Padding and runbook

Row counts swept over 2,592 entries
(`scripts/early_padding_sweep.py`): **170–189** a checkpoint at
2x, **248–267** at 1.5x. `pad_early_message` pads any SFDE
message to the exact length of a 200/288-row cap and refuses a
plan past its cap rather than leaking by overflow; unpad judges
the shell and the inner exact encoding. Precisely: size metadata
only, over a transport that encrypts content — timing, checkpoint
count and chain data still show. `docs/early-settlement-runbook.md`:
rolling ten-day announcement window, 84 digit DKGs a day in one
batch, fund-only-when-pinned, board before any party, failure table.

## Exact remainder, not dressed up

- **Per-operator transport is specified, not built** (runbook):
  separate processes, persisted burn state, authenticated DKG /
  share / board channels, atomic reveal publication. Every
  rehearsal still holds shares in one process, and the regtest
  helper pre-signs with both test secrets at setup — the sessions
  are library-proved, not driven over a wire in regtest.
- Board polling loop, mempool watching, CPFP firing: keeper takes
  caller-supplied reveals and clock.
- Autoroll successor is named, not executed: reopening needs both
  parties co-signing a successor or a fresh vault — Bitcoin today
  cannot force CET outputs into one.
- Padding covers message size, not timing or checkpoint count.
- The cohort six-hour delay asymmetry and the private-reveal free
  option remain limits of Bitcoin today plus this trust model.
- Operator independence, live price, liquidity, peg: unproven.

Judgment for the integrator: the council's named code remainders
— cohort regtest spend, sessions/encoding, driver/keeper wiring,
padding, runbook — are built and evidenced above; per-operator
transport is the one named item still unbuilt, and whether C8
closes on the v1.0 ruler depends on whether the ruler demands it
inside "us and code" or records it as the operator limit it also
is. This document does not close it by adjective.
