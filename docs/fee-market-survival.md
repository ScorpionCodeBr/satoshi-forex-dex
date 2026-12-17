# Fee-market survival (V1_RULER A12)

Every vault transaction carries its miner fee fixed inside pre-signed
or co-signed signatures, so RBF is not a unilateral escape: a CET or
refund replacement needs new signatures the losing party has no reason
to give. The escape production Bitcoin actually offers is plain CPFP
(child pays for parent), built and priced in `prototype/fee_market.py`
and rehearsed on regtest in `prototype/regtest/rehearse_fee_market.py`.

## What can be bumped, by whom

| Transaction | Unilateral bump | Who pays the child |
|---|---|---|
| CET, settling | Either party spends its own payout | The bumper, out of that payout |
| CET, rolling | No standalone child: the roll spends both payouts, so the roll itself is the CPFP child (`roll_cpfp_fee_sats`) | HP, in both roll shapes (larger top-up, or smaller withdrawal); the user pays 0 |
| Refund | Either party, own output | The bumper |
| Funding | Only a party's own change output; the 2-of-2 vault output cannot be bumped alone | The bumper |
| Roll | Only the HP withdrawal output, when one exists | HP |

Limits, stated plainly: a funding transaction with exact inputs and
no change, and a top-up roll, have **no unilateral bump path**. Keep a
change output, or co-sign a replacement while both parties still
cooperate. In a fee spike the HP may rationally refuse to roll at
market, since the roll fee is HP's; the fallback is settle plus the
user's own CPFP bump, not a forced roll.

## Numbers

A two-output CET is 154 vB; with the 200-sat agreed fee that is
1.30 sat/vB. A one-input, one-output P2TR child is 111 vB, so lifting
the package to 50 sat/vB costs the bumper 13,050 sats, and to
100 sat/vB on the single-output floor CET, 22,000 sats — 9.9% of a
222,222-sat vault. A CPFP bump is a peg leak for the bumper alone; the
counterparty's output never moves. That is why the fee cap is a
mandatory caller argument with no default, and a bump past the cap is
refused with the reachable feerate named, never silently shrunk.

The deadline that makes this survival: the refund becomes
broadcastable at its locktime (maturity plus a grace day in the natural
terms). A CET still unconfirmed then races a refund the party who
profits from unwinding at par can bump at will. `assess_deadline`
answers, on caller-observed market and clock, whether the cap reaches
the market in time — and says `cap_insufficient`, with the shortfall,
when it does not. This module fetches no feerate and invents none.

Refusals, all with numbers: confirmed or unseen parent, standalone CET
bump while a roll is planned, cap exceeded, dust or insufficient
inputs, package already at target, counterparty coins, duplicate
inputs, non-P2TR/P2WPKH scripts, non-integer amounts. The child is v2
and signals RBF, so the bumper can replace its own child if the market
moves again — unlike the pre-signed parent.

## Mechanism honesty

Plain CPFP, relayable on production Bitcoin today. TRUC v3 and
Pay-to-Anchor also exist in production and were measured on this
machine's Core 32.1.0 regtest (`prototype/regtest/probe_truc_p2a.py`),
then rejected as the CET default: an unspent ephemeral anchor is dust,
so a CET is either package-only or self-relaying, never both. Nothing
here depends on v3, package relay, or any unactivated proposal.

The regtest rehearsal uses real mempool acceptance, RBF replacement,
and miner block assembly, with the block shrunk
(`-blockmaxweight=7000`) so twenty competitors are a spike instead of
twenty thousand: **real selection, emulated scale**. The snapshot
emulation in the tests (`rehearse_congestion`) is greedy by package
feerate with no arrivals, and is labelled as such. Neither claims
anything about mainnet mempool depths, arrival rates, or the feerate a
future spike will reach. No driver yet watches a live mempool and fires
a bump automatically; the builder returns an unsigned transaction for
the bumper's own wallet. Offline/regtest only: no real money, no
mainnet, no token.
