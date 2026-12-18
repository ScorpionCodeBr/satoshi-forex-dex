# Open decisions — the short list

[Português](DECISIONS_PENDING.pt-BR.md) · Updated 2026-12-18

Only genuinely undecided questions live here, each with who decides
and what triggers it. Everything else has a home and is not repeated:

- **Decided:** `DECISIONS.md` sections 1-53. That includes the pool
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
| 1 | Keeper/operator bond: no bond parameter exists (`spec/params.json` records it undecided, not invented) | The bonded capacity registry was built without a keeper bond (section 32); council before any keeper/operator bond is claimed, and no bond number may be invented in code first | B10 |

Churn, time-to-target-fund and the quantified haircut (section 30)
and fee-market survival (section 29) left this list on 2026-12-17,
decided with numbers; so did the oracle transport choice
(section 31), small-vault mining fees (section 32) and the
vault-id leak (cohort buckets, sections 33 and 36 — digit
decomposition rejected with numbers, A15 closed in emulation).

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
- **Global R factor** (rejected for Tier 1, DECISIONS.md section 28)
  reopens only at its four-part gate: the section 23 Tier-2 gates,
  a single ledger where the update is atomic with settlement, a
  recipient for the cut inside the settlement transaction, and a
  par-mint rule after R < 1 — all four, with numbers.
- **Class-B pool shape** (pause + wide hybrid, section 27): the
  stableswap-only alternative reopens on measured class-B volume
  versus gap frequency; neither exists today.
- **Hosted CI condition (section 53):** C7 closed conditional on the
  first hosted push run of `ci.yml`/`regtest.yml` being green; red
  reopens it at 36/37. Whoever publishes checks and records that run.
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
