# Open decisions — the short list

[Português](DECISIONS_PENDING.pt-BR.md) · Updated 2026-12-17

Only genuinely undecided questions live here, each with who decides
and what triggers it. Everything else has a home and is not repeated:

- **Decided:** `DECISIONS.md` sections 1-25. That includes the pool
  parameters, reserve split, breaker pause, claims, haircut
  allocation and draw rules (sections 5, 8-19), the audit economics
  (21-22), and **SOL-09 (section 23): Tier-1 bilateral,
  non-fungible for now; fungible Tier-2 SATX is a post-v1.0 limit
  with reopening gates. It is decided — it is not waiting on anyone
  and does not reappear below.**
- **Work to build** (not decisions): the named slices in
  `V1_RULER.md`. A slice being unbuilt is not an open decision.
- **History and evidence:** the former long version of this file,
  archived unchanged in
  `docs/decisions-pending-history-2026-12-16.md`.
- **Honest post-v1.0 limits** (mainnet, adoption, live liquidity,
  independent audit, fungible bridge): `V1_RULER.md`, with reopening
  triggers. Limits are never "waiting".

**Nothing in v1.0 waits on the owner today.** Every item below is an
internal council decision with numbers, recorded in `DECISIONS.md`
when made — never adopted or rejected in silence.

## Open now — internal council, with numbers

| # | Decision | Trigger / evidence required | Slice |
|---|---|---|---|
| 1 | SOL-03 corrected R factor: adopt, adapt or reject. The disabled candidate is built and its shortfall exposed; the economic decision is not made | Council on the candidate's numbers; if adopted, wiring plus anti-bank-run in the same slice | B12 |
| 2 | SOL-04 class-B pause + concentrated-liquidity widening (C4/G4/M3): design and parameters. Today only an opt-in weekend surcharge exists | Council with stress-simulation numbers (who pays, per line) before any wiring | B11 |
| 3 | Churn definition and time-to-target-fund, so the stress ABM's fund timeline means one stated thing | Council fixing the definitions inside the B8 ledger work | B8 |
| 4 | Quantified haircut beyond the fund: a 5% fund covers a 2x gap only to about -51.5% (`V1_RULER.md`); allocation and draw rules are already decided (sections 18-19), the quantified parameter/disclosure is not | Council with the B8 who-pays ledger; the number published must come from running code | B8 |
| 5 | Digit decomposition (vault-id leak, C6/M4): build it, or move it to the honest limits | Dated council decision either way — never silently dropped | A15 |
| 6 | Keeper/operator bond: no bond parameter exists (`spec/params.json` records it undecided, not invented) | Council before the bonded hedge-provider capacity registry design closes; no bond number may be invented in code first | B10 |
| 7 | Oracle transport choice for liveness under fault, recorded as a decision (safety/fail-closed is already proven) | Council on the partition/drop harness results: stated liveness bound met, or fail-closed | A14 |
| 8 | Fee-market survival: who pays for CPFP bumps and congestion, per line | Council with congestion-rehearsal numbers; a bump builder without a payer does not close the slice | A12 |

## Conditional reopenings — decided, with a stated trigger

These are not open today and block nothing. They reopen only when
their trigger fires, and then by council with measured numbers:

- **Fee split 80/20/0** reopens when the insurance fund reaches its
  5% target (DECISIONS.md section 8).
- **Pool parameters together** (A, range, reserve split, fee split)
  at the section 8 gate-2 review: measured centre lag / LVR /
  volume, mandatory at US$ 250k TVL or six months of real operation
  — neither exists, so this is post-v1.0 by construction.
- **Protocol payout mechanism** only if a nonzero protocol budget is
  ever decided; the slice is 0% today, so no claim mechanism exists.
- **Cap-ladder labelled choices** ("6 months" as half a 365-day
  year, clean clock restarting at the post-mortem, one tier per
  promotion, no demotion) are reopenable implementation choices
  recorded in `prototype/cap_ladder.py`, awaiting no one.
- **WP6 Signet roll, 2026-12-22:** a dated observation, not a
  decision. If it fails, slice A8 reopens (`V1_RULER.md`).

## Owner's express decision only — none pending in v1.0

Only these ever go to the owner, and none is needed for v1.0:
mainnet, real money, deployment or token creation (a new express
decision, never inferred); personal data in any public place; a
real-person act (for example commissioning an independent audit);
a genuine philosophical direction change. Technical and economic
decisions inside the decided design go to the council above.

Design, motor and simulations on the closed ruler in `V1_RULER.md`,
**NOT a product** — adoption zero, no live liquidity, real
stability/peg unproven, mainnet only on the owner's new express
decision.
