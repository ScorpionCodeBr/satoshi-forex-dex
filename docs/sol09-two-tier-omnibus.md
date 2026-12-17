# SOL-09 — Two tiers, and why the omnibus tier is not buildable today

Status: decided (DECISIONS.md section 23, option C: Tier 1
bilateral for now, fungible Tier 2 a post-v1.0 limit); design
specification + accounting emulation
(`prototype/omnibus_exit.py`). No BitVM2 code, no ZK circuit, no
bridge, no mainnet. This document deliberately does not claim them.

## The paradox is real

A DLC vault is 2-of-2 between the original user key and the hedge
provider. A secondary SATX holder does not hold that key, so they
cannot co-sign weekly rolls or an L1 exit for "their" vault. Fungible
SATX therefore cannot be a direct claim on bilateral DLC vaults.
Any text implying otherwise is wrong and must be corrected wherever
it appears.

## Verified facts vs. speculation (checked 2026-12-17)

Fact, from public sources: the target rollup named in DECISIONS.md
§1 runs a BitVM2-family bridge (Clementine) in production since
2026-01-27; peg-in/peg-out is fixed at exactly 10 BTC or multiples
(a consequence of the pre-signed transaction graph, not a policy
knob); smaller amounts are routed to third-party swaps; security is
stated as 1-of-N honesty (one honest signer and one honest
watchtower prevent an *incorrect* peg-out); deposits need 6+
confirmations and have a 200-block refund path; reported volume was
150 BTC in the first six months. Sources:
https://bitcoinrollups.io/news/citrea-reports-150-btc-in-clementine-bridge-volume-after-six-months.html

Speculation in the audit text, NOT fact:

1. **The bridge is not a generic omnibus vault.** It moves BTC into
   the rollup's native asset along pre-approved exit paths. It does
   not host DLC payout grids, weekly rolls, hedge providers, or
   arbitrary application state. "Lots of 10 BTC, compatible with the
   bridge" does not make an SFD vault bridge-compatible; an SFD
   omnibus would be a *new* BitVM2 program — exactly the custom
   bridge DECISIONS.md §1 rejected because this project would become
   author and auditor of its own bridge. Adopting SOL-09 as written
   reopens that decision; it is not a silent implementation step.
2. **`forceExit(amount, zk_burn_proof)` for arbitrary amounts
   contradicts the fixed denomination.** A retail exit is not a
   multiple of 10 BTC. Partial exits need aggregation to a whole lot
   or broker liquidity — a market/liquidity assumption, not a proof.
   The emulation enforces this distinction in code.
3. **1-of-N honesty is a safety assumption, not liveness or a
   guaranteed exit.** It can prevent an incorrect peg-out; it does
   not force a timely correct one under operator inaction, fee
   spikes, censorship, or missing challenger capital. The audit's
   "sovereign exit guaranteed under 1-of-N" and "liveness with 100%
   of retail offline" do not follow. Rolls executed by brokers also
   mean brokers hold the roll-signing power users gave up — a trust
   and regulatory surface, not its removal.
4. **A bond below the lot does not make holders whole.** Public
   reporting puts operator collateral well below 10 BTC. Slashing
   `min(bond, claim)` leaves an uncovered remainder (emulated and
   tested); "honour or lose the bond in 7 days" is an incentive, not
   full collateralization, and the 7-day challenge timing for a
   hypothetical SFD program is invented, not measured.
5. **No ZK burn proof for SATX exists**, nor an anchored-state
   verifier on L1 that an SFD contract could call. The rollup proves
   its own state transitions; that is not an application-level
   burn-proof API.

## The two tiers, honestly

**Tier 1 — bilateral, non-fungible (buildable; what the prototype
is).** Direct DLC vaults, self-custody, minimum size per the L1 cost
analysis, no transferable SATX issued against them. The holder and
the key are the same person, so rolls and exits work.

**Tier 2 — fungible SATX (post-v1.0 limit, gated).** Fungible SATX
requires pooled collateral whose controller is not the end holder.
Candidate shapes, none chosen here: (a) collateral held on the
rollup itself (bridged BTC in a contract — then the DLC is gone and
bridge risk replaces it, and the 10 BTC denomination only affects
treasury operations, not users); (b) a custom BitVM2 omnibus program
(rejected-bridge decision must be explicitly reversed first, with
independent review); (c) bonded brokers with plain, disclosed
counterparty risk (not "trustless"). Shape (a) is the only one whose
components exist in production today, and it changes the whitepaper's
"rollup holds no vault BTC" claim — an owner-level design decision,
recorded here as open at writing; since decided by delegation in
DECISIONS.md section 23 (2026-12-17): option C, Tier 1 bilateral
non-fungible for now -- not shape (a), not shape (b), and not
shape (c) bonded brokers either. Fungible Tier 2 is a post-v1.0
limit with the reopening gates below, not a pending decision.

Gates before any Tier 2 with value: demonstrated forced exit on a
testnet of the actual target (already a DECISIONS.md §1 gate),
partial-exit liquidity under stress, bond sizing against lot size,
broker key compromise and roll-signing limits, and independent
review. Until then v1.0 is Tier 1 plus accounting emulation, and
fungible SATX must not be described as sovereign-exit backed.
