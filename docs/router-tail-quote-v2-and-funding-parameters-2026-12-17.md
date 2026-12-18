# Router tail quote v2 and the funding parameters (2026-12-17)

[Português](router-tail-quote-v2-and-funding-parameters-2026-12-17.pt-BR.md)

Two short councils, criteria fixed before counting, both built
the same day. Emulation only: design, motor and simulations,
not a product; no real funds, no mainnet. The integrator
numbers the DECISIONS.md section; this record is the decision
text.

## 1. The router backstop and the tails (C8 remainder 5)

The defect: quote version 1 priced the grid only and refused
every out-of-band redeem price as "no CET exists" — false
since DECISIONS.md section 37 announced tails 301/302, and
journal-pinned, because an AMM entry records the backstop
refusal it beat and replay re-quotes it. Above the cap the
engine already redeemed tail 302; the router alone pretended
the exit did not exist, so a holder in a rally had the pool
or nothing routed.

Criteria: (1) a quote must be exactly what execution applies;
(2) no caller-supplied price, step or version; (3) old journals
replay byte for byte, unknown or tampered versions fail
closed; (4) nothing to gain by grinding or bribing the
boundary; (5) the insurance obligation is never routed around;
(6) price and risk named, never implied.

Shapes counted. **(A) Silently switch to `outcome_for_price`,
both tails.** Rejected: it lies twice. Tail 301 is not an
engine redeem — `gap_settle` is that exit (whole vault, no
redeem fee, the insurance obligation derived there) — so the
quote would price a redeem execution refuses, or, if forced
through, charge the waived fee and skip the obligation; and
every pre-tail AMM entry whose backstop refused out of band
would re-quote differently and stop loading. **(B) A new
state version, old journals refused.** Rejected: the state
shape did not change, and refusing honest history to add a
route is destruction without a threat. **(C) Versioned quote
v2, chosen.** New entries carry `quote_version: 2` plus the
explicit backstop outcome (CET step, `grid` or
`tail_above_cap_302`, boundary price) beside the recorded
rounds; absence is version 1, replayed under the old rules
with its refusal byte for byte; a stored version that is not
2 — including a claimed 1, which no live router wrote — or v2
fields that do not recompute fail closed. The version is the
code's, never a caller input: `quote()`/`swap()` expose no
version, step or price, so there is no downgrade to shop for.

What v2 prices. Strictly above the step-300 price, tail 302 at
exactly the cap split the engine redeems, the single fee rule
(10 bp, `redeem_fee_for_outcome`), stability and fundability
unchanged. `cet_price_cents` on a tail is the **boundary**,
named in its own field, never a price the oracle attested; the
attested price stays in the quote and the round. The risk,
stated: proceeds stop moving at the cap, so above it the user
gains past face in input-currency value (section 37: 125% of
face at +150%) and the HP's gain is capped. The router prices
no compensation for that — an HP prices it in funding — and
the leftover is still valued at the mint round, not the redeem
round. A tail route still has to be fundable and meet the
caller's minimum; both rounds still preview booking
(signature, tier, freshness), book once, and must be distinct.

Nothing to grind or bribe, measured: on the USD fixture
(P0 9,100,000 cents) the cap cent, cap+1, 1.5x the cap and 5x
the cap pay the identical 5,494,505 / 16,483,515 sats, fee
5,494, net 5,489,011 — pushing a print across the cap, or
shopping signed rounds for a higher above-cap price, changes
proceeds by exactly 0 sats. The bribe the refund cliff paid
(section 37) is not reintroduced at the routing layer. What
remains, declared: mint-leg round shopping inside the booking
freshness window is the pre-existing router limit, unchanged;
the AMM centre can still be stale against a rally, which is
what the caller's minimum is for.

Tail 301, coherently: refused by name before booking —
"tail outcome 301; the router does not redeem 301 —
gap_settle is that exit (whole vault, no redeem fee, the
insurance obligation derived there), then reopen on fresh
terms" — and the test proves the same unburned round then
gap-settles in the engine. Routing a gap settlement plus its
draw into a fresh mint would be a new mechanism with its own
obligation accounting, not a quote change; it is not smuggled
in here, and 301 is not a remainder this slice claims to have
routed.

Wiring: the composed keeper re-quotes a stored swap under the
linked router entry's version (a refused backstop has no
router entry and its backstop quoted, which version 1 only did
in band — identical under v2); the fractional router inherits
v2 through the public quote/swap; execution and replay now
bind the engine redeem's `cet_step`, boundary and attested
price to the quote, so a leg that settles another outcome
than quoted refuses. `scripts/verify_router_properties.py`
was moved with the spec: the only CET refusal left is 301, and
the boundary check asserts the flat split.

## 2. Funding: two quantities, one source of truth

The disagreement (sweeps record, section 7): `spec/params.json`
and RISKS.md R4 carried 1–8% APY, default 3%; DECISIONS.md
21–22 replaced it with a kinked curve to a 12% hard cap and
section 34 wired it; insurance.py caps a governance rate at
800 bp; and docs-sync *required* the old needle, holding the
stale parameter in place.

Criteria: (1) no new economics and no new numbers; (2) every
named parameter maps to a code constant and a path; (3) replay
and forgery safety unchanged; (4) one indexed entry per
quantity, superseded labelled; (5) the checker pins the
current parameter; (6) the holder's worst case is the printed
one.

Shapes. **(A) 12% only, delete 100/800.** Rejected as false:
the composed keeper has no bonded registry and still charges
an explicit governance rate, and 800 bp is a live replay
forgery bound. **(B) Keep 1–8% as current, curve as Phase 2
direction.** Rejected as false the other way: section 34
wired the curve, and R4 understated the holder's worst case
by half again (8% printed, 12% charged). **(C) Name two
quantities, chosen:**

- **The funding curve is the fee** in the wired motor: 300 bp
  a year on notional to 80% bonded-HP utilisation per currency
  and class, linear to a **1,200 bp hard cap** at 100%, mint
  pausing past it, floor-20% fund / remainder HP. There is
  **no 1% floor**: the curve's minimum is 300 bp, higher than
  the old band's floor — a declared cost of sections 21–22,
  not softened here — and 3% is the base knot, not a choosable
  default.
- **The [100, 800] bp governance accrual bound** is the legacy
  path: the explicit caller/governance rate of the insurance
  and composed keepers, default 300, and its replay forgery
  bound, deliberately never widened to 1,200 (985 bp, which
  the curve legitimately charges at 9,523 bp utilisation,
  still refuses there). In the wired motor the legacy accrual
  after a funding accrual is zero-elapsed and charges nothing,
  so the two never double-charge; standalone composed
  emulation still charges the explicit rate and must not be
  quoted as utilisation funding. That is a named wiring limit
  of the composed keeper, not a parameter disagreement.

Moved together, one commit: `spec/params.json` (curve and
governance entries, old band under `superseded`), both
whitepapers, RISKS.md R4 in both languages (12% is the worst
case), the docs-sync needle (now built from params, the old
band listed only as a stale phrase to keep gone), and the
stale code headers — including a vestigial
`ENABLED_BY_DEFAULT = False` nothing read while the curve was
wired, and duplicated band constants in `funding_curve.py`,
both removed. Dated records (councils, audits, PHASE1 slice
history, the ABM scenario header) keep their dated numbers;
history is not edited in place. `test_funding_parameters_ssot.py`
pins params, curve, bound and normative documents to each
other.

Honest limits: no parameter here has met a real HP; utilisation
is registry state in one process; the composed keeper's
governance rate remains a caller input inside its bound; and
whether 3% base / 12% cap clears a real market is exactly the
reopening gate sections 21–22 already named.
