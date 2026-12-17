# B10 wiring: journaled funding, capped pass-through, signed spot and M8

2026-12-17, hard mode. Emulation in one process, offline: no real
funds, no mainnet, no token, no transaction built or broadcast.
Code: `prototype/economics_wiring.py`, new insurance-journal shapes
in `prototype/insurance.py`, signed spot in
`prototype/oracle/attestation_v2.py`; 15 tests in
`prototype/tests/test_economics_wiring.py`.

## What is wired

1. **Journaled funding accrual.** Mint reserves bonded HP capacity
   first, priced off the round being booked and filtered to the
   vault's own HP key; no capacity is a paused mint. Funding
   accrues in the insurance journal's own `funding_accrual` shape
   at the decided capped kink on registry utilisation, so the
   governance 800 bp forgery bound is never widened (a test proves
   985 bp still refuses on the governance path). Replay rebuilds
   the registry from signed commitments and requires every
   journaled reserved/capacity pair to equal registry state at
   that point; forged capacity that insurance arithmetic alone
   would accept fails the load. If every offer expired or was
   revoked under a grandfathered vault, effective capacity is the
   reserved cents: 100% utilisation, the 12% cap, never a free
   vault and never a blocked exit. At a roll the holder settles
   the payable in full (floor-20% fund, remainder HP claimable);
   at redeem the keeper settles it from proceeds; in a gap it
   stays unpaid per section 19.
2. **Capped mining pass-through.** CET and roll surcharges are
   insurance-journal entries crediting the HP bucket, cap read
   from the signed commitment behind the reservation and
   re-checked on replay, conservation asserted per transaction.
   Shapes follow the engine entry (any top-up, withdrawal, floor
   CET). No surcharge in a gap settlement.
3. **Signed spot + M8.** The v2 builder can sign the median spot
   pair it already computed (`btc_usd_spot_cents`,
   `btc_eur_spot_cents`, both or neither, same tier signature;
   spotless legacy rounds still validate, the wired motor refuses
   them). Mint pauses beyond 10% signed divergence before booking;
   M8 reads spot from the booked round inside the keeper, 100 bp
   free band, 100% slope, 2,000 bp cap, proceeds to the fund.

Numbers, run not asserted (10,000 notional, 10,500 capacity,
90,000 price): utilisation 9,523 bp, funding 985 bp, one week
20,989 sats on 11,111,111 sats collateral; spot 85,500 gives
500 bp divergence, 400 bp M8, 444,444 sats to the fund; a roll at
100 sat/vB against a 20 cap bills the holder 7,320 sats, the HP
bears 29,280 above the cap, miners receive 36,600.

## Limits, stated

The actual mining fee rate is a keeper chain observation: the cap
bounds what a lying rate can bill the holder, it does not
authenticate the rate. Holder payments are ledger lines; nobody
is proven to have paid, and refusal is the section 25 shrink
case, not enforced here. Load-time bond re-checks need a chain
view that still shows the bonds. Spot signing authenticates what
the oracle set attested, not venue truth. USD/EUR 2x only.

## Exact remaining in B10

The 1.5x class across L1 terms/CET grid (HP lock 200%, floor
-66.7%, grid shape to decide) and the engine journal, plus its
wiring regressions; BRL divergence pricing if a council wants one
(mint/redeem already execute at the live leg). B10 stays partial
on that bit alone.
