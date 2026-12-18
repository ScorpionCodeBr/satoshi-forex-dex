# Routed tail 301: the mint leg is a trap, the exit is built (2026-12-17)

[Português](route301-exit-only-council-2026-12-17.pt-BR.md)

Council, criteria fixed before counting. Emulation only: design,
motor and simulations, NOT a product; no real funds, no mainnet.
Section 42 refused 301 in the swap router by name and left
"routing a gap settlement plus its draw into a fresh mint" as a
new mechanism, not built. This record examines that mechanism,
proves the advertised shape must not exist, and builds the safe
shape in `prototype/route301.py` (11 tests,
`prototype/tests/test_route301.py`). The integrator numbers the
DECISIONS.md section; GATES, RULER and DECISIONS are untouched
here, and no percentage moves on this record alone.

Criteria: (1) the insurance obligation, deductible and haircut
are never routed around or re-derived differently; (2) no decided
pause is weakened, raced or evaded; (3) no money is invented —
escrow is not proceeds, no external top-up is implied; (4) the
route adds exactly 0 sats to the manual sequence, boundary
measured; (5) atomic, versioned, replay fails closed; (6) a
holder's exit is never blocked by the route's own bookkeeping.

## Why gap+draw+fresh mint must not exist

Fixture throughout: 2x, US$ 10,000 at BTC 90,000 (P0 9,000,000
cents), whole vault 22,222,222 sats, floor 4,500,000.

**It cannot fund itself.** Below the floor the vault is worth
less than face, so a same-face fresh mint's user collateral plus
mint fee strictly exceeds the proceeds — both classes, from one
cent below the floor to -80%, locked by test. At -60%
(3,600,000): collateral 27,777,777 + fee 27,777 against proceeds
22,222,222, deficit 5,583,332 sats. The only top-up in sight is
the draw, and the draw is not the holder's spendable money:
section 19 pays the holder-settlement escrow ledger, never the
caller, and no per-holder escrow payment exists. So the
advertised route either invents escrow spendability, silently
shrinks face (at -60% the proceeds fund under US$ 8,000), or
demands an external top-up — none of which is the route promised.

**The decided pauses forbid exactly its mint leg.** Any draw
pauses minting for the currency until a post-mortem
(`cap_ladder.check_mint`, SOL-12.3); a breaker pauses minting at
any tier. An atomic route therefore refuses whenever it matters
or routes around the pause. The council also found the seam a
naive route would exploit: the composed keeper's `draw()` does
not record the ladder pause — evidence is a separate manual call
— so gap+draw+mint in one breath would mint inside the gap
between the draw and its evidence, lawfully by code and against
the decision. That seam is now closed for every routed exit, and
named for the manual path below.

**Serial re-levering of a thin, first-come fund.** At the 5%
target the fund holds 555,555 sats per fixture vault; the -60%
shortfall is 5,416,668 sats (owed 27,777,778, deductible
138,888), 9.75x that share. The ledger draw is first-come
min(fund, shortfall), single-use and final — not the pro-rata
haircut of the pre-signed cohort fund (section 43): ten identical
obligations against a target fund pay 5,416,668, then 138,882,
then 0, where pro-rata would pay 555,555 each. Frictionless
re-minting at crashed prices compounds it: a US$ 7,900 re-mint at
-60% pays 10,972 sats of new fund premium and, on a second -60%,
presents a 10,697,919-sat obligation to the same fund. The pause
is the decided defence; a route must enforce it, not erode it.

**The boundary already pays a cliff.** Seven days in, redeeming
at the floor nets 22,193,608 sats (10 bp fee 22,222, stability
payable 6,392 settled from proceeds); one cent below, the gap
exit pays the whole 22,222,222, fee waived, payable recorded
unpaid — a measured cliff of 28,614 sats for pushing a print one
cent across the floor, growing with the payable. That is
pre-existing engine policy (sections 19/37), declared here, not
fixed here; attaching a fresh insured position to the drawn side
of it would pay people to collect it. Unlike tail 302, whose
boundary is flat to 0 sats (section 42), 301's is not, and no
document may claim otherwise.

Shapes counted. **(A) Atomic gap+draw+mint.** Rejected above,
four times. **(B) No route at all.** Rejected: it keeps the
draw/pause seam open, leaves the holder to assemble three calls
in a crash, and the first-come draw then rewards whoever
automates privately. **(C) Exit-only route, mint admitted only
where no obligation and no pause exist, chosen.**

## What is built

`Route301` over a composed keeper that must carry a cap ladder
(without one the pause is unenforceable and the route refuses to
exist). Quote first, from the presented signed rounds only: whole
vault proceeds, owed, deductible, shortfall, the fund now,
covered-to-escrow and uncovered haircut named separately — escrow
never inside proceeds. Execution is atomic by trial on a clone
(the router discipline): `gap_settle` through the composed keeper
(the obligation derived there, never asserted here), then iff the
shortfall is positive the single-use draw by reference and the
ladder pause in the same journaled sequence. The pause is recorded
at max(now, the ladder's last event for the currency), so a
future-dated manual ladder event can never block an exit.

A fresh mint is admitted in exactly one case: zero shortfall (the
deductible band — on the fixture prices 4,477,501 to 4,499,999,
about 50 bp below the floor), no breaker, ladder not already
paused, same currency (a cross-currency leg would evade a
per-currency pause and is the swap router's job), pre-opened
unminted vault, distinct rounds, fundable from proceeds alone,
supply cap still judged by the composed mint on the post-burn
supply. Proven: US$ 9,000 at floor-1, collateral 20,000,004, fee
20,000, leftover 2,202,218. Every other mint — after any positive
shortfall however small or fundable, under a breaker, already
paused, cross-currency, same-face, escrow-funded — refuses the
whole route before booking, by name, round unburned; the caller
re-presents exit-only, and the same round then exits. A breaker
exit itself works on a stress-tier round and still records its
pause. The route adds exactly 0 sats to the manual sequence,
locked by test.

Replay is versioned (`route_version` 1, the code's, never a
caller input) and fail-closed: the composed keeper loads through
its own strict loader, and each route entry must bind to one
unclaimed contiguous run of composed legs in the one legal
pattern — gap, plus draw and pause iff drawn, plus mint only if
undrawn — with the obligation recomputed from the insurance
entry, escrow and haircut summing to the shortfall, mint
arithmetic closing on proceeds alone. Hostile tests: covered
inflated by one sat, escrow smuggled into proceeds, pause dropped
from the claim, mint claimed on a drawn exit, version 2, shortfall
zeroed, the same legs claimed twice — all refused even rechained.

## Honest remainder

The ledger draw stays first-come and final; routing equalises the
trigger but creates no pro-rata entitlement outside a cohort, and
the race above is a real remainder, not solved here. The manual
composed `draw()` still does not record its own ladder pause —
only the routed exit closes that seam; wiring it into `draw()`
itself changes composed journal shapes and belongs to an
integration decision. Escrow is still not payable per holder. The
28,614-sat boundary cliff is measured, not removed; removing it
means revisiting the fee waiver or the unpaid payable, a decision
for the author and council, not this slice. Bonded HP capacity is
not composed here, so the zero-shortfall mint proves cap, pause
and fundability, not that a real HP matches a crash mint. Booking
rejections on the trial clone journal no rejection evidence, a
declared difference from the swap router. No L1 transaction, no
transport, one keeper, one process.
