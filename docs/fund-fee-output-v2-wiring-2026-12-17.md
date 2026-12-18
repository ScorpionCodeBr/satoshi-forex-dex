# The fund's v2 fee output in the Rust builder and the drivers (2026-12-17)

DECISIONS.md section 43 adopted the closed insured cohort epoch
fund and named its exact remainder: "the Rust vault transaction
builder and the drivers do not yet emit or carry the v2 fee
output and the setup session (specified, built and rehearsed in
Python); no transport for the setup session; the normal tier's
draw table is library-shaped, not chain-spent". This slice closes
the builder and driver half, spends one normal-tier draw, and
states what it did not do. Design, motor and simulations, NOT a
product; regtest coins, no mainnet, no real funds.

## What was built

**`prototype/sfd-vault/src/fund_fee.rs`** — insured terms v2
beside the legacy terms, never inside them:

- `InsuredVaultTerms` wraps one `VaultTerms` with the epoch it
  insured into (epoch id, the epoch's n-of-n Taproot fund script,
  epoch length, stability rate, new/recurring, roll charged or
  waived by the section-5 ceiling) and derives the premium and
  the insured id. A fund script that is not a P2TR program over a
  real point refuses (a single-key fund address is a custodian),
  a rate outside the decided 100–800 bp band refuses, and a
  premium below 330-sat dust refuses by name. `validate`
  re-derives the whole record, so an edited premium, script or
  id never reaches a builder.
- `epoch_premium_sats` is the ledger's arithmetic floor for floor
  (`fund_l1.epoch_premium_sats` over `lifecycle.fee_sats`,
  `amm.split_fee_amount`, `insurance.stability_fee_sats`): fund
  slice of the 10 bp mint fee when new, floor 20% of the epoch's
  stability accrual, floor 50% of the 1 bp roll fee when charged.
  US$ 10,000 at 90,000 for one week: 6,667 + 1,278 + 555 = 8,500
  sats new, 1,833 recurring; the 1.5x twin pays the same premium,
  because the HP's extra cushion is not insured notional.
- One builder, not two: `tx.rs`'s funding builder learned to
  carry an optional second output on the user side, and the v1
  entry point passes none. Output 0 stays the class total the
  CETs spend, output 1 is the exact premium to the fund script
  itself, then change; the user carries the premium (mint,
  stability and the section-5 roll fee are all user-paid in the
  ledger), the HP side and the miner-fee shares do not move. A
  premium paying the vault script or a change script refuses.
- Secret-free gates mirror v1 through the same shared code:
  `verify_funding_psbt_insured` before any wallet signs,
  `verify_final_funding_tx_insured` over the finalized
  transaction. A dropped, shaved or redirected premium, a
  recurring premium where the terms say new, a smuggled sighash
  type and the validly signed v1 twin all refuse.
- Identity cannot collide where money binds: the vault id is
  unchanged (grids and pins name vaults by it), the insured id
  hashes it with every insurance field and the derived premium
  under a v2 domain (`fund_l1.insured_vault_id` is the same
  preimage in Python), and the v2 funding txid is never the v1
  twin's, so no CET, refund, consolidation or draw pre-signed
  for one can spend the other.

**The binary** (`wp5_setup`): one optional trailing
`insured-v2 <epoch-id> <fund-script-hex> <epoch-seconds>
<stability-bps> <new|recurring> <roll-charged|roll-waived>` block
on `cohort-setup` and `verify-funding`, plus two secret-free
modes that require it — `insured-terms` (derived premium and id)
and `insured-funding-psbt` (the setup session needs every funding
txid and fee outpoint before the consolidation and draws are
pre-signed, and a PSBT needs no secret). Funding modes require
the epoch to be the vault's own length; `grid-v2` beside
`insured-v2` refuses, as does insurance on any per-vault mode.

**The WP5 driver** (`prototype/wp5.py`): `setup_vault(...,
insurance=...)` and the matching CLI flags. The driver prices the
premium from `fund_l1.py` before Rust runs and requires the
builder's printed slices, total, fee vout, script and insured id
to agree satoshi for satoshi; the record carries the insurance,
`record-funding` re-prices it fail-closed before verifying, and
`status` shows it. Insurance without a cohort pin refuses —
there is no epoch to insure into.

## The dust fact, stated plainly

At the WP5 driver's capped prototype scale the premium is dust:
**84 sats** on the US$ 100 design vault (111,111 sats a side),
against 330-sat Taproot dust. Every shipped WP5 vault therefore
refuses insurance by name, and the test suite asserts exactly
that. The wiring is exercised end to end only with the cap raised
in the test (the council's US$ 10,000 example, real cohort grids
pre-signed against the insured funding txid, reopening verified)
and in regtest. Nobody should read this slice as "WP5 vaults are
insured"; they cannot be, at faucet scale, and the driver says
so instead of silently leaving them uninsured.

## Evidence

- Rust (`fund_fee` tests): the ledger's premium vectors slice for
  slice (both classes, rates 100/300/517/800, waived rolls,
  recurring), dust and bad fields refused by name, insured ids
  separated by every field, the exact fee output on the user
  with the HP change unmoved, the secret-free gates against
  dropped/shaved/redirected/recurring/smuggled shapes, the final
  gate accepting the signed v2 transaction and refusing the
  signed v1 twin — and **the v1 funding PSBT byte-identical to a
  vector captured at the base commit** before the shared builder
  changed, txid included.
- Python (`prototype/tests/test_fund_fee_wiring.py`): the
  binary's premium and insured id re-checked against
  `fund_l1.py` live; PSBT bytes parsed in the test, not believed
  from printed fields; the refusals; the driver dust refusal and
  the real-notional insured cohort setup, status, and a tampered
  recording that no longer re-derives.
- Regtest (`prototype/regtest/rehearse_insured_funding.py`),
  **18/18**: two heterogeneous members, each funding PSBT from
  the Rust binary (real MuSig2 vault total at 0, 8,500 / 5,313
  sats to the n-of-n fund at 1), wallet-signed, accepted by the
  Rust v2 gate and refused by the v1 gate; consolidation and one
  normal-tier draw pre-signed before any broadcast; both fundings
  and the 200,000-sat fund UTXO confirmed exact; the normal draw
  **non-final at maturity + 1,800** where a stress draw would
  already be final, the neighbouring bucket's genuine secret
  refused by consensus, and after maturity + 3,600 the attested
  US$ 27,000 draw confirmed paying the pro-rata haircut
  [151,991, 47,009] exact, fund gone.

## Exact remainder

- **The whole normal-tier table was not re-signed.** It is
  enumerated whole (3,071 buckets, the spent bucket in it), but
  signing measured about 0.13 s a bucket in pure Python — some
  six minutes, plus as much verifying — for a table whose stress
  twin was already signed and verified whole
  (`rehearse_fund_l1.py`) and which differs only in announcement
  and locktime. One normal bucket is now chain-spent; only spent
  buckets are chain evidence either way.
- **The roll transaction carries no v2 fee output.** A successor
  funded by `roll_tx` rather than a fresh funding transaction
  pays its next epoch's premium only if the epoch re-forms around
  a funding transaction. Wiring the roll shape (and its
  withdrawal twin) is its own slice, with the section-5 roll fee
  already inside that transaction to reconcile against.
- **No transport for the setup session** (a parallel front), and
  the binary stays 2x only, as every driver mode: the library
  builds and tests 1.5x insured funding, no driver mode names a
  class.
- The builder cannot know the fund script really is the epoch's
  n-of-n leaf (shape and point only; the setup session derives it
  from the member keys and every member recomputes it), cannot
  know the epoch formed under the cap, and cannot make insurance
  compulsory — section 43 proves that impossible in Bitcoin
  today, and the v1 builder beside the v2 one is that proof in
  code. One epoch of premiums is 0.078% of a −55% shortfall;
  nothing here makes the peg safe.
