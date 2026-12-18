# Satoshi Forex DEX (SFD)

**The vision: every fiat, backed by bitcoin; every pair, tradable at 3 a.m.
on a Sunday; every holder, their own bank.**

**What exists today is a laboratory, not that product.** SFD is a design, a
working bilateral vault prototype on Bitcoin test networks, and an emulated
engine and market. Adoption is zero, there is no live liquidity, no token,
no mainnet deployment, no independent audit, and no real funds. Do not send
funds to any address claiming to be SATX.

> **The short glossary.** A **vault** is bitcoin locked by two keys —
> yours and a hedge provider's (**HP**, the party taking the other
> side). A **DLC** (discreet log contract) is the Bitcoin construction
> that pays the vault out by a price an oracle attests, without the
> oracle ever holding funds. A **CET** (contract execution
> transaction) is one pre-signed payout, one per price step. **SATX**
> is the unit that should be worth one unit of currency X; **BULL2**
> is the leveraged other side. **L1** is Bitcoin itself. **WP**, **A**,
> **B** and **C** numbers are work packages and ruler slices in
> `V1_RULER.md` — bookkeeping, safe to skip on a first read.
> **DKG** is the ceremony where oracle operators make one shared
> key none of them holds alone; **TWAP** a time-weighted average
> price; **CPFP** paying a stuck transaction's fee through its
> child; an **AMM** an automated market-maker pool; **bp** a basis
> point, 0.01%. Tails **301/302** are the two pre-signed outcomes
> outside the price grid: below the floor, and above the cap.

**Run it in 30 seconds** (Python 3, standard library only, POSIX shell,
offline; reference environment Python 3.12.3 on Linux — native Windows
is not claimed as tested). From the repository root:

```bash
git clone https://github.com/ScorpionCodeBr/satoshi-forex-dex.git sfd
cd sfd
python3 simulate.py --short   # laboratory emulation; a dozen lines, OK verdict last
```

Portuguese: [README.pt-BR.md](README.pt-BR.md) ·
Manifesto: [MANIFESTO.md](MANIFESTO.md) ·
Full design: [WHITEPAPER.md](WHITEPAPER.md) ·
Closed v1.0 ruler: [V1_RULER.md](V1_RULER.md) ·
Manual (start here): [MANUAL.md](MANUAL.md) ·
Design version **0.11.1** (2026-12-18; 0.11.x on purpose, 1.0.0 reserved for independent operators, WP6 observed, and real liquidity): [CHANGELOG.md](CHANGELOG.md) —
design, motor and simulations on the closed ruler, NOT a product:
adoption zero, no live liquidity, real stability/peg unproven,
mainnet only on the owner's new express decision.

## Status, on two rulers (2026-12-18)

Both numbers are always reported together, so closing the v1.0 scope can
never look like a jump in progress. The distance between them is the
point: a closed laboratory ruler beside a much larger vision.

| Ruler | Progress | Denominator |
|---|---|---|
| **v1.0** ([V1_RULER.md](V1_RULER.md)) | **37/37 slices closed = 100%** (DECISIONS 53 condition met 2026-12-18: the first hosted push was unrunnable and C7 reopened at 36/37, then the corrected push at `17d4fe4` was green in both `ci.yml` and `regtest.yml`, job by job in `GATES_C7_C8.md`) | Tier-1 bilateral, non-fungible design for USD/EUR/BRL — design, motor and simulations reachable offline, on regtest/Signet, and in labelled emulation. Only a closed slice counts; partial counts zero. |
| **Full vision, Phases 0–5** ([ROADMAP.md](ROADMAP.md)) | **40.8%** | Everything the roadmap promises, including audits, guarded mainnet, years of clean operation and the long tail. Weights and arithmetic below; a partial deliverable counts 0.5. |

Decided, and therefore not "waiting on the owner" anywhere:

- **Tier 1 bilateral, non-fungible (DECISIONS.md section 23, 2026-12-17).**
  v1.0 is direct DLC vaults between the user key and a hedge provider, plus
  accounting emulation. No transferable SATX is issued against them, because
  a secondary holder does not hold the vault key and cannot co-sign weekly
  rolls or an L1 exit. Fungible Tier-2 SATX, omnibus rolls and tradable
  BULL2 are honest post-v1.0 limits, reopened only on evidence (a mature,
  verifiable bridge or demonstrated demand, plus the gates in section 23).
- **Economics councils (sections 21–22):** capped kinked funding (12% hard
  cap, mint pauses instead of the fee rising without bound), a 1.5x vault
  class, no BTC-denominated subordinated tranche, a divergence fee, capped
  forwards, oracle fee slice from genesis. Slice B10 wired it in
  emulation (2026-12-17): bonded HP capacity registry, journaled
  funding, capped mining-fee pass-through, signed spot with mint
  pause, and the 1.5x class across L1 terms, CET grid and engine
  journal — with named limits in the ruler (WP5 driver still 2x
  only, no live HP capital). A15 then built the 1.5x cohort band
  [P0/3, 2.0x] and confirmed a 1.5x cohort bucket on regtest
  (26/26 checks, emulation limits in the ruler).
- Rollup target and fallback, oracle lag, pool parameters, roll fee and
  PTAX midpoint: DECISIONS.md sections 1–20, indexed in `spec/params.json`.

Proven so far, precisely: USD and EUR vaults were funded and settled on
Signet under one oracle round (both CETs confirmed in block 335268,
2026-12-15); the transaction set, refund and roll shapes pass a regtest
consensus rehearsal; and actual DKG 5-of-7/6-of-7 threshold shares
completed both tier CETs on regtest (21/21, consensus rejecting the
cross-tier secret — one process held the operators, so independence is
not proved), with the v2 price round signed by those shares, consumed
fail-closed by the engine, and signed in a per-operator session
over loopback transport (emulation; one process still holds the
operators). The mint cap is fund-gated in code (DECISIONS 24):
promotion without a funded insurance fund unlocks nothing past the
bootstrap cap.
That proves the prototype path on test networks. It does **not** prove a
peg, solvency under a real gap, that hedge-provider or LP capital shows up,
or that seven independent operators exist. The WP6 Signet roll maturing
2026-12-22 is a dated observation, not a result claimed early.

## How it works

```mermaid
flowchart LR
    U["User<br/>(own key)"] -->|"locks M/P0 BTC"| V["Bilateral Taproot DLC vault<br/>303 CETs (grid + 2 tails) + timelocked refund<br/>PROVEN: regtest (tails single-oracle); Signet USD/EUR pre-tail"]
    H["Hedge provider<br/>(own key)"] -->|"locks M/P0 BTC"| V
    O1["Single oracle, TWAP<br/>PROVEN on Signet"] -->|"attestation"| V
    O2["Threshold oracle 5-of-7 / 6-of-7<br/>PROVEN on regtest: shares completed<br/>both tier CETs; one process, no independence"] -.->|"signed v2 round: producer, engine and<br/>transport session built (loopback emulation)"| V
    V -->|"CET in range [0.5x, 2.0x]"| S["Settlement in BTC<br/>user: M worth, before fees;<br/>provider: the rest"]
    V -->|"oracle silent"| R["Timelocked refund"]
    V -->|"7 days or ±30%"| RO["Roll into a successor vault<br/>driver and keeper rolls<br/>proven on regtest; Signet<br/>roll a dated observation"]
    V -.->|"accounting only"| E["Engine + insurance + auto-roll<br/>EMULATION, one process"]
    E -.-> A["Oracle-bound AMM + router<br/>EMULATION: whole vaults,<br/>no pool, no live liquidity"]
    A -.-> F["Fungible SATX / omnibus / rollup<br/>mint-redeem / mainnet<br/>POST-v1.0 LIMIT, not built"]
    classDef proven fill:#14532d,color:#ffffff
    classDef emu fill:#713f12,color:#ffffff
    classDef limit fill:#3f3f46,color:#ffffff
    class V,O1,S,R proven
    class O2,E,A emu
    class F limit
```

1. **One vault shape, USD/EUR/BRL in v1.0.** For a face `M` at BTC price
   `P0`, you and a hedge provider each lock `M / P0` BTC in a Taproot 2-of-2
   DLC. Inside the CET range [0.5x, 2.0x] of `P0`, settlement pays you
   `M` worth of BTC at the attested price, before fees and up to CET-grid
   and satoshi rounding; the provider takes the rest, which is a 2x long
   BTC exposure. **Below 0.5x there is not enough BTC in the vault to pay
   face** — the shortfall is real, the insurance fund is finite (a 5% fund
   covers a 2x gap only to about −51.5%, not −52.5%, because the
   BTC-denominated fund falls with the gap), and beyond it the design states a
   pro-rata haircut **in the ledger model**. Out of band, the per-vault
   L1 tail now exists (DECISIONS 37, 2026-12-17): two more announced
   outcomes, **303 CETs a tier** — below the floor the whole vault to
   the user, above the cap the cap split — regtest-confirmed on the
   single-oracle path (19/19), in both threshold tiers (49/49). Cohort
   vaults sign the whole table, **5,501 buckets a tier** (DECISIONS
   38), cohort tails spent in regtest, 47/47 — four tail/boundary
   buckets, one process held the operators, mocktime.
   The refund is again the exit for oracle silence only; what no tail
   creates is collateral, and the fund exists on L1 only inside a closed
   insured cohort epoch (DECISIONS 43; between uninsured strangers a
   carrier is proved impossible). No
   sentence in this repo should be read as "you always get face back".
2. **Rolls.** Every 7 days, or early at ±30%, the vault is meant to roll
   into a successor at the new price. Roll shapes and exact top-up /
   withdrawal arithmetic are built and tested, and both the
   driver-level regtest roll (A8) and the on-chain keeper roll
   (A13) are closed on regtest; fee-market
   survival (plain CPFP builder, mandatory cap, regtest congestion
   rehearsal) is closed, with no live auto-bump driver. A roll needs
   co-signatures. **Per path, precisely (C8 adversarial finding):**
   on the single-oracle path, refusal or timeout settles the attested
   CET alone; on the threshold and cohort paths the tier CETs carry
   `lock_time = maturity` (stress) or +3,600 s (normal), so an early
   ±30% roll is **cooperative only**. Unilateral early *settlement*
   (DECISIONS 41) is built at the oracle/transaction layers and
   regtest-proved on the threshold path (11/11) and since wired
   (DECISIONS 44: sessions/encoding, keeper, padding, cohort checkpoint
   spent 15/15), with per-operator transport built in local emulation
   (DECISIONS 46) and grid v2 early settlement spent 12/12 (47); DKG
   batches, a fallback proposer and the executed successor are not.
3. **Oracle, minimized but not eliminated.** A fiat price is external data,
   so SFD is trust-minimized, never "100% trustless". Today: one oracle on
   Signet; threshold FROST shares proven on regtest in one process, the
   signed v2 round consumed by the engine and signed over loopback
   transport, oracle liveness under partition/drop/crash measured in
   emulation (DECISIONS 31). Seven independent operators, a
   real network and commercial intraday FX are post-v1.0 limits.
4. **Market layer is emulation.** The engine, oracle-bound hybrid AMM
   (0.05% swap fee in the model), router, insurance, cap ladder and
   bilateral forwards run as ledger numbers in one process. They test
   accounting and incentives under stated assumptions; they are not a DEX
   anyone can trade on, and mint/redeem backstop quotes exclude live
   liquidity that does not exist.

### What cycles 2-3 added (2026-12-17, DECISIONS 39, 42-49; gates then open, closed 2026-12-18 in section 53)

- Grid v2, geometric and versioned (v1 bit for bit, still default;
  worst 23.2/30.0 bp against v1 50.4/83.0), both v2 settlements
  regtest-spent 12/12.
- Tails routed honestly: 302 flat at the cap; the advertised 301
  mint route counted and refused, the **exit-only** route built,
  its zero-shortfall mint leg removed 2026-12-18 after the final
  adversarial pass (M5) showed the band re-levering 99.9% of face.
  The ledger boundary keeps a measured **28,614-sat** cliff at a
  week, growing with lineage age; on L1 gross it is flat.
- Early settlement wired, per-operator transport in local
  emulation; the closed insured cohort epoch fund (regtest 24/24)
  with the Rust v2 fee output (18/18; dust at WP5 scale), beside
  the proof that a global cap, a compulsory fee and any carrier
  between uninsured strangers are impossible in Bitcoin today.
  **Base cover is maturity-only: an early exit forfeits it**,
  unless the epoch also bought the opt-in parametric early
  tranche (DECISIONS 51; basis risk printed, not smoothed).
- Final adversarial answered the same day (2026-12-18, DECISIONS
  50-52): the board verifies pinned announcements before any slot
  and the transport clock has a ceiling; ghost members, the
  dissolution race, the missing remainder dissolution, the dust
  hole, the curve band, the any-P2TR fund and unpriced risk are
  bound or priced; the routed mint leg is gone without exception.
  All seven reproduced-defect markers retired.
- The closing council sat (2026-12-18, DECISIONS 53) on the complete
  evidence: suites whole at the final head (Rust 165, prototype 1,265,
  oracle 538, root 113, zero skips), regtest matrix and affected
  rehearsals green, hidden clients graded 7.0/7.8/7.0 before the
  fixes. C8 closes; C7 closes **conditional on the first hosted push
  run of `ci.yml`/`regtest.yml` being green** -- and that first push
  (2026-12-18) was unrunnable, a workflow-file defect with zero jobs
  run, so by section 53's own words C7 reopened automatically at
  36/37; the workflows were corrected with no coverage change and
  the corrected push (`17d4fe4`) was green in both workflows, so C7
  is closed again and the condition is met, not waived. Named limits that remain, none a
  slice: DKG batches/fallback proposer, the chunked fund-setup
  protocol, the roll transaction's v2 fee output (rollover and
  insurance mutually exclusive in the driver; both motors must not run
  on one vault), the ledger cliff and first-come draw, `tx.rs`, the
  signed-format name residue (`GATES_C7_C8.md`). **37/37 = 100%, hosted-CI condition met,
  beside 40.8%**, design, motor and
  simulations, NOT a product.
- The dispatch-only workflows were then dispatched and measured
  (2026-12-18, head `c642cb9`, design 0.11.1;
  `docs/ci-and-verification.md` section 3): regtest 15/15 plus the
  fund 24/24 hosted (whole 3,071-bucket table, 96 s of job wall),
  and 14/18 full property grids green, every grid in seconds. Four
  reds: three stale scripts that predated decisions nobody had
  re-run them against, and one real minor defect (WP5 `complete()`
  leaking a `KeyError` on a partial recording), all fixed -- the
  defect falsified no counted claim, so 37/37 stands beside 40.8%,
  NOT a product. Both workflows now run on push, because a
  dispatch-only grid does not follow a decision if nobody dispatches
  it; prototype 1,266 tests by collection. The four corrected grids
  are green locally; their hosted re-run is the next push run.


## Worked example — run from the code

USD vault, face **US$ 10,000**, `P0` = US$ 90,000/BTC (illustrative, not a
quote). Numbers produced 2026-12-17 by `prototype/lifecycle.py`
(`collateral_sats`, `cet_for_price`, `settle_sats`); fees from
`spec/params.json`. Each side locks **11,111,111 sats** (0.11111111 BTC);
total 22,222,222 sats. The 0.10% mint fee on the user side is 11,111 sats;
L1 miner fees, funding/stability and spread are **not** in this table.

| BTC at settlement | You receive | Provider receives | Reading |
|---|---|---|---|
| US$ 45,000 (−50%, floor) | 22,222,222 sats | 0 | Face, exactly at the floor |
| US$ 63,000 (−30%) | 15,873,016 sats | 6,349,206 sats | Face; early-roll trigger |
| US$ 81,000 (−10%) | 12,345,679 sats | 9,876,543 sats | Face, before fees |
| US$ 90,000 (unchanged) | 11,111,111 sats | 11,111,111 sats | Both whole |
| US$ 99,000 (+10%) | 10,101,010 sats | 12,121,212 sats | Face; provider gains 2x the move |
| US$ 180,000 (+100%, cap) | 5,555,556 sats | 16,666,666 sats | Face at the top of the grid |
| US$ 36,000 (−60%, gap, per-vault tail 301) | 22,222,222 sats = **US$ 8,000 (80% of face, before fund/fees)** | 0 | Whole vault to the user, built 2026-12-17 (DECISIONS 37); before that day the refund paid US$ 4,000 (40%) — see below |

**The tail: a critical cliff found, then built (2026-12-17).** The C8
adversarial pass reproduced, from the code, that no tail CET existed
in any path: at −50.0% the floor CET paid 100% of face, at **−50.1%
there was no CET** and the timelocked refund paid **49.9% of face** —
a cliff of about 50 points for a 0.1% print, a direct bribe incentive
at the floor; at −60% the L1 result was **US$ 4,000 (40%)**, not the
US$ 8,000 an earlier edition of this table printed from the intended
model, and at +100.1% the refund handed the user BTC worth 200.1% of
face. That historical cliff is the reason the tails exist, and it
stays on this page so the correction is auditable.

What was then built, precisely. **Per vault (DECISIONS 37): 303 CETs a
tier** — step 301 below the floor pays the whole vault to the user
(−60%: 22,222,222 sats = US$ 8,000 = 80% of face, before fund and
fees; −50.1%: 99.80%), step 302 above the cap pays exactly the cap
split. Both tails are **regtest-confirmed on the single-oracle path**
(19/19 checks; on the US$ 100 prototype vault, 301 confirmed as a
single 222,022-sat output after the 200-sat fee, 302 as 55,556 /
166,466, and consensus itself refused the floor/cap secret on the
tail); both threshold tiers since spent both tails on regtest,
**49/49**, actual DKG shares. **Cohort (DECISIONS 38): full enumeration, 5,501 buckets a
tier**, the same clamp, regression-proved in emulation and cohort
tails spent in regtest, 47/47 (lower, upper, both floor boundaries,
full tables; only those buckets, USD, chosen buckets, mocktime). A tail is a capped split, not the peg: below the floor the
vault is worth less than face, the insurance obligation is real and
**the fund has an L1 carrier only inside a closed insured cohort epoch**
(DECISIONS 43, regtest 24/24; between uninsured bilateral strangers one
is proved impossible, as are a global cap and a compulsory fee), and an
early ±30% roll stays cooperative (early settlement and its transport built in
emulation; no independent operators). C8 therefore stays open by name (`GATES_C7_C8.md`);
relabelling its remainders post-v1.0 to close 100% would be a false
100%.

Collateral, not a promise, is what pays — past the band, the whole
vault, which is still worth less than face below the floor. The 1.5x
class and the fund shrink the hole in simulation (DECISIONS.md
section 21); neither has met a real gap, and outside an insured epoch the fund is
ledger numbers only -- one epoch of premiums is 0.078% of a -55%
shortfall, and accumulation is years.

Forwards, corrected: the whitepaper's € 100,000 example at EUR/BRL 5.832
has a strike value of R$ 583,200 **inside its collateral band**. It is a
capped, collateralised forward, not R$ 583,200 "guaranteed": beyond the
band the payoff caps, collateral is BTC-backed (wrong-way risk), and
`simulate.py` printing the strike arithmetic proves arithmetic, not
payment. See DECISIONS.md section 22.

## Full-vision weights, reproducible

Published 2026-12-17 because the inherited "~39%" had no derivation in the
repo. Method, fixed before scoring: phase weights are a declared judgement
of scope and risk (spec smallest; threshold/rollup build and the
audit/mainnet and evidence-scaling phases heaviest) — judgement, not
measurement. Deliverables are the roadmap's own bullets. Closed = 1,
partial = 0.5 (substantial code or evidence, criterion unmet), open = 0.
Changing a weight requires a dated decision; weights are never adjusted to
match an old number.

| Phase | Weight | Completion criterion | Deliverables scored | Earned |
|---|---|---|---|---|
| 0 — Spec + simulation | 10 | Paper, simulation and independent check in the tree | docs EN/PT-BR 1 · `simulate.py` 1 · independent currency-math check 1 = 3/3 | 10.00 |
| 1 — DLC prototype on Signet | 15 | USD/EUR single-oracle vaults, manual roll, every §3.3/§4.2 row reproduced on Signet | Signet vaults settled 1 · payout/cross arithmetic 1 · manual roll on Signet 0.5 · every row on Signet 0.5 = 3/4 | 11.25 |
| 2 — Threshold oracle + rollup testnet | 25 | 5-of-7 oracle, auto-roll, rollup mint/redeem, first pool, public testnet/bounty, SATBRL | threshold 0.5 · auto-roll 0.5 · rollup testnet 0 · AMM pool 0.5 · public testnet/bounty 0 · SATBRL 0.5 = 2/6 | 8.33 |
| 3 — Audit + guarded mainnet | 20 | 2 independent audits, formal verification, immutable cap, real limited operation | audits 0 · formal verification 0.5 (property grids, not a proof) · cap 0.5 (code, not immutable) · mainnet/users 0 = 1/4 | 5.00 |
| 4 — Scale only on evidence | 20 | 6+6 clean months, caps US$ 1M then US$ 10M, forwards after spot is proven | US$ 1M cap 0 · US$ 10M cap 0 · draw pause/post-mortem 0.5 · forwards 0.5 (emulation) = 1/4 | 5.00 |
| 5 — Long tail | 10 | Later currencies designed, prototyped, oracle-reviewed, launched under cap ladders, second audit | designs 0.5 (9 later currencies on paper; ZAR/KRW/INR not) · prototypes/reviews 0 · launches 0 · second audit 0 = 0.5/4 | 1.25 |
| **Total** | **100** | | 10.00 + 11.25 + 8.33 + 5.00 + 5.00 + 1.25 | **40.8%** |

The honest 40.8% differs from the inherited ~39% by about 1.8 points.
That difference is bookkeeping — explicit half-credit for partial
deliverables — not new work done on the day the table was published, and
the coarse 0.5 is the table's known imprecision. v1.0 is stricter (partial
= 0), which is why the ruler, not this table, governs the work.

## Why bother

Foreign exchange moves about US$ 9.6 trillion per day (BIS Triennial
Survey, April 2025) and still closes on weekends, prices by size, and
settles through correspondent banks. A bitcoin-collateralised vault whose
math is currency-agnostic is a credible laboratory for 24/7, self-custodied
fiat exposure and direct crosses. Whether it can become a market depends
on the unproven parts above: hedge-provider economics under stress, oracle
independence, fungibility without losing the exit, and audits. Swapping
on-chain would not remove tax or reporting duties where you live; this is
not tax advice.

## Run it

```bash
python3 simulate.py                 # whitepaper arithmetic, offline
python3 scripts/check_docs_sync.py  # docs/params parity checks
python3 -m unittest discover -s tests  # root checks only; the full suite is far larger (runbook section 6)
```

The full suite (Rust, prototype, oracle, and the WP5 binary gate
that must not skip silently) is `prototype/runbook.md` section 6,
in that order.

`simulate.py` verifies stated arithmetic on illustrative rates. It makes no
network calls, touches no funds, and proves no peg, liquidity or solvency.

## Repository

| File | What it is |
|---|---|
| [V1_RULER.md](V1_RULER.md) / [V1_RULER.pt-BR.md](V1_RULER.pt-BR.md) | Closed v1.0 denominator: 37 slices, evidence, honest limits |
| [WHITEPAPER.md](WHITEPAPER.md) / [WHITEPAPER.pt-BR.md](WHITEPAPER.pt-BR.md) | Full design, including later-currency sections |
| [MANIFESTO.md](MANIFESTO.md) / [MANIFESTO.pt-BR.md](MANIFESTO.pt-BR.md) | Why this exists, plain language |
| [ROADMAP.md](ROADMAP.md) | Phases 0–5 and hard gates |
| [DECISIONS.md](DECISIONS.md) | Decision record (numbered sections; count grows, so none is pinned here) |
| [ADVERSARIAL_AUDIT_2026-12-17.md](ADVERSARIAL_AUDIT_2026-12-17.md) | Public error catalogue from the external adversarial audit |
| [ARCHITECTURE.md](ARCHITECTURE.md) · [RISKS.md](RISKS.md) · [SECURITY.md](SECURITY.md) | Architecture, risks, reporting |
| [PHASE1_PLAN.md](PHASE1_PLAN.md) / [PHASE1_PLAN.pt-BR.md](PHASE1_PLAN.pt-BR.md) | Signet prototype record |
| [spec/params.json](spec/params.json) | Single source of truth for decided parameters (sections 1–20) |
| [prototype/](prototype/) | Rust vault crate, oracle, lifecycle, emulated engine/AMM/router/forwards, tests |
| [scripts/](scripts/) | Docs-sync, property verifiers, stress ABM |
| [simulate.py](simulate.py) | Whitepaper arithmetic |
| [LICENSE](LICENSE) · [CONTRIBUTING.md](CONTRIBUTING.md) | MIT; how to contribute |

## Disclaimer

A design and laboratory, not an investment offer and not financial, legal
or tax advice. No SATX token exists. Nothing here is audited independently,
deployed to mainnet, or a promise that simulated numbers hold in
production. Mainnet or real money would require the owner's new express
decision and the roadmap gates. Never send funds to any address claiming
to be SATX.
