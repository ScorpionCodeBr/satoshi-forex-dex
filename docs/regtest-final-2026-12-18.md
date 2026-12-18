# Final-corrections regtest re-runs — the affected rehearsals on `8f54a14`

2026-12-18 (runs 05:16-05:46 UTC, 02:16-02:46 at -03) · head
`8f54a143c8565344219e038b271fc416a34cfaab`, the final-corrections
integration stitch (DECISIONS 50/51/52: H1-M4 board and transport,
H2-H5 and M1/M2/M3/M6 fund, M5 cliff) · Design, motor and
simulations, NOT a product — adoption zero, no live liquidity, real
stability/peg unproven. Regtest coins, mocktime (an emulated clock),
chosen prices, test keys, one process holding the parties in each
script, no real money, no mainnet.

## Why these five, and what this record is not

`GATES_C7_C8.md` at this head names the evidence still ahead plainly:
"the full fund rehearsal re-run", and "any regtest rehearsal on the
merged head" as not run at the stitch. The diff since `d79223f`
(the head before H1-H5) touches, on the code side,
`prototype/fund_l1.py`, `prototype/regtest/rehearse_fund_l1.py`,
`prototype/sfd-vault/src/fund_fee.rs` and `src/lib.rs` (one re-export
line), `prototype/oracle/early_transport.py`,
`prototype/early_board_keeper.py`, `prototype/route301.py`,
`prototype/cli.py`, `simulate.py` and tests. Checked by import, not
by memory: of the sixteen regtest scripts (fifteen rehearsals plus
one probe), exactly two import a changed Python module —
`rehearse_fund_l1.py` and `rehearse_insured_funding.py`, both
`fund_l1`, the second also importing from the first and driving the
Rust `wp5_setup` binary, which is where `fund_fee.rs` is exercised
(no Rust example uses it). No regtest script imports
`early_transport`, `early_board_keeper`, `route301`, `cli` or
`simulate`: **the transport has no regtest, and nothing below is
chain evidence for H1/M4** — that stays with the transport's own
tests. The two early rehearsals were still re-run as the adjacent
guard, because H1/M4 changed the early surface around them and the
Rust examples they call were relinked from the changed crate; their
Python (`early_settlement`, `cohort_attestation`, `frost`) is
byte-unchanged since `d79223f`. `rehearse_cohort_cet.py` is the
fifth: not code-affected, but the one rehearsal left uncompleted in
debug on the earlier head, so it was completed here in release by
the labelled A15 method below.

**The other eleven scripts were not re-run on `8f54a14` in this
record.** Their earlier results are not re-claimed here, and this
file does not close "every rehearsal on the final head", hosted CI,
or any gate. It closes exactly one named item — the full fund
rehearsal re-run to completion on the merged head — plus the
affected and adjacent evidence beside it. C7/C8 remain whatever the
closing council judges them to be.

## Results

| Script | Why | Result | Wall clock |
|---|---|---|---|
| `rehearse_fund_l1.py` | H2-H5/M1/M2/M3/M6; script and module both changed | **24/24, exit 0** — whole 3,071-bucket table (buckets 0..3070) x 3 members pre-signed and verified secret-free, sign 271.7 s, verify 249.7 s, failures `[]` | 684 s |
| `rehearse_insured_funding.py` | `fund_l1` + Rust `fund_fee` via `wp5_setup` | **18/18, exit 0** | 213 s |
| `rehearse_early_settlement.py` | adjacent early guard, relinked examples | **11/11, exit 0** | 171 s |
| `rehearse_cohort_early.py` | adjacent early guard, relinked examples | **15/15, exit 0** | 193 s |
| `rehearse_cohort_cet.py` | uncompleted in debug earlier; release, labelled | **26/26, exit 0** | 627 s |

94 checks, no failure, no script edited to pass. Wall clocks are
contention numbers (load average 8-12 for the first four on a
shared machine; the cohort re-run started on a quieter one), the
checks are not.

What the fund run proves beyond the short run at the stitch: the
corrected package — derived premiums [18683, 8820, 13383],
consolidation and cap bound in `verify_epoch_package`, a pre-signed
remainder dissolution for every bucket that leaves a remainder
(H4), the dissolution grace — verifies secret-free over the whole
table with an empty failure list, and then spends under real
consensus: the US$ 27,000 bucket-2969 draw pays the haircut
[258011, 79800, 61189] plus 1,000 fee, exactly the 400,000-sat fund;
the US$ 44,100 shallow draw pays the short member whole (342,363),
returns 56,637 to the n-of-n, and the remainder's pre-signed
dissolution confirms pro-rata [27819, 13909, 13909] after its
locktime. Consensus itself refused the non-final draw and
dissolutions, the 2-of-3 theft, the reused signature, the
neighbouring bucket's genuine secret and the double draw. The
insured run confirms the Rust side of the same corrections on chain:
premiums 8,500 and 5,313 are the ledger's, fee vout 1 to the n-of-n
fund, the v1 gate refuses the v2 transaction, the normal-tier draw
is non-final at maturity + 1,800 and confirms after maturity +
3,600 with haircut [151991, 47009] exact. Honest limits unchanged
and stated in each script's header: base cover is maturity-only
(DECISIONS 51), the parametric early tranche is not spent here, one
process holds members and oracle, the carryover is minted by the
rehearsal miner, no fee market contested the fixed fees, and
nothing here proves demand, assembly, or that uninsured strangers
can be capped or charged.

## How they were run, exactly

Bitcoin Core 32.1.0 (`/Satoshi:32.1.0/` in the output), Python
3.12.3, cargo 1.100.1, a roomy `TMPDIR` outside the small tmpfs,
each script starting its own throwaway regtest node from the
repository root, unmodified. Rust was built once, offline, in
release — `cargo build --offline --release --bin wp5_setup
--example regtest_cet --example early_cet`, exit 0, 265 s — and the
release `wp5_setup` copied to `prototype/target/debug/wp5_setup`,
the one path the scripts gate on: the same labelled deviation the
hosted CI documents in `docs/ci-and-verification.md` (same sources,
same lockfile, only the optimization level differs; SHA-256 of both
copies `d20a55411befe3c728c3177e3f873863a340cdf1cb4a4c3e2bfdcf524efa580e`).
Debug-profile evidence is therefore **not** claimed for the insured
run. The early scripts call `cargo run --offline --release`
themselves. `rehearse_cohort_cet.py` calls plain `cargo run`, so,
exactly as in `docs/a15-regtest-record-2026-12-17.md`, a PATH
wrapper inserted `--release --offline` after `run` and nothing else;
the script is unchanged, and the running process was observed as
`target/release/examples/regtest_cet`. One interruption, declared:
the first cohort attempt (05:27 UTC) was killed mid-pre-signing by a
machine restart with no exit code — not a pass, not a failure of the
script — and the complete attempt 2 below is the evidence. The
first four runs overlapped each other; each had its own node, port
and datadir.

## Complete output (verbatim)

### `rehearse_fund_l1.py`

```text
START 2026-12-18T05:16:38+00:00 head=8f54a143c8565344219e038b271fc416a34cfaab
 05:16:39 up  1:41,  0 user,  load average: 8.36, 9.21, 7.76
node: /Satoshi:32.1.0/ (regtest, mocktime)
PASS  deep: premiums [18683, 8820, 13383] plus carryover 361,114 fix the fund UTXO before any broadcast
PASS  shallow: premiums [18683, 8820, 13383] plus carryover 361,114 fix the fund UTXO before any broadcast
PASS  cap: cohort forms under tier 0 and is refused on top of a full insured cap
PASS  deep: whole draw table pre-signed and verified secret-free (3,071 buckets x 3 members, buckets 0..3070)  (sign 271.7s verify 249.7s pure Python; [])
PASS  shallow: US$ 44,100 bucket 3067 shorts only the highest floor, remainder 56,637 sats pre-signed to its dissolution
PASS  deep consolidation: accepted by mempool
PASS  deep: fund UTXO confirmed exactly as pre-signed (400,000 sats, n-of-n script, txid known since setup)
PASS  shallow consolidation: accepted by mempool
PASS  shallow: fund UTXO confirmed exactly as pre-signed (400,000 sats, n-of-n script, txid known since setup)
PASS  deep: US$ 27,000 bucket 2969 shorts all three, shortfall 22,524,550 sats against a 400,000-sat fund, haircut pro-rata
PASS  deep draw before maturity: non-final draw rejected by consensus  (non-final)
PASS  dissolution before its locktime: non-final dissolution rejected by consensus  (non-final)
PASS  2-of-3 theft: subset spend rejected by consensus  (mempool-script-verify-flag-failed (Script evaluated without error but finished with a false/empty top stack element))
PASS  theft with a reused signature: forged third signature rejected by consensus  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  deep: cohort attestation names the crash bucket
PASS  neighbouring bucket secret: genuine secret for the wrong bucket rejected by consensus  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  deep draw: accepted by mempool
PASS  deep: draw confirmed, all three holders paid the haircut [258011, 79800, 61189] (+1,000 fee = 400,000), fund UTXO gone  ([(258011, '5120f9308a019258c31049344f85f89d5229b531c845836f99b08601f113bce036f9'), (79800, '51202f8bde4d1a07209355b4a7250a5c5128e88b84bddc619ab7cba8d569b240efe4'), (61189, '51205cbdf0646e5db4eaa398f365f2ea7a0e3d419b7e0330e39ce92bddedcac4f9bc')])
PASS  double draw: second spend of the same fund UTXO rejected by consensus  (missing-inputs)
PASS  shallow draw: accepted by mempool
PASS  shallow: short member paid whole (342,363 sats), remainder 56,637 back to the n-of-n
PASS  remainder dissolution before its locktime: early dissolution rejected by consensus  (non-final)
PASS  remainder dissolution: accepted by mempool
PASS  shallow: dissolution confirmed pro-rata by contributions [27819, 13909, 13909], nothing stranded by a refused rollover

24/24 checks passed
EXIT=0 END 2026-12-18T05:28:02+00:00 WALL_S=684
```

### `rehearse_insured_funding.py`

```text
START 2026-12-18T05:21:10+00:00 head=8f54a143c8565344219e038b271fc416a34cfaab
 05:21:11 up  1:45,  0 user,  load average: 10.07, 6.95, 6.98
node: /Satoshi:32.1.0/ (regtest, mocktime)
PASS  a: Rust premium 8500 is the ledger's, fee vout 1, insured id the ledger's
PASS  a: Rust v2 gate accepts the finalized funding, same txid
PASS  a: the v1 gate refuses the v2 transaction  (wp5_setup: final funding tx refused: invalid CET transaction: final funding transaction is)
PASS  b: Rust premium 5313 is the ledger's, fee vout 1, insured id the ledger's
PASS  b: Rust v2 gate accepts the finalized funding, same txid
PASS  b: the v1 gate refuses the v2 transaction  (wp5_setup: final funding tx refused: invalid CET transaction: final funding transaction is)
PASS  normal table enumerated whole (3,071 buckets), crash bucket 2969 in it, its draw pre-signed before any broadcast (whole table not re-signed: declared in the header)
PASS  a insured funding: accepted by mempool
PASS  a: funding confirmed -- vault 22,222,222 sats at 0, premium 8,500 to the n-of-n fund at 1
PASS  b insured funding: accepted by mempool
PASS  b: funding confirmed -- vault 13,888,888 sats at 0, premium 5,313 to the n-of-n fund at 1
PASS  consolidation: accepted by mempool
PASS  fund UTXO confirmed as pre-signed (200,000 sats from both Rust fee outputs plus carryover)
PASS  normal draw at maturity + 1,800: non-final normal-tier draw (the 3,600 s delay) rejected by consensus  (non-final)
PASS  cohort attestation names the crash bucket
PASS  neighbouring bucket secret: genuine secret for the wrong bucket rejected by consensus  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  normal draw: accepted by mempool
PASS  normal draw confirmed after maturity + 3,600, haircut [151991, 47009] exact, fund gone

18/18 checks passed
EXIT=0 END 2026-12-18T05:24:43+00:00 WALL_S=213
```

### `rehearse_early_settlement.py`

```text
START 2026-12-18T05:21:12+00:00 head=8f54a143c8565344219e038b271fc416a34cfaab script=rehearse_early_settlement.py
 05:21:12 up  1:45,  0 user,  load average: 10.07, 6.95, 6.98
PASS  prototype vault and -40% row recomputed  ({'address': 'bcrt1p405nwnnqu3gcl77xrxcde0vw26jc5ffae540a50cm6cffcxxstkq76jhsj', 'vault_id': '7cf6424a526ddd91dde3df85f61046fcc2a19d59be3bbfd7c70c54444db327e1', 'total_sats': '222222', 'maturity': '1700604800', 'created_at': '1700000000', 'user_sats': '185185', 'hp_sats': '37037', 'price_cents': '5400000'})
PASS  6-of-7 signed early announcement verifies
PASS  funding output holds the vault total
PASS  first passage is the -40% close, not the later crash  ({'observed_at': 1700010800, 'price_cents': 5400000, 'step': 20})
PASS  six shares reveal exactly step 20
PASS  whole 184-outcome plan pre-signed and gated; Rust adaptor point equals Python's
PASS  early CET is non-final before its locktime  (non-final)
PASS  consensus refuses the step-20 reveal on step 19  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  attested early CET accepted about seven days before maturity
PASS  confirmed at the -40% split, fee from the HP share, funding UTXO gone  ([185185, 36837] txid=cc155ccf2c34e9cb8243773bb4311f53b8b15577627ae9dbb9c2b3261f0db9cf)
PASS  refund after its locktime is refused: the early CET already spent the only output  (missing-inputs)

11/11 checks passed (regtest, mocktime, test keys only)
EXIT=0 END 2026-12-18T05:24:03+00:00 WALL_S=171
```

### `rehearse_cohort_early.py`

```text
START 2026-12-18T05:24:04+00:00 head=8f54a143c8565344219e038b271fc416a34cfaab script=rehearse_cohort_early.py
 05:24:04 up  1:48,  0 user,  load average: 10.83, 9.40, 7.97
PASS  three standing six-hourly checkpoints before maturity  ([1700006400, 1700028000, 1700049600])
PASS  signed checkpoint announcements verify, one stress key, no vault named
PASS  171 rows a checkpoint at 2x (fine buckets + tail prefixes, nothing in band)
PASS  two funding outputs, the vault total each
PASS  in-band checkpoint reveal verifies digit by digit
PASS  in-band reveal completes no row of the plan  (bucket 3210)
PASS  trigger reveal completes exactly one fine row  (bucket 3108 row 184840/37382)
PASS  whole 513-row three-checkpoint plan pre-signed and gated; adaptor point is Python's digit sum
PASS  checkpoint CET is non-final before its checkpoint  (non-final)
PASS  consensus refuses this bucket's digit secret on the neighbouring bucket  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  attested checkpoint CET accepted days before maturity
PASS  confirmed at the bucket representative's split, fee from the HP share, funding UTXO gone  ([184840, 37182] price 5410088)
PASS  below-floor reveal completes exactly one prefix row  (bucket 2969 digits 2)
PASS  tail prefix confirmed as the single-output clamp (whole vault minus fee, no HP output)  ([222022])
PASS  refund after its locktime is refused: the checkpoint CET already spent the only output  (missing-inputs)

15/15 checks passed (regtest, mocktime, test keys only)
EXIT=0 END 2026-12-18T05:27:16+00:00 WALL_S=193
```

### `rehearse_cohort_cet.py (release wrapper, attempt 2)`

```text
START 2026-12-18T05:35:49+00:00 head=8f54a143c8565344219e038b271fc416a34cfaab wrapper=release+offline (A15 method, script unchanged) attempt=2 attempt1_interrupted_by_VM_restart_no_exit
 05:35:49 up 1 min,  0 user,  load average: 3.85, 1.00, 0.34
node: /Satoshi:32.1.0/ (regtest, emulated mocktime clock, rpcport 58143)
PASS  independent USD 1.5x plan: 5,501 CETs, the whole table, total 333,333 sats; bucket 3000 is a cushion row the 2x plan only clamps  (price=3156964 user=316760 hp=16573 2x=5501 CETs 0-5500)
PASS  independent EUR 2x plan: 5,501 CETs, the whole table, total 240,000 sats, bucket 3150 common  (price=6670815 user=149907 hp=90093)
PASS  both rows clear fee + dust, so effective fee is the agreed 200 sats and both outputs exist
PASS  Rust cohort-info equals the independent plans and terms (created one week before maturity)
PASS  USD cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, four distinct DKG points, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=a760d93e657d8747...)
PASS  EUR cohort announced 9 days ahead of a 00:00 UTC maturity, 5-of-7 / 6-of-7, four distinct DKG points, no vault named, FROST signatures verify under the pinned tier keys  (cohort_set_id=eb85dfc7d412a7a7...)
PASS  the two cohorts pin different set ids
PASS  funding UTXO on chain is exactly 333333 sats at the cohort funding address  (d86b6469b6db3c6eb0bdf700f7198ca81987d71562133d7b8cdcc9bea7debdad:0)
PASS  funding UTXO on chain is exactly 240000 sats at the cohort funding address  (0ac66d0f9af7f2fd898171505150d2a80937d8715bec7e22b35e1bf3f996b257:1)
PASS  5 stress signers refused below the 6-of-7 threshold before the burn (share layer, not consensus)
PASS  four normal shares do not aggregate below the 5-of-7 threshold (share layer)
PASS  each aggregate verifies as its own tier and bucket only -- not the other tier, not the neighbour bucket
PASS  wire reveals verify against their pinned cohort; the EUR reveal against the pinned USD cohort is refused (reveal gate, not consensus)  (reveal event_id is not the pinned cohort's; an old or foreign event does not settle this one; reveal currency is not the)
pre-signing cohort grids in Rust (minutes, by design: both full tier grids per call)...
PASS  Rust cohort_set_id and event id equal the pinned Python cohort, both currencies
PASS  Rust adaptor points equal the Python bucket points
PASS  stress locktime is maturity, normal is maturity + 3600, refund maturity + 1 day
PASS  emitted rows are the independent rows, fee from the HP share only
PASS  real 5-of-7 USD cushion normal CET is non-final inside the stress window (consensus)  (non-final)
PASS  real 5-of-7 EUR normal CET is non-final inside the stress window (consensus)  (non-final)
PASS  bucket-3150 stress CET adapted with the real neighbour-bucket 3151 threshold secret rejected (consensus, guard bypassed)  (mempool-script-verify-flag-failed (Invalid Schnorr signature))
PASS  real 6-of-7 cushion stress CET accepted inside its window (consensus)
PASS  USD 1.5x cushion bucket-3000 stress CET confirmed paying the independent row 316760 / 16573 - 200 fee to the user and HP payout addresses  ([316760, 16373] confirmations=1 txid=e4d877a9181ba32e6606f96df9b05f0df945836b254065f85848962d7c8fa9b7)
PASS  USD 1.5x cushion bucket-3000 stress CET spends exactly its funding output and conserves: outputs + effective fee == funding
PASS  real 5-of-7 EUR normal CET accepted after the window (consensus)
PASS  EUR 2x bucket-3150 normal CET confirmed paying the independent row 149907 / 90093 - 200 fee to the user and HP payout addresses  ([149907, 89893] confirmations=1 txid=2a3e431e4c848e3852563c319a8e5b152d8d2fdbef6ff4a73e4693ba8da77b7e)
PASS  EUR 2x bucket-3150 normal CET spends exactly its funding output and conserves: outputs + effective fee == funding

All 26 checks passed in 625 s. Actual 5-of-7 and 6-of-7 cohort DKG shares completed a 1.5x cushion CET and a 2x common-bucket CET under real regtest consensus on an emulated mocktime clock; one process held the operators, so operator independence is not proved here.
EXIT=0 END 2026-12-18T05:46:16+00:00 WALL_S=627
```

Design, motor and simulations, NOT a product — adoption zero, no
live liquidity, real stability/peg unproven, mainnet only on the
owner's new express decision.
