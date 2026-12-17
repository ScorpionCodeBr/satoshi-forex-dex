# SOL-11 — Trusted computing base and ABI boundary (rollup contracts)

Status: specification. The Phase 2 emulation takes caller assertions
(`now`, `breaker_active`, `keeper_id`, `hp_id`, USD equivalents) and
says so; this document is the contract a real deployment must meet
so those assertions cannot exist. No contract is deployed; no
mainnet. Emulation-side hardening is a separate workstream.

## Rule

The public ABI accepts only (i) value/amounts the caller is entitled
to choose, (ii) identifiers of stored objects, and (iii) proofs.
Every security-relevant fact is derived from storage, the chain, or
a verified signature. If a parameter can change who gets paid, how
much, or whether a guard is active, it is not a parameter.

| Fact | Forbidden | Required source |
|---|---|---|
| current time | `now` argument | `block.timestamp`, with the caveat below |
| price window | caller window/price | signed oracle round: feed, sequence, window, `signed_at`, tier key |
| breaker state | `breaker_active` bool | derived in-contract from the last two *stored, verified* TWAPs; strict `>` on the 20% rule, integer cross-multiplication, no division |
| keeper / HP identity | string ids | `msg.sender`, or the immutable vault terms recorded at funding |
| USD supply / caps | `usd_equivalent` | `totalSupply` × stored verified oracle price, fixed decimals, overflow-checked |
| first unclaimed time | caller timestamp | storage, written once when the bucket first becomes non-zero |
| due reason / bounty | caller enum | recomputed from stored centre, age and verified round |
| journal history | caller-supplied journal | storage + events; replay is an audit tool, never an input |

## Caveats the audit text omits

1. **`block.timestamp` on a sequencer-run rollup is not Bitcoin
   time.** The sequencer can skew or delay it within protocol bounds,
   and L1 anchoring lags. Deadlines with money attached (exit
   windows, bounty ages) must state their tolerance and, where the
   tolerance matters, anchor to L1 height via the rollup's light
   client rather than trusting the sequencer clock. "now :=
   block.timestamp" closes the caller hole; it does not make time
   trustless.
2. **BIP-340 verification in an EVM is not free and may not exist.**
   Standard EVM has `ecrecover` (ECDSA), not Schnorr. Whether the
   target rollup exposes a secp256k1/Schnorr precompile, and at what
   gas cost, must be verified on its testnet before the ABI is
   frozen. Fallbacks (oracle ECDSA co-signatures for the rollup leg,
   or ZK-verified batches) change the key ceremony — decide with
   measurements, not by assumption. This is an open gate.
3. **`oracle.latestPrice` must never be a bare number.** Stored rounds
   carry sequence, `signed_at`, window and tier; consumers check
   staleness, monotonic sequence and tier for their purpose, and
   refuse — never fall back to an older or weaker round silently.
4. **Derived breaker needs stored history, and its first round is a
   special case.** With no previous TWAP there is no derivation;
   genesis behaviour (breaker on until two verified rounds exist) is
   the fail-closed choice and must be in the contract, not in a
   runbook.
5. **Decimals are part of the TCB.** SATX cents, sats, bridged-BTC
   18-decimal units and price cents must each have one named scale,
   conversions in one library, rounding direction stated per call
   (never in the caller's favour), and property tests against the
   Python emulation.
6. **Immutability vs. bugs.** No admin keys/proxies for the core
   (SOL-13) means a TCB bug is permanent for that instance; the
   mitigation is caps, pause-free exit paths that do not depend on
   the buggy path, and new instances — stated before deployment, not
   discovered after.

## Acceptance test for any future contract

For each external function, enumerate arguments and prove each is
category (i)/(ii)/(iii) above; a fuzz run in which a hostile caller
supplies every argument must be unable to move value except as the
stored rules allow. The self-consistent-lie classes in DECISIONS.md
§§10, 14, 15, 17 become regression tests at the ABI, not memories.
