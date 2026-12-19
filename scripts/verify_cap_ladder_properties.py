#!/usr/bin/env python3
"""Exhaustive property verification of the SFD cap ladder.

Phase 3 preparation (ROADMAP.md: formal verification), fifth
part, done locally ahead of that phase and mirroring
scripts/verify_payout_properties.py,
scripts/verify_amm_properties.py,
scripts/verify_insurance_properties.py and
scripts/verify_forwards_properties.py. This is property
verification over broad deterministic grids and exhaustive
short event sequences -- it is NOT a formal proof and NOT an
independent audit; both Phase 3 audits, the immutable
mainnet cap and any mainnet step remain future and
owner-gated.

The oracle is the specification, not the implementation:

- ROADMAP.md Phase 3: supply cap US$ 100,000 equivalent per
  currency. Phase 4: per currency, 6 months with no
  insurance-fund draw and no depeg >1% for >1 hour raises
  the cap to US$ 1,000,000, another 6 clean months raises
  it to US$ 10,000,000; any insurance draw pauses scaling
  for that currency until a public post-mortem.
- prototype/cap_ladder.py header (the module's documented
  design, labelled choices where the roadmap is silent):
  caps in USD-equivalent cents; "6 months" operationalised
  as half a 365-day year (182.5 days = 15,768,000 s); a
  depeg disqualifies only when magnitude >100 bps AND
  duration >3600 s (exactly 100 or exactly 3600 does not),
  a non-disqualifying depeg is journaled with the clock
  unchanged; a draw pauses scaling and resets the clean
  clock, only a post-mortem clears the pause and the clock
  restarts at the post-mortem; advance promotes exactly
  one tier per call even if two clean periods elapsed and
  resets the clock to the promotion time; unmet advance
  conditions refuse whole and journal nothing; no demotion
  is specified, so the cap never decreases; event times
  are monotonic per currency; malformed input (bool is not
  an int anywhere) refuses whole and journals nothing; the
  hash-chained journal's replay recomputes every derived
  field, so a forged tier, clock or pause flag fails to
  load even with the hash chain recomputed; check_mint is
  pure and never permits supply + mint above the tier cap.

Every check is a spec-level relation between the observed
state before an event, the event, and the observed state
after it (or the refusal and its spec justification, with
atomicity). No transition function is reimplemented as its
own oracle: expected caps, the clean period and the depeg
thresholds enter as hand-written specification literals,
and a refusal is accepted only when a spec condition for
it actually held in the observed pre-state.

Honest scope: caller assertions are not verified -- there
is no oracle authentication, no proof a draw or depeg
really happened, the existence or quality of a public
post-mortem is not checked, and USD-equivalent conversion
of supply is the caller's problem (check_mint invents no
price). The hash chain detects tampering with a presented
journal copy; it does not anchor one against an external
copy, and a truncated prefix journal replays as the
earlier state (measured below, not asserted away).

Expected scale and time: the full grid measured 1,613,004
checks in 14.3 s on the hosted properties runner on
2026-12-18 (head c642cb9, run 50314480850; see
.github/workflows/properties.yml). That is a dated
measurement, not a promise: a loaded local machine timed
this script out past 120 s the same day, with nothing
printed to say whether it was working or stuck
(docs/speed-round-2026-12-18.md). So a direct run now
declares that expectation up front and prints stage and
sequence progress with elapsed time -- on stderr only, in
the bracketed style of scripts/verify.py. Stdout stays
exactly the result report it always was, FAIL lines stay
on stderr as before, and no check, grid, constant or exit
code changes. Importing run_all() (the reduced-grid unit
tests) prints nothing unless a progress callback is passed.

Usage: python3 scripts/verify_cap_ladder_properties.py
Exit 0 iff every property holds; nonzero with a counterexample
otherwise. Standard library only, deterministic.
"""

import copy
import hashlib
import itertools
import json
import sys
import time
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "prototype"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "prototype" / "oracle"))

import cap_ladder  # noqa: E402
import lifecycle  # noqa: E402
from cap_ladder import CapLadder, CapLadderError  # noqa: E402

# Specification literals, by hand from ROADMAP.md Phases 3-4
# and the module header's labelled choices.
SPEC_CAPS_CENTS = (10_000_000, 100_000_000, 1_000_000_000)
SPEC_PERIOD = 15_768_000          # 182.5 days, half a 365-day year
SPEC_CURRENCIES = ("BRL", "EUR", "USD")
GENESIS = 1_000_000


class Results:
    """Per-property check counts, worst measured values, failures.

    Refusals are counted separately (self.refusals) and never
    counted as passes of a property; only the atomicity and
    spec justification of a refusal are checks."""

    def __init__(self):
        self.counts = {}
        self.worst = {}       # name -> (Fraction, description), max |.|
        self.worst_max = {}   # name -> (Fraction, description), signed max
        self.worst_min = {}   # name -> (Fraction, description), signed min
        self.refusals = {}    # kind -> count
        self.failures = []    # (property, counterexample text)

    def check(self, name, ok, counterexample=""):
        self.counts[name] = self.counts.get(name, 0) + 1
        if not ok and len(self.failures) < 20:
            self.failures.append((name, counterexample))
        return ok

    def measure(self, name, value, description):
        value = abs(Fraction(value))
        if name not in self.worst or value > self.worst[name][0]:
            self.worst[name] = (value, description)

    def measure_max(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_max or value > self.worst_max[name][0]:
            self.worst_max[name] = (value, description)

    def measure_min(self, name, value, description):
        value = Fraction(value)
        if name not in self.worst_min or value < self.worst_min[name][0]:
            self.worst_min[name] = (value, description)

    def refuse(self, kind):
        self.refusals[kind] = self.refusals.get(kind, 0) + 1


def snapshot(ladder):
    """All observable state: journal plus per-currency reports."""
    return (ladder.journal,
            {c: (ladder.tier(c), ladder.cap_usd_cents(c),
                 ladder.clean_since(c), ladder.scaling_paused(c),
                 ladder.next_advance_at(c))
             for c in SPEC_CURRENCIES})


def check_state_invariants(r, ladder, where):
    """Invariants that must hold in every reachable state."""
    for currency in SPEC_CURRENCIES:
        tier = ladder.tier(currency)
        cap = ladder.cap_usd_cents(currency)
        clean = ladder.clean_since(currency)
        paused = ladder.scaling_paused(currency)
        nxt = ladder.next_advance_at(currency)
        r.check("state_tier_and_cap",
                0 <= tier <= 2 and cap == SPEC_CAPS_CENTS[tier],
                f"{where} {currency} tier={tier} cap={cap}")
        r.check("state_next_advance",
                nxt is None if (paused or tier == 2)
                else nxt == clean + SPEC_PERIOD,
                f"{where} {currency} paused={paused} tier={tier} "
                f"clean={clean} next={nxt}")
        # check_mint at the exact boundary of the current cap,
        # in every state (paused included: the pause is on
        # scaling, and the cap still binds minting).
        r.check("state_mint_boundary",
                ladder.check_mint(currency, 0, cap, fund_usd_cents=cap // 40) == (not paused)
                and not ladder.check_mint(currency, 0, cap + 1, fund_usd_cents=cap // 40)
                and not ladder.check_mint(currency, cap, 1, fund_usd_cents=cap // 40),
                f"{where} {currency} cap={cap}")


def attempt(r, ladder, kind, currency, now, *extra):
    """Apply one event, checking the spec transition relation
    between observed pre- and post-state, or the refusal's
    spec justification plus atomicity. Returns True iff the
    event was accepted. This is the shared relational oracle
    for the grids and the exhaustive sequences; it predicts
    no state, it judges the observed one against the spec."""
    before_journal, before = snapshot(ladder)
    pre_tier, pre_cap, pre_clean, pre_paused, _ = before[currency]
    call = {"draw": ladder.record_draw,
            "post_mortem": ladder.record_post_mortem,
            "advance": lambda c, n: ladder.advance(
                c, n, fund_usd_cents=0, supply_usd_cents=0),
            "depeg": ladder.record_depeg}[kind]
    args = (currency, *extra, now) if kind == "depeg" \
        else (currency, now)
    where = f"{kind} {currency} now={now} extra={extra}"
    try:
        entry = call(*args)
    except CapLadderError:
        r.refuse(f"{kind}_refused")
        # Atomicity: journal and every currency unchanged.
        r.check("refusal_atomicity",
                snapshot(ladder) == (before_journal, before),
                f"{where} refused but state changed")
        # Justification: a spec condition for refusal held.
        if kind == "advance":
            justified = pre_paused or pre_tier == 2 \
                or now - pre_clean < SPEC_PERIOD
        elif kind == "post_mortem":
            justified = not pre_paused
        else:
            justified = False   # draw/depeg: valid input, monotonic
        r.check("refusal_justified", justified,
                f"{where} refused with tier={pre_tier} "
                f"clean={pre_clean} paused={pre_paused}")
        return False
    after_journal, after = snapshot(ladder)
    tier, cap, clean, paused, _ = after[currency]
    # Exactly one journal entry appended, naming this event.
    r.check("event_journaled_once",
            len(after_journal) == len(before_journal) + 1
            and after_journal[:-1] == before_journal
            and entry == after_journal[-1]
            and entry["kind"] == kind
            and entry["currency"] == currency
            and entry["now"] == now,
            f"{where} journal {len(before_journal)}->"
            f"{len(after_journal)}")
    # The cap never decreases, whatever the event.
    r.check("cap_never_decreases",
            tier >= pre_tier and cap >= pre_cap,
            f"{where} tier {pre_tier}->{tier} cap {pre_cap}->{cap}")
    # Isolation: other currencies' observable state unchanged.
    r.check("currency_isolation",
            all(after[c] == before[c]
                for c in SPEC_CURRENCIES if c != currency),
            f"{where} touched another currency")
    if kind == "advance":
        # Promotion only after a full clean period, unpaused,
        # below the top; exactly one tier; clock restarts now.
        r.check("advance_preconditions",
                not pre_paused and pre_tier < 2
                and now - pre_clean >= SPEC_PERIOD,
                f"{where} pre tier={pre_tier} clean={pre_clean} "
                f"paused={pre_paused}")
        r.check("advance_exactly_one_tier",
                tier == pre_tier + 1 and clean == now
                and not paused
                and entry["tier_before"] == pre_tier
                and entry["tier_after"] == tier
                and entry["cap_usd_cents_after"] == cap,
                f"{where} tier {pre_tier}->{tier} clean={clean}")
        r.measure_max("advance_discarded_clean_seconds",
                      now - (pre_clean + SPEC_PERIOD), where)
    elif kind == "draw":
        r.check("draw_pauses_and_resets",
                paused and clean == now and tier == pre_tier,
                f"{where} paused={paused} clean={clean} "
                f"tier {pre_tier}->{tier}")
    elif kind == "post_mortem":
        # Only a post-mortem clears a pause, and only a paused
        # currency accepts one; the clock restarts at it.
        r.check("post_mortem_clears_and_restarts",
                pre_paused and not paused and clean == now
                and tier == pre_tier,
                f"{where} paused {pre_paused}->{paused} "
                f"clean={clean}")
    elif kind == "depeg":
        magnitude, duration = extra
        disqualifying = magnitude > 100 and duration > 3_600
        r.check("depeg_disqualifying_rule",
                entry["disqualifying"] == disqualifying,
                f"{where} disqualifying={entry['disqualifying']}")
        events = [(e["now"], e["magnitude_bps"],
                   e["duration_seconds"])
                  for e in before_journal
                  if e["kind"] == "depeg"
                  and e["currency"] == currency]
        events.append((now, magnitude, duration))
        win = [e for e in events if now - 30*86400 < e[0] <= now]
        reset = disqualifying or sum(
            d for _, m, d in win if m > 50) > 4*3600 or sum(
            max(0, m-25)*d for _, m, d in win) > 3600*150
        r.check("depeg_clock_effect",
                clean == (now if reset else pre_clean)
                and tier == pre_tier and paused == pre_paused,
                f"{where} clean {pre_clean}->{clean} "
                f"paused {pre_paused}->{paused}")
    check_state_invariants(r, ladder, where)
    return True


def check_constants(r):
    r.check("constants",
            cap_ladder.CAP_TIERS_USD_CENTS == SPEC_CAPS_CENTS)
    r.check("constants",
            cap_ladder.CLEAN_PERIOD_SECONDS == SPEC_PERIOD)
    r.check("constants", cap_ladder.DEPEG_THRESHOLD_BPS == 100
            and cap_ladder.DEPEG_MAX_SECONDS == 3_600)
    r.check("constants",
            sorted(lifecycle.CURRENCIES) == list(SPEC_CURRENCIES))
    r.check("constants", cap_ladder.CAP_LADDER_VERSION == 1
            and cap_ladder.CAP_LADDER_KIND == "sfd_cap_ladder")


def check_genesis(r, reduced):
    geneses = [0, 1, GENESIS, 2**31, 10**12] if not reduced \
        else [0, GENESIS]
    for genesis in geneses:
        ladder = CapLadder(genesis)
        r.check("genesis_state",
                ladder.genesis_at == genesis
                and len(ladder.journal) == 1
                and ladder.journal[0]["kind"] == "genesis",
                f"genesis={genesis}")
        for currency in SPEC_CURRENCIES:
            r.check("genesis_state",
                    ladder.tier(currency) == 0
                    and ladder.cap_usd_cents(currency)
                    == SPEC_CAPS_CENTS[0]
                    and ladder.clean_since(currency) == genesis
                    and not ladder.scaling_paused(currency)
                    and ladder.next_advance_at(currency)
                    == genesis + SPEC_PERIOD,
                    f"genesis={genesis} {currency}")
        check_state_invariants(r, ladder, f"genesis={genesis}")


def check_advance_boundaries(r, reduced):
    """Promotion timing around the clean-period boundary, at
    both tier steps and at the top, for every currency."""
    offsets = [0, 1, SPEC_PERIOD // 2, SPEC_PERIOD - 2,
               SPEC_PERIOD - 1, SPEC_PERIOD, SPEC_PERIOD + 1,
               2 * SPEC_PERIOD - 1, 2 * SPEC_PERIOD,
               10 * SPEC_PERIOD]
    if reduced:
        offsets = [SPEC_PERIOD - 1, SPEC_PERIOD, 2 * SPEC_PERIOD]
    for currency in SPEC_CURRENCIES:
        for offset in offsets:
            ladder = CapLadder(GENESIS)
            accepted = attempt(r, ladder, "advance", currency,
                               GENESIS + offset)
            r.check("advance_boundary",
                    accepted == (offset >= SPEC_PERIOD)
                    and ladder.tier(currency)
                    == (1 if offset >= SPEC_PERIOD else 0),
                    f"{currency} offset={offset} "
                    f"accepted={accepted}")
        # Second step, from an on-time first promotion: the
        # clock restarted at promotion, so the second period
        # is measured from there, not from genesis.
        for offset in offsets:
            ladder = CapLadder(GENESIS)
            attempt(r, ladder, "advance", currency,
                    GENESIS + SPEC_PERIOD)
            accepted = attempt(
                r, ladder, "advance", currency,
                GENESIS + SPEC_PERIOD + offset)
            r.check("advance_boundary_second_tier",
                    accepted == (offset >= SPEC_PERIOD)
                    and ladder.tier(currency)
                    == (2 if offset >= SPEC_PERIOD else 1),
                    f"{currency} second offset={offset}")
        # Top tier: no advance at any later time, however long
        # the clean run; the cap stays at the roadmap's last.
        ladder = CapLadder(GENESIS)
        attempt(r, ladder, "advance", currency, GENESIS + SPEC_PERIOD)
        attempt(r, ladder, "advance", currency,
                GENESIS + 2 * SPEC_PERIOD)
        for extra in (0, 1, SPEC_PERIOD, 100 * SPEC_PERIOD):
            accepted = attempt(r, ladder, "advance", currency,
                               GENESIS + 2 * SPEC_PERIOD + extra)
            r.check("advance_top_tier_refuses",
                    not accepted and ladder.tier(currency) == 2
                    and ladder.cap_usd_cents(currency)
                    == SPEC_CAPS_CENTS[2],
                    f"{currency} top extra={extra}")
    # Minimum real time genesis -> top tier, measured by
    # walking the earliest successful advances; and the cost
    # of a late advance: clean time beyond one period is
    # discarded, not banked, so lateness delays the top tier
    # second-for-second.
    ladder = CapLadder(GENESIS)
    attempt(r, ladder, "advance", "USD", GENESIS + SPEC_PERIOD)
    attempt(r, ladder, "advance", "USD", GENESIS + 2 * SPEC_PERIOD)
    r.check("measured_min_time_to_top",
            ladder.tier("USD") == 2
            and 2 * SPEC_PERIOD == 31_536_000
            and Fraction(2 * SPEC_PERIOD, 86_400) == 365,
            "top tier at genesis + 2 periods = 365 days")
    r.measure_max("measured_min_time_to_top_seconds",
                  2 * SPEC_PERIOD, "two clean periods")
    for lateness in (0, 1, 86_400, SPEC_PERIOD, 9 * SPEC_PERIOD):
        ladder = CapLadder(GENESIS)
        attempt(r, ladder, "advance", "USD",
                GENESIS + SPEC_PERIOD + lateness)
        earliest_top = ladder.next_advance_at("USD")
        r.check("measured_late_advance_delay",
                earliest_top == GENESIS + 2 * SPEC_PERIOD + lateness,
                f"lateness={lateness} earliest_top={earliest_top}")
        r.measure_max("measured_late_advance_discarded_seconds",
                      lateness, f"lateness={lateness}")


def check_depeg_grid(r, reduced):
    """Magnitude x duration grid around both thresholds, from
    three starting states (fresh, promoted, draw-paused)."""
    magnitudes = [1, 50, 99, 100, 101, 102, 200, 10_000, 10**9]
    durations = [1, 3_599, 3_600, 3_601, 7_200, 86_400, 10**9]
    if reduced:
        magnitudes = [99, 100, 101, 10_000]
        durations = [3_599, 3_600, 3_601, 86_400]
    for state_name in ("fresh", "promoted", "paused"):
        for currency in SPEC_CURRENCIES:
            for magnitude in magnitudes:
                for duration in durations:
                    ladder = CapLadder(GENESIS)
                    now = GENESIS + 1_000
                    if state_name == "promoted":
                        attempt(r, ladder, "advance", currency,
                                GENESIS + SPEC_PERIOD)
                        now = GENESIS + SPEC_PERIOD + 1_000
                    elif state_name == "paused":
                        attempt(r, ladder, "draw", currency, now)
                        now += 1_000
                    accepted = attempt(r, ladder, "depeg", currency,
                                       now, magnitude, duration)
                    r.check("depeg_always_journaled", accepted,
                            f"{state_name} {currency} "
                            f"mag={magnitude} dur={duration}")
    # The exact boundaries, named: 100 bps never disqualifies
    # however long; 3600 s never disqualifies however large;
    # 101 bps for 3601 s does.
    for magnitude, duration, expected in (
            (100, 10**9, False), (10**9, 3_600, False),
            (100, 3_600, False), (101, 3_601, True)):
        ladder = CapLadder(GENESIS)
        entry = ladder.record_depeg("USD", magnitude, duration,
                                    GENESIS + 5)
        r.check("depeg_exact_boundaries",
                entry["disqualifying"] == expected
                and ladder.clean_since("USD")
                == (GENESIS + 5 if (expected or duration > 4*3600
                    or max(0, magnitude-25)*duration > 3600*150)
                    else GENESIS),
                f"mag={magnitude} dur={duration}")
    # Measured: repeated near-miss depegs never reset the
    # clock -- a year of daily 100 bps depegs lasting a day
    # each, and of daily 101 bps / exactly-3600 s depegs,
    # still promotes on schedule; one disqualifying depeg a
    # second before promotion costs a whole new period.
    for magnitude, duration in ((100, 86_400), (101, 3_600)):
        ladder = CapLadder(GENESIS)
        days = SPEC_PERIOD // 86_400     # 182 daily depegs
        for day in range(1, days + 1):
            ladder.record_depeg("USD", magnitude, duration,
                                GENESIS + day * 86_400)
        r.check("measured_near_miss_depegs_reset",
                ladder.clean_since("USD") == GENESIS + days*86_400
                and len(ladder.journal) == 1 + days,
                f"mag={magnitude} dur={duration} days={days}")
        attempt(r, ladder, "advance", "USD", GENESIS + SPEC_PERIOD)
        r.check("measured_near_miss_depegs_reset",
                ladder.tier("USD") == 0,
                f"mag={magnitude} dur={duration}")
        r.measure_max("measured_near_miss_depegs_journaled",
                      days, f"mag={magnitude} dur={duration}")
    ladder = CapLadder(GENESIS)
    attempt(r, ladder, "depeg", "USD", GENESIS + SPEC_PERIOD - 1,
            101, 3_601)
    r.check("measured_disqualifying_depeg_cost",
            ladder.next_advance_at("USD")
            == GENESIS + 2 * SPEC_PERIOD - 1,
            "depeg at period-1 pushes promotion a full period")
    r.measure_max("measured_disqualifying_depeg_delay_seconds",
                  SPEC_PERIOD - 1, "depeg 1 s before promotion")
    # The clock resets to the record time, not to record time
    # plus duration: a 30-day disqualifying depeg recorded at
    # t permits promotion at t + period (caller-asserted
    # times; the duration is evidence, not added).
    ladder = CapLadder(GENESIS)
    attempt(r, ladder, "depeg", "USD", GENESIS + 10, 500, 30 * 86_400)
    accepted = attempt(r, ladder, "advance", "USD",
                       GENESIS + 10 + SPEC_PERIOD)
    r.check("measured_depeg_duration_not_added_to_clock",
            accepted and ladder.tier("USD") == 1,
            "30-day depeg, promotion one period after record")


def check_draw_post_mortem(r, reduced):
    """Draw pause / post-mortem at every tier, including the
    top (pause binds scaling, never demotes, never lowers
    the mint cap) and repeated draws."""
    for tier in (0, 1, 2):
        for currency in SPEC_CURRENCIES:
            ladder = CapLadder(GENESIS)
            now = GENESIS
            for _ in range(tier):
                now += SPEC_PERIOD
                attempt(r, ladder, "advance", currency, now)
            draw_at = now + 123_456
            attempt(r, ladder, "draw", currency, draw_at)
            r.check("draw_state",
                    ladder.scaling_paused(currency)
                    and ladder.tier(currency) == tier
                    and ladder.cap_usd_cents(currency)
                    == SPEC_CAPS_CENTS[tier]
                    and ladder.next_advance_at(currency) is None,
                    f"tier={tier} {currency}")
            # Paused advance refuses however long the wait.
            for wait in (0, SPEC_PERIOD, 100 * SPEC_PERIOD):
                accepted = attempt(r, ladder, "advance", currency,
                                   draw_at + wait)
                r.check("draw_pauses_advance", not accepted,
                        f"tier={tier} {currency} wait={wait}")
            # Minting is not paused: the cap still binds, and
            # mints up to it still check true while paused.
            cap = SPEC_CAPS_CENTS[tier]
            r.check("draw_pauses_mint_check",
                    not ladder.check_mint(currency, 0, cap)
                    and not ladder.check_mint(currency, 0, cap + 1),
                    f"tier={tier} {currency}")
            post_at = draw_at + 100 * SPEC_PERIOD + 30 * 86_400
            attempt(r, ladder, "post_mortem", currency, post_at)
            r.check("post_mortem_state",
                    not ladder.scaling_paused(currency)
                    and ladder.clean_since(currency) == post_at
                    and ladder.tier(currency) == tier,
                    f"tier={tier} {currency}")
            if tier < 2:
                early = attempt(r, ladder, "advance", currency,
                                post_at + SPEC_PERIOD - 1)
                on_time = attempt(r, ladder, "advance", currency,
                                  post_at + SPEC_PERIOD)
                r.check("post_mortem_clock_restart",
                        not early and on_time
                        and ladder.tier(currency) == tier + 1,
                        f"tier={tier} {currency}")
    # Post-mortem without a pause refuses; a second draw
    # while paused is journaled and one post-mortem clears
    # the pause (no per-draw post-mortem count is kept).
    ladder = CapLadder(GENESIS)
    accepted = attempt(r, ladder, "post_mortem", "USD", GENESIS + 1)
    r.check("post_mortem_requires_pause", not accepted,
            "post-mortem on unpaused currency")
    attempt(r, ladder, "draw", "USD", GENESIS + 10)
    attempt(r, ladder, "draw", "USD", GENESIS + 20)
    attempt(r, ladder, "post_mortem", "USD", GENESIS + 30)
    r.check("measured_double_draw_one_post_mortem",
            not ladder.scaling_paused("USD")
            and ladder.clean_since("USD") == GENESIS + 30
            and len(ladder.journal) == 4,
            "two draws, one post-mortem clears the pause")
    # Measured delay: a draw 1 s before promotion plus a
    # 30-day wait for the post-mortem pushes promotion to
    # post-mortem + period, not to draw + period.
    ladder = CapLadder(GENESIS)
    draw_at = GENESIS + SPEC_PERIOD - 1
    attempt(r, ladder, "draw", "USD", draw_at)
    post_at = draw_at + 30 * 86_400
    attempt(r, ladder, "post_mortem", "USD", post_at)
    r.check("measured_draw_post_mortem_delay",
            ladder.next_advance_at("USD") == post_at + SPEC_PERIOD
            and post_at + SPEC_PERIOD
            - (GENESIS + SPEC_PERIOD)
            == SPEC_PERIOD + 30 * 86_400 - 1,
            "draw at period-1, post-mortem 30 days later")
    r.measure_max("measured_draw_post_mortem_delay_seconds",
                  SPEC_PERIOD + 30 * 86_400 - 1,
                  "draw 1 s before promotion, 30-day post-mortem")


def check_mint_grid(r, reduced):
    """check_mint against the spec cap at every tier, supplies
    and mints around and far beyond the caps; pure (journals
    nothing, changes nothing)."""
    for tier in (0, 1, 2):
        ladder = CapLadder(GENESIS)
        now = GENESIS
        for _ in range(tier):
            now += SPEC_PERIOD
            ladder.advance("USD", now, fund_usd_cents=0, supply_usd_cents=0)
        cap = SPEC_CAPS_CENTS[tier]
        supplies = [0, 1, cap // 2, cap - 1, cap, cap + 1,
                    2 * cap, 10**15]
        mints = [1, 2, cap // 2, cap - 1, cap, cap + 1, 10**15]
        if reduced:
            supplies = [0, cap - 1, cap, cap + 1]
            mints = [1, cap, cap + 1]
        before = snapshot(ladder)
        for supply in supplies:
            for mint in mints:
                got = ladder.check_mint("USD", supply, mint, fund_usd_cents=cap // 40)  # full tier needs 2.5% fund (DECISIONS 24)
                r.check("check_mint_never_above_cap",
                        got == (supply + mint <= cap),
                        f"tier={tier} supply={supply} mint={mint} "
                        f"cap={cap} got={got}")
                if got:
                    r.measure_max("check_mint_headroom_used",
                                  Fraction(supply + mint, cap),
                                  f"tier={tier}")
        r.check("check_mint_pure", snapshot(ladder) == before,
                f"tier={tier} check_mint changed state")


# Exhaustive short sequences. Each action is (delta, kind,
# extra); deltas keep times monotonic. The alphabet mixes
# on-time and early advances, draws, post-mortems and clean,
# boundary and disqualifying depegs, so every reachable
# combination of tier / pause / clock-reset within the length
# is exercised and judged by the relational oracle.
SEQUENCE_ACTIONS = [
    (SPEC_PERIOD, "advance", ()),
    (SPEC_PERIOD - 1, "advance", ()),
    (0, "advance", ()),
    (0, "draw", ()),
    (0, "post_mortem", ()),
    (0, "depeg", (100, 7_200)),        # clean: magnitude boundary
    (0, "depeg", (101, 3_600)),        # clean: duration boundary
    (0, "depeg", (101, 3_601)),        # disqualifying
]
SEQUENCE_ACTIONS_REDUCED = SEQUENCE_ACTIONS[:6]


def check_sequences(r, reduced, progress=None):
    actions = SEQUENCE_ACTIONS_REDUCED if reduced \
        else SEQUENCE_ACTIONS
    length = 4 if reduced else 5
    total_sequences = len(actions) ** length
    for index, sequence in enumerate(
            itertools.product(actions, repeat=length), start=1):
        ladder = CapLadder(GENESIS)
        now = GENESIS
        for delta, kind, extra in sequence:
            now += delta
            attempt(r, ladder, kind, "USD", now, *extra)
        # Replay of every reached journal reproduces the exact
        # observable state and journal.
        replayed = CapLadder.from_journal(ladder.journal)
        r.check("sequence_replay_reproduces_state",
                snapshot(replayed) == snapshot(ladder),
                f"sequence={[a[1] for a in sequence]}")
        # This loop is most of the wall time, so stage progress
        # alone would still leave it silent; report periodically.
        # Counting only -- no check depends on the callback.
        if progress is not None and (index % 4096 == 0
                                     or index == total_sequences):
            progress(f"sequences {index}/{total_sequences}")
    # Two-currency interleavings: events alternate currencies,
    # isolation is checked at every step by attempt().
    pair_actions = [(SPEC_PERIOD, "advance", ()),
                    (0, "draw", ()), (0, "post_mortem", ()),
                    (0, "depeg", (101, 3_601))]
    pair_length = 3 if reduced else 4
    for sequence in itertools.product(pair_actions,
                                      repeat=pair_length):
        ladder = CapLadder(GENESIS)
        now = GENESIS
        for index, (delta, kind, extra) in enumerate(sequence):
            now += delta
            currency = "USD" if index % 2 == 0 else "EUR"
            attempt(r, ladder, kind, currency, now, *extra)
        replayed = CapLadder.from_journal(ladder.journal)
        r.check("sequence_replay_reproduces_state",
                snapshot(replayed) == snapshot(ladder),
                f"pair sequence={[a[1] for a in sequence]}")


def _refuses(r, kind, ladder, call):
    """A malformed / non-monotonic call must refuse whole:
    CapLadderError, journal and state byte-identical."""
    before = snapshot(ladder) if ladder is not None else None
    try:
        call()
    except CapLadderError:
        r.refuse(kind)
        if ladder is not None:
            r.check("malformed_refusal_atomicity",
                    snapshot(ladder) == before,
                    f"{kind} refused but state changed")
        return
    r.check("malformed_refused", False, f"{kind} did not refuse")


def check_malformed(r, reduced):
    bad_ints = [True, False, -1, 1.5, "100", None, [1], {"x": 1}]
    for bad in bad_ints:
        _refuses(r, "genesis_malformed", None,
                 lambda bad=bad: CapLadder(bad))
    _refuses(r, "genesis_malformed", None, lambda: CapLadder())
    ladder = CapLadder(GENESIS)
    ladder.record_depeg("USD", 50, 60, GENESIS + 100)
    bad_currencies = ["JPY", "usd", "", None, True, 7, b"USD"]
    for bad in bad_currencies:
        _refuses(r, "currency_malformed", ladder,
                 lambda bad=bad: ladder.record_draw(bad, GENESIS))
        _refuses(r, "currency_malformed", ladder,
                 lambda bad=bad: ladder.advance(bad, GENESIS, fund_usd_cents=0, supply_usd_cents=0))
        _refuses(r, "currency_malformed", ladder,
                 lambda bad=bad: ladder.tier(bad))
        _refuses(r, "currency_malformed", ladder,
                 lambda bad=bad: ladder.check_mint(bad, 0, 1))
    for bad in bad_ints:
        _refuses(r, "now_malformed", ladder,
                 lambda bad=bad: ladder.record_draw("EUR", bad))
        _refuses(r, "now_malformed", ladder,
                 lambda bad=bad: ladder.advance("EUR", bad, fund_usd_cents=0, supply_usd_cents=0))
        _refuses(r, "now_malformed", ladder,
                 lambda bad=bad: ladder.record_post_mortem(
                     "EUR", bad))
        _refuses(r, "now_malformed", ladder,
                 lambda bad=bad: ladder.record_depeg(
                     "EUR", 101, 3_601, bad))
    for magnitude, duration in (
            (0, 3_601), (-1, 3_601), (True, 3_601), (101.0, 3_601),
            ("101", 3_601), (101, 0), (101, -1), (101, True),
            (101, 3_600.0), (101, None)):
        _refuses(r, "depeg_malformed", ladder,
                 lambda m=magnitude, d=duration:
                 ladder.record_depeg("EUR", m, d, GENESIS + 1))
    for supply, mint in ((-1, 1), (True, 1), (1.5, 1), ("0", 1),
                         (None, 1), (0, 0), (0, -1), (0, True),
                         (0, 1.5), (0, "1"), (0, None)):
        _refuses(r, "check_mint_malformed", ladder,
                 lambda s=supply, m=mint:
                 ladder.check_mint("USD", s, m))
    # Non-monotonic times refuse per currency; the other
    # currency's clock is independent and equal time is fine.
    for back in (GENESIS + 99, GENESIS, GENESIS - 1, 0):
        _refuses(r, "time_backwards", ladder,
                 lambda back=back: ladder.record_draw("USD", back))
        _refuses(r, "time_backwards", ladder,
                 lambda back=back: ladder.advance("USD", back, fund_usd_cents=0, supply_usd_cents=0))
        _refuses(r, "time_backwards", ladder,
                 lambda back=back: ladder.record_depeg(
                     "USD", 101, 3_601, back))
    accepted = attempt(r, ladder, "depeg", "EUR", GENESIS, 50, 60)
    r.check("time_monotonic_per_currency", accepted,
            "EUR at genesis while USD is at genesis+100")
    accepted = attempt(r, ladder, "depeg", "USD", GENESIS + 100,
                       50, 60)
    r.check("time_equal_is_monotonic", accepted,
            "second USD event at the same time")
    # to_dict / from_dict exact writer shape, version type
    # included (bool and float are not the int 1).
    good = ladder.to_dict()
    r.check("dict_round_trip",
            snapshot(CapLadder.from_dict(copy.deepcopy(good)))
            == snapshot(ladder),
            "from_dict(to_dict) state")
    for mutate in (
            lambda d: d.update(version=2),
            lambda d: d.update(version=1.0),
            lambda d: d.update(version=True),
            lambda d: d.update(version="1"),
            lambda d: d.update(kind="other"),
            lambda d: d.update(extra=1),
            lambda d: d.pop("journal"),
            lambda d: d.pop("version"),
            lambda d: d.update(journal=[]),
            lambda d: d.update(journal="journal")):
        data = copy.deepcopy(good)
        mutate(data)
        _refuses(r, "dict_malformed", None,
                 lambda data=data: CapLadder.from_dict(data))
    for bad in (None, [], "state", 7):
        _refuses(r, "dict_malformed", None,
                 lambda bad=bad: CapLadder.from_dict(bad))
    # genesis_at handed in with a journal must match, in type
    # as well as value.
    journal = CapLadder(1).journal
    for bad in (True, 1.0, "1", 2, 0):
        _refuses(r, "genesis_mismatch", None,
                 lambda bad=bad: CapLadder(bad, journal=journal))


def rechain(journal):
    """Recompute seq/prev_hash/entry_hash over a (possibly
    forged) journal, so replay must catch the forgery by
    recomputing derived fields, not by the hash chain. The
    domain separator is the journal format's, from the
    module header's documented design."""
    out = []
    prev = "0" * 64
    for seq, raw in enumerate(journal):
        entry = {k: v for k, v in raw.items()
                 if k not in ("seq", "prev_hash", "entry_hash")}
        entry["seq"] = seq
        entry["prev_hash"] = prev
        body = json.dumps(entry, sort_keys=True,
                          separators=(",", ":")).encode()
        entry["entry_hash"] = hashlib.sha256(
            b"sfd-cap-ladder-v1\n" + body).hexdigest()
        prev = entry["entry_hash"]
        out.append(entry)
    return out


def _exercised_journal():
    ladder = CapLadder(GENESIS)
    ladder.record_depeg("USD", 100, 7_200, GENESIS + 10)
    ladder.record_depeg("EUR", 250, 7_200, GENESIS + 20)
    ladder.advance("USD", GENESIS + SPEC_PERIOD, fund_usd_cents=0, supply_usd_cents=0)
    ladder.record_draw("USD", GENESIS + SPEC_PERIOD + 5)
    ladder.record_post_mortem("USD", GENESIS + SPEC_PERIOD + 50)
    ladder.advance("BRL", GENESIS + SPEC_PERIOD, fund_usd_cents=0, supply_usd_cents=0)
    return ladder


def check_replay_tampering(r, reduced):
    ladder = _exercised_journal()
    journal = ladder.journal
    replayed = CapLadder.from_journal(copy.deepcopy(journal))
    r.check("replay_reproduces_state",
            snapshot(replayed) == snapshot(ladder),
            "exercised journal replay")
    # Every single-field forgery of a derived field of every
    # entry, hash chain recomputed, must fail to load: replay
    # recomputes tier, clock, pause, cap and the disqualifying
    # flag from the state at that point. Forged input fields
    # (currency, now, magnitude, duration, genesis time) are
    # judged separately below: rechained, they are an
    # alternative asserted history, and one that breaks no
    # rule loads -- the hash chain does not anchor a journal
    # against an external copy (measured, header).
    derived_fields = {"currencies", "disqualifying",
                      "tier_before", "tier_after",
                      "cap_usd_cents_after", "clean_since_after",
                      "scaling_paused_after", "kind"}
    input_loaded = input_refused = 0
    forged_values = {
        "genesis_at": [0, GENESIS + 1, True, 1.5],
        "currencies": [["USD"], ["BRL", "EUR", "USD", "JPY"],
                       "USD"],
        "currency": ["EUR", "JPY", None],
        "now": [0, GENESIS + 1, GENESIS + 10 * SPEC_PERIOD, True],
        "magnitude_bps": [1, 100, 101, 0, True],
        "duration_seconds": [1, 3_600, 3_601, 0, True],
        "disqualifying": [True, False, 1],
        "tier_before": [0, 1, 2, True],
        "tier_after": [0, 1, 2, True],
        "cap_usd_cents_after": list(SPEC_CAPS_CENTS) + [1],
        "clean_since_after": [GENESIS, 0,
                              GENESIS + 10 * SPEC_PERIOD],
        "scaling_paused_after": [True, False, 1],
        "kind": ["draw", "advance", "genesis", "bogus"],
    }
    for index, entry in enumerate(journal):
        for field, values in forged_values.items():
            if field not in entry:
                continue
            for value in values:
                if value == entry[field] \
                        and type(value) is type(entry[field]):
                    continue
                forged = copy.deepcopy(journal)
                forged[index][field] = value
                if field in derived_fields:
                    _refuses(r, "forged_derived_rechained", None,
                             lambda forged=forged:
                             CapLadder.from_journal(
                                 rechain(forged)))
                else:
                    try:
                        loaded = CapLadder.from_journal(
                            rechain(forged))
                    except CapLadderError:
                        input_refused += 1
                        r.refuse("forged_input_rechained")
                    else:
                        input_loaded += 1
                        # A loaded alternative history is at
                        # least internally consistent: its
                        # journal is exactly the rechained one
                        # and replays to itself.
                        r.check(
                            "measured_input_forgery_consistent",
                            loaded.journal == rechain(forged)
                            and snapshot(CapLadder.from_journal(
                                loaded.journal))
                            == snapshot(loaded),
                            f"entry={index} field={field} "
                            f"value={value!r}")
        # Extra and missing fields, rechained.
        extra = copy.deepcopy(journal)
        extra[index]["note"] = "forged"
        _refuses(r, "forged_entry_rechained", None,
                 lambda extra=extra:
                 CapLadder.from_journal(rechain(extra)))
        for field in list(entry):
            if field in ("seq", "prev_hash", "entry_hash"):
                continue
            missing = copy.deepcopy(journal)
            del missing[index][field]
            _refuses(r, "forged_entry_rechained", None,
                     lambda missing=missing:
                     CapLadder.from_journal(rechain(missing)))
        # Tampering without rechaining breaks the hash chain.
        tampered = copy.deepcopy(journal)
        tampered[index]["entry_hash"] = "f" * 64
        _refuses(r, "tampered_hash", None,
                 lambda tampered=tampered:
                 CapLadder.from_journal(tampered))
    r.measure_max("measured_input_forgeries_loaded_rechained",
                  input_loaded,
                  f"of {input_loaded + input_refused} single-field "
                  "input forgeries, rechained")
    r.check("measured_input_forgery_accounting",
            input_loaded + input_refused > 0
            and input_refused > 0,
            f"loaded={input_loaded} refused={input_refused}")
    # Structural changes that remain rule-consistent alternative
    # histories, rechained, load (measured): dropping a middle
    # depeg entry, duplicating a clean depeg, reordering two
    # depegs of different currencies. The chain anchors
    # consistency, not history (header).
    consistent_alternatives = [
        journal[:2] + journal[3:],
        # duplicating a depeg now fails: accumulator binds it
        [journal[0], journal[2], journal[1]] + journal[3:],
    ]
    for alternative in consistent_alternatives:
        loaded = CapLadder.from_journal(
            rechain(copy.deepcopy(alternative)))
        r.check("measured_structural_alternative_loads",
                loaded.journal == rechain(alternative),
                f"entries={len(alternative)}")
    # Structural forgeries, rechained, that must refuse:
    # dropped genesis and inserted impossible events (advance
    # before the period, advance while paused, post-mortem
    # without a draw).
    structural = [
        journal[1:],
        journal[:1] + [{
            "kind": "advance", "currency": "USD",
            "now": GENESIS + 1, "tier_before": 0, "tier_after": 1,
            "cap_usd_cents_after": SPEC_CAPS_CENTS[1],
            "clean_since_after": GENESIS + 1,
            "scaling_paused_after": False}],
        journal[:1] + [
            {"kind": "draw", "currency": "USD", "now": GENESIS + 1,
             "tier_after": 0, "clean_since_after": GENESIS + 1,
             "scaling_paused_after": True},
            {"kind": "advance", "currency": "USD",
             "now": GENESIS + 1 + SPEC_PERIOD, "tier_before": 0,
             "tier_after": 1,
             "cap_usd_cents_after": SPEC_CAPS_CENTS[1],
             "clean_since_after": GENESIS + 1 + SPEC_PERIOD,
             "scaling_paused_after": False}],
        journal[:1] + [{
            "kind": "post_mortem", "currency": "USD",
            "now": GENESIS + 1, "tier_after": 0,
            "clean_since_after": GENESIS + 1,
            "scaling_paused_after": False}],
    ]
    for forged in structural:
        _refuses(r, "structural_forgery_rechained", None,
                 lambda forged=forged:
                 CapLadder.from_journal(rechain(
                     copy.deepcopy(forged))))
    for bad in ([], "journal", None, [None], [7], [{"kind": "x"}]):
        _refuses(r, "journal_malformed", None,
                 lambda bad=bad: CapLadder.from_journal(bad))
    # Measured honest limit: a truncated prefix journal is a
    # valid journal of the earlier state -- the hash chain
    # detects tampering with a presented copy but does not
    # anchor its length against an external copy.
    for cut in range(1, len(journal)):
        prefix = CapLadder.from_journal(copy.deepcopy(journal[:cut]))
        r.check("measured_prefix_journal_loads",
                len(prefix.journal) == cut
                and prefix.journal == journal[:cut],
                f"prefix cut={cut}")
    r.measure_max("measured_prefix_journal_entries",
                  len(journal) - 1,
                  "longest proper prefix that loads")


def run_all(reduced=False, progress=None):
    # Same stages, same order, same checks as before progress
    # existed; progress=None (the unit tests) prints nothing.
    r = Results()
    stages = (
        ("constants", lambda: check_constants(r)),
        ("genesis", lambda: check_genesis(r, reduced)),
        ("advance_boundaries",
         lambda: check_advance_boundaries(r, reduced)),
        ("depeg_grid", lambda: check_depeg_grid(r, reduced)),
        ("draw_post_mortem",
         lambda: check_draw_post_mortem(r, reduced)),
        ("mint_grid", lambda: check_mint_grid(r, reduced)),
        ("sequences",
         lambda: check_sequences(r, reduced, progress=progress)),
        ("malformed", lambda: check_malformed(r, reduced)),
        ("replay_tampering",
         lambda: check_replay_tampering(r, reduced)),
    )
    for name, stage in stages:
        if progress is not None:
            progress(f"stage {name}")
        stage()
    return r


def _fmt(frac):
    return f"{float(frac):.6g} (exact {frac})"


def main():
    started = time.monotonic()

    def progress(message):
        # stderr only: stdout is the result report, unchanged.
        print(f"[cap_ladder] {message} "
              f"(elapsed {time.monotonic() - started:.1f}s)",
              file=sys.stderr, flush=True)

    progress("full grid; expected scale 1,613,004 checks in "
             "14.3s on the hosted runner (2026-12-18), longer "
             "on a loaded machine; progress here, result on stdout")
    r = run_all(progress=progress)
    progress("checks done; printing result")
    total = sum(r.counts.values())
    print("SFD cap-ladder property verification "
          "(oracle: ROADMAP.md Phases 3-4 and the cap_ladder.py "
          "documented design; spec literals for caps, clean "
          "period and depeg thresholds; no transition function "
          "reimplemented as its own oracle)")
    for name in sorted(r.counts):
        line = f"  {name}: {r.counts[name]} checks"
        if name in r.worst:
            value, where = r.worst[name]
            line += f", worst measured {_fmt(value)} at {where}"
        if name in r.worst_max:
            value, where = r.worst_max[name]
            line += f", worst measured max {_fmt(value)} at {where}"
        if name in r.worst_min:
            value, where = r.worst_min[name]
            line += f", worst measured min {_fmt(value)} at {where}"
        print(line)
    measured_only = (set(r.worst) | set(r.worst_max) | set(r.worst_min)) \
        - set(r.counts)
    for name in sorted(measured_only):
        for label, table in (("worst measured", r.worst),
                             ("worst measured max", r.worst_max),
                             ("worst measured min", r.worst_min)):
            if name in table:
                value, where = table[name]
                print(f"  {name}: {label} {_fmt(value)} at {where}")
    for kind in sorted(r.refusals):
        print(f"  refusals[{kind}]: {r.refusals[kind]} "
              "(counted separately, not property passes)")
    print(f"  TOTAL: {total} checks, {len(r.failures)} failures")
    if r.failures:
        for name, counterexample in r.failures:
            print(f"FAIL {name}: {counterexample}", file=sys.stderr)
        return 1
    print("All properties hold on the grid. Honest limits: property "
          "verification over a grid and exhaustive short sequences "
          "is not a formal proof and not an independent audit "
          "(Phase 3); the immutable mainnet cap and any mainnet "
          "step remain future and owner-gated; draw/depeg/"
          "post-mortem facts and USD-equivalent supply are caller "
          "assertions; a truncated prefix journal loads as the "
          "earlier state (the hash chain does not anchor length).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
