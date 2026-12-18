# Who holds the fund? The L1 carrier of the insurance fund, the protocol fees and the cap — council, 2026-12-17

C8 remainder 3 (`GATES_C7_C8.md` §5): "the insurance fund, protocol
fees and the cap still have no L1 carrier between bilateral
strangers." `insurance.py` is a ledger — per-currency balances,
journaled gap obligations (DECISIONS.md §19), a 50 bp deductible
(§§19/39), pro-rata haircut reporting (§18), fee routing (§§5/7/8),
a fund-conditioned cap (§24) — and DECISIONS.md §35 says it plainly:
"Protocol fees remain ledger numbers; no CET output collects one on
chain." This council was asked who holds the fund BTC, who pays a
draw, and who enforces the cap, in Bitcoin as it exists today. It
proves part of the question impossible, builds the best real form,
and states exactly what remains. Arithmetic:
`scripts/council_fund_l1.py`. Code: `prototype/fund_l1.py`. Tests:
`prototype/tests/test_fund_l1.py`. Chain evidence:
`prototype/regtest/rehearse_fund_l1.py`. Design, motor and
simulations, NOT a product. No real funds, mainnet, token or
external actor anywhere in the denominator.

## Criteria, fixed before counting

1. **No custodian by default.** A design in which a named set can
   sign a theft must pay for that fact in bonds, trust and words,
   and loses to one in which nobody can, at equal economics.
2. **The draw must be the attestation's doing, not a committee's.**
   The same revealed secret that settles the vaults should complete
   the draw; no claim process, no queue, no discretion over who is
   paid first.
3. **Fees on chain or not at all.** A fee output in a real
   transaction, amount computed by the ledger's own functions.
4. **The cap must bind something enumerable.** A cap over supply
   nobody can list is not a mechanism.
5. **Economics before mechanism.** A trustless carrier of an empty
   fund is theatre; each option is priced against the shortfalls
   of DECISIONS.md §30 (a 5% fund covers a 2x gap only to −51.46%).
6. **Nothing legacy breaks.** Versioned terms; a v1 bilateral vault
   settles exactly as before.

## What is impossible, proved

**An open mutual fund, trustless, does not exist in Bitcoin
today.** A fund with arbitrary inflows (who pays, how much, when)
and arbitrary claims (who gap-settled, at what price, in what
order) needs a spend condition that inspects the spending
transaction and the state it settles — a covenant. Bitcoin script
has none: it checks signatures, hashes and time, never output
amounts or destinations, never another UTXO's existence, never
"this spend pays the people the oracle just shorted." The only
output-binding tool is a pre-signed transaction, and a pre-signed
transaction names exact inputs and exact outputs, so it can only be
written for a known UTXO and an enumerated outcome. Therefore
whoever can sign a not-yet-enumerated fund spend can sign a theft
of the fund. That is the whole proof, and every option below is a
way of choosing which side of it to live on: enumerate everything
(closed set, known UTXO), or appoint signers and price their
honesty.

**A global cap and a compulsory protocol fee are impossible for
the same reason, one level up.** Two strangers can always fund a
plain bilateral DLC under a public cohort announcement, pay no
fee, and no consensus rule will ever know a vault exists. The
oracle cannot refuse them selectively — the cohort attestation
(§33) was built precisely so it cannot. Any document claiming a
cap over *all* SFD supply, or fees from *all* vaults, is claiming
an issuer. What can exist is a club: insured supply is enumerable
because membership is an on-chain fact, and the cap and the fee
bind the club exactly.

**Bond slashing is not covenant-enforceable either.** Script
cannot see that the fund UTXO was spent to a thief, so a slash
spend must be signable by somebody's judgement — a tribunal
committee that can spend the bonds, and can therefore steal them.
Bonds with skin in the game (the sibling project's lesson:
summed coverage at least the value in custody, the bond paid to
the victim) price honesty only where an adjudicator already
exists. In Bitcoin today the adjudicator is another committee.

## The number that disciplines everything: the gap is systemic

Insurance diversifies idiosyncratic risk. A BTC crash is not
idiosyncratic: every vault of a cohort gaps in the same bucket,
and a pro-rata draw then pays each holder their private share
within a satoshi (measured: three identical members, −60% bucket,
payouts 99,667 / 99,667 / 99,666 sats). A homogeneous mutual fund
is a private reserve with meetings. Mutuality is real only from:

- **heterogeneity** — different entry prices and classes gap at
  different prices. In the council cohort (2x US$ 10,000 at 90,000;
  2x US$ 5,000 at 72,000; 1.5x US$ 10,000 at 90,000; 400,000-sat
  fund), at US$ 42,000 only the highest floor is short and the
  whole fund stands behind one member — twice a private share
  here. At US$ 27,000 everyone is short and the benefit is gone.
  The benefit lives exactly in the shallow band §30 sized the fund
  for: deductible-plus-a-little.
- **departed members and churn** — fees paid by people who left
  before the crash;
- **commitment inside the epoch** — the money cannot be spent on
  something else the week before it is needed.

And accumulation is slow however it is carried. Recurring fund
income is 1,833 sats a week on a US$ 10,000 vault (stability slice
1,278 + roll half 555), 0.33% of the 5% target, 0.858%/yr of
supply before churn; with churn, 0.978%/yr at c=1 and 1.458%/yr at
c=5 (§30's one-way churn, 60% of mint/redeem fees) — empty to 5% in
5.1 or 3.4 years at flat price with no draws, worse on §30's bear
paths. A −55% shortfall is 2,345,681 sats (0.211C); the 5% fund
covers 23.7% of it, 10.3% at −60%, 3.8% at −70%. Nobody should
read the rest of this document as "the fund makes the peg safe."
It makes the shallow band whole and the deep haircut slightly
smaller, which is what §30 already disclosed.

## The options, priced

**(a) Bonded threshold escrow.** The 6-of-7 stress operators
already exist; give them the fund key and bonds. Six colluding
operators can sign a theft of F, so the six slashable bonds must
exceed F: each bond above F/6, all seven above 7F/6 = 5.83% of
supply locked beside a 5% fund — in BTC, the same asset, so no
volatility margin, the one kindness here. Bond capital at 5%/yr
costs 0.292%/yr of supply against fund income of 0.978%/yr at c=1:
a third of the fund's income spent guarding the fund, before
anyone is paid for operating. Worse, per the proof above, the
slash needs a second committee, bribery only has to beat the
*expected* slash (detection times tribunal honesty), and the
operators who attest the price would also hold the money the
price releases — §33 separated those powers on purpose.
**Rejected for v1.0.** It becomes the right answer only if cohorts
must be open-ended or huge, and then it must be sold as declared
custody, never as trustless.

**(b) Pre-funded epoch fund, enumerated draws.** The trustless
shape, with one lethal variant: an epoch funded only by that
epoch's premiums covers **0.078%** of a −55% shortfall (1,833 sats
against 2,345,681). Enumeration without accumulation is theatre.
The form only works with carryover — the fund UTXO rolls from
epoch to epoch, premiums top it up — which needs interactive
rollover and a fallback when somebody refuses. That is buildable,
and it is what was built.

**(c) Embedded bilateral reserve.** Extra collateral in the vault,
CETs pay it to the holder in the tail. Trustless, immediate, no
setup — and to be whole to −60% it locks 5,416,668 sats, 48.8% of
user collateral, 9.8x the whole 5% fund share; to −70%, 131.7%.
It is the holder's own BTC or the provider's: a higher collateral
class with an insurance label. It carries no fee, no cap, no
mutuality. **Not the fund; already available** to anyone who wants
it by choosing the 1.5x class or locking more, and the honest
comparison every insured cohort must beat in the shallow band.

**(d) Hybrids.** Threshold custody of the carryover with
enumerated draws (the operators pre-sign draws but keep the key —
they can still steal between epochs); n-of-n with a threshold
fallback (the fallback is a theft path with a timelock); underwriter
capital upfront (real insurance, and a named external actor with a
return requirement — outside the v1.0 denominator by the owner's
rule, and worth naming as the only form that makes a deep fund
exist on day one). Each hybrid reintroduces a signer the closed
form does not need. **Rejected for v1.0, underwriters named as a
post-v1.0 economic question.**

## Adopted: the closed insured cohort epoch fund

Insurance is a club good with an on-chain membership list, the
only form enumeration can sign. One epoch is one cohort maturity —
the cohort attestation already standardizes maturity and
enumerates every price bucket at a representative price, tails
included — and members may differ in entry price, class and
notional, because a draw is computed per absolute bucket from
every member's own terms.

- **Custody: the members, n-of-n.** One Taproot output, dead key
  path (a nothing-up-my-sleeve internal key, derivation public),
  one leaf: `<P1> CHECKSIG <P2> CHECKSIGADD … n NUMEQUAL`. No
  operator, keeper, provider or oracle can move a satoshi. No
  bond, because there is no custodian to bond. Cohort cap 64
  (script, witness and, binding first, setup liveness).
- **Fees upfront, on chain, versioned.** Insured terms v2 add a
  fee output to the vault funding transaction, paying the epoch's
  n-of-n script directly: the fund's 60% of the mint fee when new,
  the fund's 20% of the epoch's stability fee, the fund half of
  the 1 bp roll fee — each by the ledger's own functions
  (US$ 10,000 at 90,000, one week: 6,667 + 1,278 + 555 = 8,500
  sats new, 1,833 recurring). Upfront is forced: a mid-epoch fee
  is a UTXO no pre-signed draw names. Redeem-fee slices join the
  next consolidation or not at all, declared. A premium below
  dust refuses by name — a vault that small is told it is
  uninsured, not silently uninsured. The LP, keeper and provider
  slices are owed to named parties, not to a fund, and stay
  bilateral/ledger; the in-kind cents ledger (§12) has no L1 form
  and counts zero, as decided.
- **One session, before any broadcast.** Funding transactions and
  carryover are signed but not broadcast, so every txid is known;
  the consolidation into the single fund UTXO is fixed and
  pre-signed by all; draws and dissolutions are pre-signed against
  it. Anyone can broadcast the consolidation. Nobody can strand a
  fee, and a member who refuses setup is excluded before anything
  locks.
- **Draws enumerated like the tails.** One transaction per bucket
  that leaves anybody short — 3,071 buckets a tier in the council
  cohort, against 5,501 vault CETs a tier already signed —
  adaptor-locked to the **same cohort bucket attestation** that
  settles the vaults. No new oracle event, no new nonce. Each draw
  pays every short member directly, pro-rata by §19 shortfall when
  the fund is insufficient (largest remainder, exact conservation,
  dust withheld and declared), a fixed agreed miner fee, and any
  remainder back to the n-of-n with its own pre-signed timelocked
  dissolution. Locktime mirrors the tier (maturity; +3,600 s
  normal). No claim, no queue, no race: one systemic event, one
  transaction, everyone at once, broadcastable by anyone holding
  the public attestation. A bucket whose every payout is dust is
  not in the table; its money stays for the dissolution — a
  declared dust boundary at the shallow edge, not a hole in the
  crash.
- **The cap at enrollment.** An epoch forms only if insured supply
  including it fits `cap_ladder`'s effective cap (§24), the fund
  figure from the actual UTXO, verified by every member before
  signing. It binds insured supply exactly and uninsured vaults
  not at all.
- **Rollover interactive, dissolution pre-signed.** Members
  co-sign the next epoch, joining and leaving at the boundary;
  refusal falls to the timelocked dissolution, pro-rata by
  cumulative contributions. Priced honestly: a refuser receives
  their cumulative share — at target, 5% of face in BTC, delayed —
  against coverage worth at most that 5%, only in a crash. Cash in
  hand is not obviously worse. This design therefore claims epoch
  commitment, heterogeneity and churn subsidy, **never permanent
  accumulation by mechanism**. A fund that must accumulate against
  its members' will needs a custodian or a covenant; we chose
  neither and say so.

## Trust model, exact

Custody: nobody. Draw arithmetic: recomputed secret-free by every
member before funding (`verify_epoch_package` refuses a missing or
extra bucket, a wrong pre-signature, an unsigned dissolution).
Price: the cohort oracle tiers, exactly as much as the vaults
already trust them — a lying attestation that releases the fund
has already settled every vault wrong, and the fund adds no new
oracle power and no new nonce. Liveness: every member once at
setup; nobody after funding. Privacy: membership, implied
notionals and payout scripts are visible to each other and, on a
draw, to the chain — a real regression against §33's
vault-agnostic privacy, and the price of a fund with no custodian.
Fee market: a fixed pre-signed miner fee can be outbid (a
25-member draw is ~1,792 vB; at 100 sat/vB the fee market wants
~179,000 sats); any holder can CPFP through their own output.
Mitigated, not eliminated.

## Adversaries

- **Operators stealing:** they hold no key. A 2-of-3 member theft
  and a reused-signature theft are refused by consensus in the
  rehearsal.
- **Double draw / race:** one UTXO, one spend; a second bucket's
  draw with its own genuine secret is refused on chain. There is
  no first-come queue to race.
- **Wrong or neighbouring secret:** the neighbouring bucket's
  genuine secret, registry guard bypassed, does not open the draw.
- **Bribery versus bond:** no bond and nobody to bribe for custody;
  the remaining bribe is the oracle attestation itself, already
  priced by the vault design, and the fund makes the crash bucket
  worth at most the fund more — named, not hidden.
- **Ghost member:** a face enrolled without contributions draws
  pro-rata by shortfall, which is why premiums are checked against
  terms at enrollment and the whole table is recomputed before
  funding; the test locks the danger in numbers so the check is
  never treated as decoration.
- **Epoch without a fund:** a fund under its own miner fee refuses;
  one epoch of premiums is 0.078% of a −55% shortfall and the
  document says so wherever the fund is described.
- **Griefing setup / rollover:** exclusion before locking;
  dissolution after. The cost is the accumulation limit above.

## Evidence

- **Offline: 36 tests** (`prototype/tests/test_fund_l1.py`):
  adaptor pre-signatures in both parities adapting to valid BIP340
  and never with a wrong secret, custody script and dead key path,
  premiums as the ledger's own numbers, the draw table as a
  hole-free prefix, conservation across it, the systemic theorem,
  heterogeneity, dust, the ghost member priced, sighash binding,
  cap at enrollment including the fund gate above tier 0, package
  refusals by name.
- **Regtest: 24/24** (`prototype/regtest/rehearse_fund_l1.py`,
  Bitcoin Core 32.1.0, mocktime). Two cohorts of three
  heterogeneous holders; cohort 1 pre-signed its **whole draw
  table — 3,071 buckets x 3 members — and the secret-free verifier
  recomputed all of it** before any broadcast (sign 288.6 s, verify
  425.3 s in pure Python under heavy shared load; the vaults' Rust
  path signs 5,501 CETs a tier in about 19 CPU-seconds, so this is
  a prototype-language cost, declared, not a design cost). Fee
  outputs of 8,500 / 5,313 / 8,500 sats plus a 379,687-sat
  carryover consolidated into the 400,000-sat fund UTXO exactly as
  pre-signed. Consensus refused the non-final draw, the non-final
  dissolution, a 2-of-3 theft, a reused-signature theft and the
  neighbouring bucket's genuine secret. At US$ 27,000 (shortfall
  22,524,550 sats against the 400,000-sat fund) the draw confirmed
  paying 258,011 / 79,800 / 61,189 sats, the pro-rata haircut
  exact; a double draw was refused as missing inputs. At
  US$ 44,100 the one short member was paid whole (342,363 sats),
  56,637 returned to the n-of-n, and the remainder's pre-signed
  dissolution confirmed after its locktime (27,819 / 13,909 /
  13,909).
- Honest edges: one process held the members and the single test
  oracle (threshold tiers aggregate to the same scalar and bucket
  message, proved where they live; no DKG re-run); vault collateral
  outputs were placeholders because the Rust builder does not yet
  emit the v2 fee output; the carryover was minted by the rehearsal
  miner instead of accumulated over years — exactly the problem
  priced above; only spent buckets are chain evidence; no fee
  market contested the fixed miner fee; nothing about Signet,
  demand, or members assembling follows.

## What this closes, and the exact remainder

The carrier exists: custody with no custodian, protocol fees
collected on chain as a versioned output, enumerated draws with
the haircut in the signed outputs, the cap binding insured supply,
and an exit that strands nothing — motor, tests and consensus
evidence. What it does **not** do, and no v1.0 code can: charge or
cap uninsured bilateral strangers (proved above), make the fund
deep on day one (accumulation is years, or underwriter capital),
or accumulate against its members' will.

Exact remainder for the closing council: (1) the Rust vault
transaction builder and the drivers do not yet emit or carry the
v2 fee output and the setup session — specified, built and
rehearsed in Python here, deliberately not wired across parallel
fronts mid-cycle; (2) no transport for the setup session; (3) the
normal tier's draw table is the same mechanism with a second
announcement and locktime, library-shaped but not chain-spent
here; (4) Portuguese pair of this record. If the closing council
accepts the proved boundary — insured cohorts carried, uninsured
strangers neither charged nor capped — remainder 3's mechanism is
closed and (1)–(2) are wiring. If it demands a global cap, the
honest answer is that the demand is for an issuer or a covenant,
and the slice cannot close in Bitcoin today. That choice belongs
to the closing council, with this document as its evidence.
