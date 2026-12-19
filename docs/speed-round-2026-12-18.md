# Speed round — 2026-12-18 (design 0.11.2)

Response speed is quality (the author's standing rule, 2026-12-18):
every round measures the real main paths and the hostile cost where
third-party files or data enter. This is the first such measurement
of SFD. State unchanged: **37/37 v1.0 slices = 100% of the
design/motor/simulations, beside 40.8% of the full Phases 0-5
vision. NOT a product** — adoption zero, no live liquidity, real
stability/peg unproven, mainnet only on the author's new express
decision. No slice moved; the defects below falsified no counted
claim.

**Conditions, honestly:** a loaded shared machine (load 1-11 during
the fronts), so every time here is a noisy ceiling, not a clean
benchmark. Rust and regtest paths were not measured this round.

## Main paths (manual surface, all exit 0)

| Path | Measured |
|---|---|
| CLI command (import-dominated) | ~0.6-1.4 s each |
| `simulate.py`, complete | 0.8 s |
| `Engine.open_vault` + mint | 149.8 ms/op |
| CET grid, 303 outcomes | 5.88-12.06 ms |
| `cet_for_price` | 0.050 ms/op |
| `verify_payout` | 7.91 s / 243,106 checks |
| `verify_cap_ladder` | >120 s local timeout, no progress or expected time declared (queue, below) |

No ReDoS and no exponential path was found; the network surface is
well capped (frame/body/deadline limits already in place).

## Defects found and fixed in 0.11.2

1. **Deep JSON nesting leaked `RecursionError` (class).**
   `chainview.py` already refused it; the fix had not propagated.
   A 60,001-byte frame nested 10,000 deep fits inside `MAX_FRAME`
   and killed the socket thread without a log; quarantine parsers
   crashed instead of quarantining. Reproduced before fixing on
   `socket_carrier.decode_body`, `dkg_transport._parse_payload`,
   `tier_operator._parse_payload`, `lifecycle.strict_json_loads`,
   `oracle.strict_json_loads` and `ptax_feed._strict_decimal_loads`
   (all leaked `RecursionError`). Now every JSON boundary with a
   refusal contract refuses or quarantines it by that contract:
   the six above plus `dlc._strict_json_loads`, the early-transport
   board file / judged entry / received envelope, the operator
   state file (header, snapshot, `read_header`), and WP5 state,
   announcement and candidates files (one fail-closed
   `_json_loads`). Own MAC-checked snapshot internals and the
   operator config entry point, which have no refusal contract
   (broken JSON already surfaces raw there), were deliberately not
   wrapped, so no internal bug is masked. Regression tests pin
   the boundaries directly except the received-envelope and
   state-load arms, which are the identical pattern by inspection.
2. **Quadratic mint audit.** `mint_record_mismatches` tested
   `rolled_from in (None, *seen)`, building a tuple of every seen
   id per mint. The expression alone, measured: 5,000 ids 4.53 s
   old vs 0.0036 s new; 20,000 ids **108.6 s vs 0.017 s**. Now a
   set lookup; `seen` holds only strings, so a non-string
   `rolled_from` (list/dict included — unhashable) mismatches
   exactly as the tuple test did, pinned by regression.
3. **`cli._short` sanitized before truncating** (5 MB echo
   ~1,252 ms). The sanitize map is character-for-character and
   length-preserving, so truncating first is byte-identical;
   equivalence is pinned against the old implementation in the
   test, control characters and edge limits included.

## Honest limits and named queue (not fixed here, on purpose)

- **Local files have no size ceiling, and the ledger parses
  everything before verifying** (`lifecycle.py` load): 50,000
  lines took 2.5 s even with the chain broken at entry 0. No
  declared cap is not "fast", it is unbounded. No cap was bolted
  on this round: a wrong ceiling breaks a legitimate long ledger,
  so the ceiling/streaming design is a named maintenance queue
  item, trigger = any real ledger or operator file approaching
  the measured pain, or the next round with no higher queue.
- **`Ledger.append` is O(n) per append** (reload/verify shape):
  known scale limit of the laboratory ledger, same queue item.
- **`verify_cap_ladder` declares no expected time and prints no
  progress** (>120 s local timeout on a loaded machine; the
  hosted properties grid measured 14.3 s for 1,613,004 checks on
  2026-12-18, so local wall time here is load, not proof of a
  defect). Cheap queue item: declare the expected time/progress
  in the script without touching its checks.

Speed was not bought by cutting any test, check or refusal: every
fix keeps the same outputs and rejections, with the equivalence or
outcome pinned by regression.

## Amendment, 2026-12-18 (design 0.11.3): the named queue, worked

The queue above was the next round's work, same day. State still
unchanged: 37/37 = 100% of the design/motor/simulations, beside
40.8% of the full vision, NOT a product -- adoption zero, no live
liquidity, real stability/peg unproven. The 0.11.2 head `ebe9502`
passed all three hosted workflows (CI 50358861873, Properties
50358861869, Regtest 50358861774), claimed for that head only.

Closed:

- **Ledger load streams and fails fast.** Binary lines decoded,
  parsed and chain-verified one at a time; the first defect in file
  order is the one reported (precedence changes on purpose, every
  refusal/message unchanged when its defect is first). Measured:
  50,000 lines broken at entry 0, 0.886-0.918 s CPU before to
  0.000 s; 50,000 valid lines equal at about 1.84-1.88 s CPU either
  way (no regression, no gain claimed). `MAX_LEDGER_LINE_BYTES =
  131072` per line -- about 127x the largest writer line measured
  (1,033 bytes, a roll; pin 237, mint up to 970, settle 789) -- and
  deliberately no total ceiling. A 50 MB single line refuses in
  0.001 s without being held in full; `append` refuses an over-cap
  line, so load and write agree. Deterministic fail-fast
  regressions, +7 tests.
- **`verify_cap_ladder` declares expected scale/time and prints
  progress** (1,613,004 checks, 14.3 s hosted 2026-12-18, dated;
  stderr only, stdout/exit unchanged; A/B reduced run identical,
  49,901 checks, 0 failures; +4 tests).

Still honest limits, not defects bolted over:

- `Ledger.append` stays O(n) per append on purpose: the verified
  re-read catches a stale instance, an on-disk tamper and a mutated
  in-memory list in one comparison; a cached hash would catch only
  the first two. Entries stay in memory O(n). The laboratory
  ledger's declared scale limit.
- A file with no newline past the ceiling (CR-only over 128 KiB) is
  now one overlong physical line; a hand-tampered over-cap entry
  refuses at load instead of parsing.

Remaining queue: progress for `verify_autoroll` (slowest hosted
grid, 23.8 s) and the other silent `verify_*` scripts; measured
size shapes before any ceiling on the other local files. WP6 Signet
2026-12-22 remains a dated observation, unchanged.
