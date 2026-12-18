# M5 council: the collectable cliff and the deductible-band re-lever (2026-12-18)

[Português](m5-cliff-and-relever-council-2026-12-18.pt-BR.md)

Short council on `docs/final-adversarial-2026-12-18.md` M5.
Emulation only: design, motor and simulations, NOT a product; no
real funds, no mainnet. Fixture: US$ 10,000 face, P0 9,000,000
cents, 2x total 22,222,222 sats, floor 4,500,000. Every number
below is locked in `prototype/tests/test_route301.py`
(`M5CliffPricedTest`). The integrator numbers any DECISIONS
section; no percentage moves here.

## What M5 proved, restated with where it lives

**The cliff is ledger-only, and that changes the fix.** On L1 no
CET output collects a protocol fee on any outcome (DECISIONS 35):
step 0 and tail 301 both pay the whole 22,222,222 sats gross on
the fixture, so the chain boundary is flat. The 28,614 sats exist
only where ledger fees are actually collected — a managed or
omnibus book — because redeem deducts the 10 bp fee (22,222) and
settles the stability payable, while gap settlement waives both.
It also grows: the payable at 300 bp/yr on the user side is 6,392
sats at 7 days (cliff 28,614, about 12.9 bp of the vault) and
333,333 at a year at the same collateral (cliff 355,555, about
160 bp), and rolls carry the payable, so lineage age is the
multiplier. Waiting below the floor has no satoshi downside in
the ledger model (the whole vault is constant in sats; its fiat
value still falls), so a holder who wants sats collects it by
delaying. That is real, priced, and bounded by the fee plus the
accrued payable — it is not new collateral and it steals from no
vault; the losers are the fund and the provider, who never collect
the payable.

**The band re-lever was the route's own contribution.** At
floor-1 cent the proceeds fund a fresh face of 999,000 of the old
1,000,000 cents (99.9%, collateral 22,200,004, fee 22,200); a
second -60% presents a 10,822,523-sat obligation. One cent lower
than 4,477,501 the shortfall is exactly 1 sat and minting pauses
until a post-mortem. A 1-satoshi trigger deciding between
frictionless fresh insurance and a currency pause is not a
defence, and the original council's sentence — attaching a fresh
insured position to the drawn side would pay people to collect
the cliff — is true of the undrawn side too.

## Shapes counted

- **(A) Charge fee and payable in the gap too.** Removes the
  ledger cliff, and rejected: unenforceable on L1 (the 301 CET
  already pays the holder the whole vault; the ledger would claim
  sats the chain gave away), it takes 22,222 sats plus the whole
  payable out of an already impaired holder (at -60% the fee
  alone is about US$ 8 of a US$ 8,000 recovery, the payable
  unbounded with age), the shortfall formula is derived gross so
  insurance covers none of it, and it rewrites sections 19/37
  journal shapes and replay. If a fee carrier is ever built, it
  must be uniform or tapered across the boundary by design —
  that is the moment this decision belongs to.
- **(B) Waive fee/payable at step 0.** Moves the cliff to the
  step-1/0 midpoint instead of removing it, breaks replay of old
  journals that recorded the step-0 fee, still ledger-only.
  Rejected.
- **(C) Pause the currency on any gap exit.** The fund is
  untouched in the deductible band, and a US$ 100 vault (222,222
  sats total) one cent below its own floor would halt a whole
  currency's minting until a manual post-mortem — a griefing
  lever priced at one small old vault. Rejected as
  disproportionate; a time-boxed version is a closing-council
  decision, not this slice.
- **(D) Cap the fresh face.** Any cap is arbitrary, and the manual
  mint path evades it unchanged. Rejected.
- **(E) Remove the routed mint leg; price the rest. Chosen.**

## What changed

`prototype/route301.py`: every mint leg now refuses by name (M5),
zero shortfall included; the exit on the same unburned round still
works, and replay still accepts historical version-1 entries that
carry a mint, so old journals load. The route is exit-only without
exception.

## Honest remainder

This removes the frictionless atomic re-lever, not re-levering: a
holder can still mint through the normal path in the deductible
band, with its own vault setup, provider match and rounds — real
friction in a crash, not a wall. Bonded provider capacity and
risk-priced premiums (M6) are the real defences and neither is
composed. The cliff stays, priced above and in test: ledger-only,
12.9 bp at a week growing with lineage age, flat on L1 gross, and
no document may call 301's ledger boundary flat. The first-come
ledger draw is unchanged and remains the largest unfairness
outside a cohort.
