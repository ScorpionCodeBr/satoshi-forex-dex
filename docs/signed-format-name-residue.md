# Signed-format name residue — the decision, with its real price

2026-12-17 · Gate C7 residue (`docs/c7-sweeps-and-closings-2026-12-17.md`
section 1) · Design and a council-ready decision; **no code changed
here, deliberately** (section 4). Design, motor and simulations, NOT a
product — adoption zero, no live liquidity, real stability/peg
unproven, mainnet only on the owner's new express decision.

## 1. A correction first: the rename would be v3, not v2

The sweeps record calls the rename "a signed-format v2". That number is
taken. `prototype/oracle/attestation_v2.py` already is version 2 — the
threshold round (tier keys, stress window, purpose, optional BRL leg),
consumed by threshold rounds, tier operators, booking, the engine and
the AMM. Version 1 (`oracle.py`) is the Phase 1 round, and five recorded
signed rounds live in `prototype/oracle/runs/`. Both formats carry the
same lowercase venue labels, from the same known-label sets
(`BTC_SOURCES`, `BTC_EUR_SOURCES`, `EUR_SOURCES`, `LEG_SOURCES`), and the
BRL leg carries its own. Any generic-label format is therefore **v3, with
two legacy formats to keep verifying forever**, not one. Whoever prices
this work from the sweeps record alone will underprice it.

## 2. What the labels actually do (and what they do not)

A label inside a signed round is a claim by the signer, not a proof of
fetching. A dishonest signer can write any known label over any number,
today, and generic slots change nothing there. What the real names buy is
**public auditability after the fact**: anyone can take a recorded round,
ask the named venues' own history what they printed in that window, and
catch a signer whose "sources" never said that. The diversity rules
(at least 3 distinct BTC venues, the reference leg present, no venue both
kept and discarded) are syntactic in both worlds; only the named world
lets a third party check that the distinct labels were distinct markets.

Generic slots (`venue_a` … `venue_d`) therefore have exactly two forms:

- **Slots with a public registry** mapping slot to venue. Auditability
  survives, and the names are back in the repository — in the registry,
  in the default endpoint URLs, and in the comments that explain the
  parsers. The convention is satisfied in the wire bytes and nowhere
  else. This is cosmetics with a format migration attached.
- **Slots with no public mapping.** The names leave the wire, and so does
  the public's ability to audit a round. Four slots could be one venue
  read four times and no outsider could ever show it. For a design whose
  whole oracle story is "price is external data, so trust is minimised
  and declared, never hidden", that trades a real check for a naming
  preference.

Neither form removes the other declared residue: working endpoint
defaults, explorer domains, and dated fee-schedule citations stay for the
reasons the sweeps record gives, so the repository would still name
companies in operational defaults after paying for v3.

## 3. Recommendation

**Do not cut v3 for the names.** Keep v1/v2 labels as signed evidence and
public audit surface, keep prose generic, keep endpoints configurable,
and record the residue as a decided limit rather than an open defect.
Reopen only if a v3 is needed for a *protocol* reason (new fields, new
tiers, a different commitment), at which point slot identifiers ride
along at marginal cost — with a public registry, accepting that the
names then live in the registry.

This is the owner's convention against the project's evidence rule, so it
is the owner's call; the council should make it knowing section 2, not
from the word "residue". If the call goes the other way, section 4 is the
exact plan, so nobody improvises it.

## 4. If adopted anyway: exact v3 + legacy plan

Not implemented in this round, and not small: the known-label sets are
read by the v1 verifier, the v2 validator, the BRL leg, threshold and
tier-operator rounds, and engine/keeper tests; booking journals replay
old rounds; parallel fronts are touching settlement and routing this
cycle. A "small safe emitter" beside all that would be a third format
nobody consumes — the worst outcome.

1. **Freeze legacy.** v1 `verify_round` and v2 `validate_round_v2` keep
   their label sets byte-for-byte, forever. The five recorded rounds and
   every journaled round verify exactly as today. No reinterpretation,
   no label translation table applied to old bytes, no edited records.
2. **v3 shape = v2 shape**, `version: 3`, plus `source_registry_id`
   (SHA-256 of the canonical registry document: slot, leg, parser shape,
   and the venue identity the operators commit to) and slot identifiers
   in place of labels, per leg. The registry is public (section 2); a
   round whose registry id the verifier does not know refuses by name.
   Diversity, discard and reference-leg rules re-state over slots, with
   the reference slot named in the registry, not hardcoded.
3. **One dispatch, no guessing.** Verification dispatches on the signed
   `version` field only; an unknown version refuses. A v3 round must fail
   v1/v2 verification and vice versa (field set and version, as v2
   already fails v1), tested in both directions.
4. **Terms pin the floor.** Vault/oracle-set terms state the minimum
   accepted round version, so a counterparty cannot be downgraded to a
   format they did not agree to; existing terms keep accepting what they
   pinned. Check every place a round's bytes or hash are bound (booking
   journal, threshold event identity, keeper chain) before choosing the
   canonical message — that audit is part of the work, not an assumption.
5. **No dual emission.** One nonce, one round, one version. Emitting the
   same attestation as v2 and v3 doubles the signed surface for zero
   gain and invites picking the convenient copy.
6. **Tests that must exist before it counts:** the five recorded v1
   rounds still verify; a journaled v2 history replays unchanged; v3
   round-trips per purpose and tier, with and without the BRL leg;
   unknown registry, unknown slot, slot both kept and discarded, missing
   reference slot, and version confusion each refuse by name; malformed
   registries (duplicate slot, one venue behind two slots) refuse at load
   — that last one is the only real security the registry adds, so it is
   not optional.
7. **Migration is by new vaults, never by rewriting.** Old evidence stays
   old. The changelog states the version floor change as a design change,
   not a cleanup.

Estimated shape, honestly: a protocol front of its own, with the booking
and threshold consumers, not a documentation round's side task.
