# Translation policy — what gets a Portuguese pair, and what must not

2026-12-17 · Gate C7, large-translations remainder · For the closing
council to judge; this record proposes, it does not decide. Design,
motor and simulations, NOT a product.

## The rule proposed

**English governs in any conflict, everywhere.** A Portuguese text is
a reading copy. Where the two disagree on a number, a scope or a
refusal, the English is right and the Portuguese is a defect to fix,
never an alternative reading. Every Portuguese pair should say so or
inherit it from here.

Documents then fall in three classes, and the class — not the length —
decides:

1. **Living reader documents get full pairs, updated in the same
   commit as the English.** README, whitepaper, architecture, manual,
   manifesto, risks, security, contributing, ruler, gates, changelog,
   phase plan, and now `ROADMAP.pt-BR.md` (full, faithful, numeric
   tokens machine-compared against the English at `29e147c`; company
   names still present in the English long-tail sections are generic
   in the Portuguese, per the author's convention, which is the one
   declared departure from word-for-word). A pair updated "later" is a
   stale document with a fresh date; same-commit is the whole point.
2. **The normative decision record gets an index, not a translation**
   (`DECISIONS.pt-BR.md`). 4,041 lines that change every cycle: a
   hurried full translation is a second source of truth that drifts
   silently, and a two-line summary per decision is where scope is
   lost. The index carries titles and line numbers only, so it cannot
   drift into a wrong parameter. A full translation becomes safe only
   with an owner, mechanical parity checks (section numbers and
   numeric tokens, as docs-sync already does for the whitepaper), and
   same-commit updates — a governance commitment, not typing.
3. **Dated records stay English.** The adversarial audit and review,
   regtest records with verbatim output, council records, sweeps and
   CI records of a named day. Reasons, in order of weight: (a) they are
   evidence — verbatim output translated is output falsified, and a
   translated audit invites citing the copy against the original;
   (b) they are superseded on purpose — their value is what was true
   that day, and the living documents already carry what survived, in
   both languages; (c) cost against benefit — each is 70–700 lines
   whose Portuguese reader is served by the living pair that cites it.
   Courtesy translations are allowed, never required, and must be
   labelled a courtesy copy of a dated record, English governing.

## What this leaves, exactly

English-only after this round: `DECISIONS.md` body (index above), the
two dated adversarial documents, and this cycle's dated records
(threshold-tail regtest, early-settlement council, sweeps, CI and
verification, A15 record). Under the proposed rule none of those is a
C7 defect; under a "translate everything" rule they are about 5,900
lines, of which the decision record is the only part that is dangerous
rather than merely long. The council should pick the rule knowing that
price, and should not let a gate close on a translation nobody will
maintain.

One honest cost of the proposed rule: a Portuguese-only reader cannot
audit the decisions or the audits. The index and the living pairs tell
that reader what was decided and where; they do not let them check it.
That is a real access limit, declared, not solved by pretending a
summary is the record.
