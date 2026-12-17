# Cohort tails: council decision with numbers (2026-12-17)

Status: decided by the internal council and implemented in
emulation the same day; the integrator numbers it in
`DECISIONS.md`. Signet/test only. No mainnet, no real funds, no
token. This is the cohort half of the C8 adversarial finding
that settlement outside the band did not exist on L1; the
per-vault half is its own front, and both pay the same clamp so
one crash never settles two ways.

## The defect, in sats

A cohort vault pre-signed only the buckets whose representative
lies in its class band. On the USD prototypes (US$ 100 at
BTC/USD 90,000, declared examples): 2x band buckets 3072..3349,
1.5x 2990..3349. Bucket 3071, one bucket under the 2x floor,
completed nothing, so the refund returned each side its own
collateral: the user got 111,111 of 222,222 sats where bucket
3072 paid 221,194. At 1.5x the cliff was 222,222 of 333,333.
−60% (bucket 3026) and −70% (2969) were refund outcomes, not
the clamped rows the economics modelled; above the cap the
refund handed the user the whole upside the hedge provider had
bought. An oracle print near the edge was worth a bribe of the
entire counterparty share — 50.0% of the 2x vault, 66.7% at
1.5x (`scripts/cohort_tail_options.py`, exact rationals).

## Criteria, fixed before counting

1. Completeness: every price an oracle can attest completes
   exactly one CET a tier; no edge moves more than one grid
   step; the refund stops being a settlement outcome.
2. No new trust or liveness cliff: no extra reveal whose
   absence kills settlement, no reference price a cohort can
   refuse in a volatile week, no pair of events that can
   disagree.
3. Vault-agnostic privacy kept, ideally improved: the oracle
   learns no vault, and sizes should not leak class or entry.
4. Recurring cost a roll, measured: pre-signing CPU, receiving
   gate, storage, wire, for user and provider.
5. Operator cost: nonce DKGs and one-shot burns a cohort.
6. Implementation and testability in the existing code.
7. Network fees and who pays every line.

## Measured unit costs

`prototype/sfd-vault/examples/cohort_tail_bench.rs`, release,
process CPU on the shared reference machine (wall clock there
measures neighbours): two-party MuSig2 pre-signing including
aggregation 3.489–3.500 ms/CET, secret-free receiving gate
0.324–0.347 ms/CET, on the then-current 278/360-CET plans.
Debug is 26.6–26.7 ms/CET, which prices the test suite, not a
wallet. Storage is the real SFDC encoding, 69 bytes a CET plus
202 fixed; wire 98 bytes a CET a party (66 nonces + 32 partial),
headers excluded. Exactly one CET ever confirms in every shape:
154 vB with two outputs, 111 vB for the single-output floor
tail (3,080 / 2,220 sats at 20 sat/vB), fee from the provider
share, from the user's total only where that share is dust.
Shapes therefore do not differ in network fees.

## The options, counted

Per tier unless said; two tiers and one refund a vault. Signing
and gate are CPU-seconds a vault, both parties and aggregation
included (roughly half a party). DKGs are nonce ceremonies a
tier a cohort. Full output: `scripts/cohort_tail_options.py`.

| shape (2x / 1.5x) | CETs/tier | sign s | gate s | stored B | wire B/party | DKG | complete? |
|---|---|---|---|---|---|---|---|
| status quo, band only | 278 / 360 | 1.95 / 2.52 | 0.19 / 0.25 | 38,566 / 49,882 | 54,488 / 70,560 | 1 | no: refund cliff |
| extended band [P0/10, 10 P0] | 923 | 6.46 | 0.64 | 127,576 | 180,908 | 1 | no: same cliff in sats, moved |
| **full enumeration 0..5500** | **5,501** | **38.51** | **3.82** | **759,340** | **1,078,196** | **1** | **yes** |
| window [ref/8, 4 ref] + 2 tails | 698 | 4.89 | 0.48 | 96,526 | 136,808 | 1 | yes, if the band fits |
| coarse second event, worst band | 421 / 503 | 2.95 / 3.52 | 0.29 / 0.35 | 58,300 / 69,616 | 82,516 / 98,588 | 2 | yes, two events |
| digit decomposition, 13 bits | 294 / 382 | 2.06 / 2.67 | 0.20 / 0.27 | 40,774 / 52,918 | 57,624 / 74,872 | 13 | yes |
| threshold ladder | coarse order | — | — | — | — | 61–77 | dominated |

What the oracle attests in each: full enumeration, the same one
bucket message as today, clamped to the pinned table (bucket 0
is one cent, 5500 is 821,152,920,986 cents, so the clamp
aggregates only prices past those edges, at the clamped split).
Window: one message, but the announcement gains a reference
bucket and two aggregated tail outcomes. Coarse: a second
nonce attesting a coarse bucket (m ≈ 72–91 fine buckets at the
worst band position, not the prototype's alignment luck), fine
CETs to the coarse boundaries, coarse CETs outside. Digit: 13
nonces attesting the bits of the bucket index, band CETs plus
16–22 dyadic tail prefixes. Threshold ladder needs a nonce a
threshold where the coarse event needs one: dominated, rejected
without a row of its own costs.

## Decision: full enumeration for v1.0

Every cohort vault signs all 5,501 buckets a tier: the band at
its representatives exactly as before, below the floor the
whole total to the user, above the cap the cap split
(55,556/166,666 sats on the 2x prototype, 55,556/277,777 at
1.5x). The attested bucket is clamped to the table and the
message layer refuses a bucket past it, so no price names a
bucket no vault signed.

Why, against the criteria. It is the only complete shape with
no new trust, liveness or reconciliation surface (1, 2): one
nonce, one reveal, the announcement format untouched, no
reference price. Privacy improves (3): every vault of every
class and entry now signs, stores and sends exactly the same
count and byte sizes, where band, coarse and digit counts leak
class and band position. Operator cost is unchanged (5): 6
nonce DKGs a day over three currencies and two tiers, against
12 coarse and 78 digit. It runs through the existing
variable-length transaction layer, gates and encoding (6),
which is why it could be implemented and proved, not just
designed, in this round.

The price is criterion 4, and it is real: about 19 CPU-seconds
a party a weekly roll on the reference machine, 759,340 bytes
stored, about 1.08 MB a party on the wire — roughly 8–19 times
the alternatives. A provider with 10,000 cohort vaults signs
about 53 CPU-hours a week and stores 7.6 GB; a keeper holding a
blob holds 759 KB. That is tolerable, not free, and a cheap
phone was not measured here: no physical hardware exists in
this project, so phone time is an unmeasured limit, not a
number this document invents. Who pays: each party its own CPU,
storage and wire; the provider's share presumably enters its
funding price (not measured); operators nothing new; miners
the one confirming CET, as before.

Rejected, with the reason that decided it. Extended band fails
criterion 1 outright: the cliff in sats is identical, only
further away. Window-plus-tails is cheap and single-nonce, but
the cohort a weekly vault funds was announced 8–22 days before
maturity, and entry must sit at ref/4..2·ref (2x) or
3·ref/8..2·ref (1.5x): a fall past that since announcement
refuses the cohort in exactly the volatile week it is wanted,
and the reference bucket is oracle discretion in the
announcement. Coarse second event is the best successor and is
pre-designed below, but it doubles nonce ceremonies, needs a
second reveal whose absence kills the tails, and a buggy or
inconsistent pair of events makes a band and a tail CET
completable at once — mitigable by locktime priority (band
first, tail later, refund last), yet a race surface full
enumeration simply does not have. Digit decomposition is the
cheapest in CETs and the dearest in ceremonies: 13 nonce DKGs,
13 burns and 13 reveals a tier, the objection DECISIONS 33
already recorded, now with liveness multiplied by 13.

Reopening trigger, pre-registered: if a measured device or
provider cost bites — a real cheap-Android pre-signing over two
minutes, provider signing or storage shown to price cohort
vaults out, or the debug test suite's 293 CPU-seconds a full
setup shown to stall verification in practice — the successor
is the coarse second event at m ≈ 72–91 with locktime priority
and a consistency gate, recounted then. The table top is the
other trigger: a cap reaching past bucket 5500 already refuses
by name, and extending the table is a versioned decision, never
a silent extrapolation.

## What was implemented

- Python `cohort_attestation`: `MAX_BUCKET`,
  `attested_bucket_for_price` (clamped), `clamped_settle_sats`,
  whole-table `vault_cet_plan`, a verifier that refuses a
  band-only plan by name, `bucket_message` refusing off-table
  buckets, `attest` clamping. Representatives are cached exact
  rationals, unchanged values.
- Rust `cohort.rs`: `clamped_settle_sats` and the whole-table
  plan, band vectors pinned at their indices; `cohort_tx.rs`
  unchanged in mechanism, gates and messages now whole-table,
  with a transaction-layer test completing bucket 3026 (single
  output, total minus fee) and a cap-tail bucket from the reveal
  alone, and a neighbouring reveal still refusing.
- Driver, WP5 counts, regtest rehearsal's independent plan and
  the pinned tests updated to the whole table; the A15 script
  still measures the band it was written for, labelled.
- Regression first: `test_cohort_tails.py` failed on the old
  code (bucket 3071 absent) and passes now — every bucket
  settles and conserves, floor and cap clamps exact, no
  one-bucket jump reaches 1% of the total, band-only and
  tampered plans refuse.

## Honest limits

Emulation and offline proof only: no tail CET was spent in
regtest in this round (the rehearsal derives the whole-table
plan independently and still spends band and cushion rows; a
tail spend is the named next evidence, and each debug setup it
builds now costs about 293 CPU-seconds). Suite arithmetic, so
nobody discovers it by timeout: the Rust cohort tests build
three full setups, the WP5 cohort test one through the debug
binary, and each regtest cohort call one — about 293 debug
CPU-seconds each against 38.5 in release, before gates. Shape
tampering now refuses on the plan alone, before any whole-table
rebuild, but honest setups pay in full; running the
cohort-heavy suites in release is the recommended integrator
choice, and a debug suite that stalls in practice is the
reopening trigger above, not a surprise to absorb silently. Completion re-derives
the whole tier, so settlement CPU grew with the plan. The
threshold path's caller must clamp the agreed bucket
(`attested_bucket_for_price`); the message layer refuses an
off-table bucket, so forgetting fails closed, not silently.
Early roll at ±30% stays cooperative on the cohort path — the
adversarial finding 2, not closed here; what closed is that
refusal plus a crash now settles at the clamp at maturity
instead of the refund. Fund custody, adoption, live liquidity
and real peg stability remain post-v1.0 limits, untouched by
this decision. 100% of anything here would mean the design,
motor and simulations on the closed ruler, not a product.
