# Auto-roll keeper on chain (v1.0 slice A13)

[Português](KEEPER.pt-BR.md)

The emulated keeper (`prototype/autoroll.py`) decides when a
watched vault is due. `prototype/keeper_chain.py` carries that
decision to a chain through injected actions, and
`rehearse_keeper.py` binds them to a throwaway regtest node plus
the existing Rust transaction builders:

```
python3 prototype/regtest/rehearse_keeper.py
```

Synthetic prices on exact grid steps, the pinned SATUSD
prototype vault ($100 at $90,000, 111,111 sats per side). Four
legs, every amount read back from the confirmed transaction:

1. **Co-signed top-up roll at −30%.** A booked check round flags
   the vault due; the keeper plans the roll, starts the co-sign
   clock and broadcasts nothing. Signed in time: the CET confirms
   (user 158,730 / HP 63,292 sats, the 200-sat CET fee out of the
   HP share) and the roll spends both payouts plus the HP top-up
   UTXO into the reopened 317,460-sat vault. Top-up outlay
   exactly 95,638 = gross top-up 95,238 + 200 CET fee + 200 roll
   fee. The engine successor books at the same amounts.
2. **Co-signed withdrawal roll at +30%.** The two payouts alone
   fund the reopened 170,940-sat vault; 50,882 sats leave to the
   HP payout address.
3. **Co-sign silence.** Before the deadline the keeper waits and
   broadcasts nothing; past it the attested CET settles alone and
   supply burns. No refund is sent, and consensus then rejects
   the pre-signed refund, whose funding output the CET spent.
4. **Oracle silence.** No attestation ever arrives; the keeper
   waits for the refund locktime (maturity plus one day) and the
   pre-signed refund confirms returning 111,011 sats to each side.

## Why refusal is not a refund

A refund returns the original collateral to each side; an
attested CET pays the grid split. At −30% the CET pays the user
158,730 sats and the refund would pay 111,011, so a keeper that
answered a co-sign refusal or timeout with a refund would pay
the refusing party 47,719 sats for refusing and unwind the vault
at par. The table is therefore: attested and co-signed in time,
roll; attested and refused, silent past the deadline, or signed
too late, the CET settles alone (DECISIONS.md section 25); no
attestation at all, the timelocked refund, the only exit a 2-of-2
then has; attested outside the grid, blocked, nothing broadcast.

The co-sign deadline is the earliest of the 240-second timeout,
the signed round's 600-second booking freshness minus a margin,
and the refund locktime minus a one-hour safety margin, so a CET
is never left to race the refund. CET-first ordering makes
reneging safe: both payouts are already in their owners' hands
before the roll spends them.

An HP-refusal settlement is not fee-free in v1.0, the question
DECISIONS.md section 25 left to this slice: a timeout proves
nothing about who was silent, and an unsigned refusal and a
manufactured timeout are indistinguishable, so waiving the 0.10%
redeem fee on either would pay whoever learns to fake one. A
signed refusal over an authenticated co-sign transport is the
reopening trigger. Protocol fees remain ledger numbers; no CET
output collects one on chain.

## Honest limits

The co-sign response is a caller-supplied status, not an
interactive MuSig2 session over a transport, and both test keys
sign inside the Rust example, as in A3/A11. The CET attestation
is the rehearsal test oracle, not a threshold set, and the signed
engine round and the DLC attestation are two artefacts of the
same synthetic price, not one wired to the other. Exact grid
steps are rehearsed; off-grid the chain successor (step price)
and the engine successor (exact price) diverge, which the keeper
records by name with the chain authoritative, unit-tested, not
rehearsed. The emulated engine has no refund transition, so a
refund is terminal in the keeper journal while its engine record
stays open. One keeper process, caller-supplied clock, no mempool
watching or fee bumping, mocktime, regtest coins. Nothing about
Signet, live feeds, liquidity or a real peg follows. No mainnet,
no real funds, no token.
