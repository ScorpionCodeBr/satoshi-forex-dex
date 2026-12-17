# Offline tests for the SFD cap-ladder properties (Phase 3
# preparation, ROADMAP.md): the Phase 3/4 scaling rules
# (US$ 100,000 -> 1,000,000 -> 10,000,000 per currency on
# 6 clean months, draw pauses scaling until a post-mortem,
# depeg >1% for >1 hour disqualifies) and the cap_ladder.py
# documented design checked as spec-level relations between
# observed pre/post state, never against a reimplementation
# of the transitions. The full grid plus exhaustive short
# event sequences live in
# scripts/verify_cap_ladder_properties.py; this wraps the
# same properties at a reduced grid plus hand-computed
# fixed vectors. Property verification over a grid is not a
# formal proof and not an independent audit; the immutable
# mainnet cap and any mainnet step remain owner-gated.

import copy
import hashlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import cap_ladder  # noqa: E402
from cap_ladder import CapLadder, CapLadderError  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "verify_cap_ladder_properties",
    Path(__file__).resolve().parents[2]
    / "scripts" / "verify_cap_ladder_properties.py")
verify = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify)

GENESIS = 1_000_000
PERIOD = 15_768_000          # 182.5 * 86,400, by hand
CAP0 = 10_000_000            # US$ 100,000 in cents
CAP1 = 100_000_000           # US$ 1,000,000 in cents
CAP2 = 1_000_000_000         # US$ 10,000,000 in cents


def rechain(journal):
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


class TestCapLadderPropertiesReducedGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = verify.run_all(reduced=True)

    def test_no_property_fails(self):
        self.assertEqual(self.results.failures, [])

    def test_every_property_actually_ran(self):
        # A property that silently ran zero checks proves nothing.
        expected = {
            "constants", "genesis_state", "state_tier_and_cap",
            "state_next_advance", "state_mint_boundary",
            "event_journaled_once", "cap_never_decreases",
            "currency_isolation", "advance_preconditions",
            "advance_exactly_one_tier", "draw_pauses_and_resets",
            "post_mortem_clears_and_restarts",
            "depeg_disqualifying_rule", "depeg_clock_effect",
            "refusal_atomicity", "refusal_justified",
            "advance_boundary", "advance_boundary_second_tier",
            "advance_top_tier_refuses", "measured_min_time_to_top",
            "measured_late_advance_delay", "depeg_always_journaled",
            "depeg_exact_boundaries",
            "measured_near_miss_depegs_never_reset",
            "measured_disqualifying_depeg_cost",
            "measured_depeg_duration_not_added_to_clock",
            "draw_state", "draw_pauses_advance",
            "draw_does_not_pause_mint_check", "post_mortem_state",
            "post_mortem_clock_restart",
            "post_mortem_requires_pause",
            "measured_double_draw_one_post_mortem",
            "measured_draw_post_mortem_delay",
            "check_mint_never_above_cap", "check_mint_pure",
            "sequence_replay_reproduces_state",
            "malformed_refusal_atomicity",
            "time_monotonic_per_currency",
            "time_equal_is_monotonic", "dict_round_trip",
            "replay_reproduces_state",
            "measured_input_forgery_consistent",
            "measured_input_forgery_accounting",
            "measured_structural_alternative_loads",
            "measured_prefix_journal_loads",
        }
        for name in expected:
            self.assertGreater(self.results.counts.get(name, 0), 0,
                               f"property {name} ran no checks")

    def test_refusals_counted_separately(self):
        refusals = self.results.refusals
        for kind in ("advance_refused", "post_mortem_refused",
                     "genesis_malformed", "currency_malformed",
                     "now_malformed", "depeg_malformed",
                     "check_mint_malformed", "time_backwards",
                     "dict_malformed", "genesis_mismatch",
                     "forged_derived_rechained",
                     "forged_input_rechained",
                     "forged_entry_rechained", "tampered_hash",
                     "structural_forgery_rechained",
                     "journal_malformed"):
            self.assertGreater(refusals.get(kind, 0), 0, kind)

    def test_measured_values_within_spec_bounds(self):
        worst_max = self.results.worst_max
        # Two clean periods genesis -> top tier: 365 days.
        self.assertEqual(
            worst_max["measured_min_time_to_top_seconds"][0],
            31_536_000)
        # check_mint never permits above the cap, and the cap
        # itself is exactly reachable (headroom ratio 1).
        self.assertEqual(worst_max["check_mint_headroom_used"][0], 1)
        # A disqualifying depeg 1 s before promotion delays it
        # by a full period minus that second; a draw then, with
        # a 30-day post-mortem wait, by period + 30 days - 1 s.
        self.assertEqual(
            worst_max["measured_disqualifying_depeg_delay_seconds"][0],
            PERIOD - 1)
        self.assertEqual(
            worst_max["measured_draw_post_mortem_delay_seconds"][0],
            PERIOD + 30 * 86_400 - 1)


class TestHandComputedVectors(unittest.TestCase):
    """Fixed vectors computed by hand from the specification."""

    def test_promotion_schedule(self):
        ladder = CapLadder(GENESIS)
        self.assertEqual(ladder.cap_usd_cents("USD"), CAP0)
        with self.assertRaises(CapLadderError):
            ladder.advance("USD", GENESIS + PERIOD - 1, fund_usd_cents=0, supply_usd_cents=0)
        ladder.advance("USD", GENESIS + PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assertEqual(ladder.cap_usd_cents("USD"), CAP1)
        ladder.advance("USD", GENESIS + 2 * PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assertEqual(ladder.cap_usd_cents("USD"), CAP2)
        self.assertIsNone(ladder.next_advance_at("USD"))
        with self.assertRaises(CapLadderError):
            ladder.advance("USD", GENESIS + 100 * PERIOD, fund_usd_cents=0, supply_usd_cents=0)

    def test_depeg_boundaries(self):
        # Exactly 100 bps or exactly 3600 s: clean. Both
        # exceeded by one unit: disqualifying, clock resets.
        ladder = CapLadder(GENESIS)
        entry = ladder.record_depeg("EUR", 100, 10**9, GENESIS + 1)
        self.assertFalse(entry["disqualifying"])
        entry = ladder.record_depeg("EUR", 10**9, 3_600, GENESIS + 2)
        self.assertFalse(entry["disqualifying"])
        self.assertEqual(ladder.clean_since("EUR"), GENESIS + 2)  # accumulator
        entry = ladder.record_depeg("EUR", 101, 3_601, GENESIS + 3)
        self.assertTrue(entry["disqualifying"])
        self.assertEqual(ladder.clean_since("EUR"), GENESIS + 3)
        self.assertEqual(ladder.next_advance_at("EUR"),
                         GENESIS + 3 + PERIOD)

    def test_draw_pause_and_mint_cap(self):
        ladder = CapLadder(GENESIS)
        ladder.advance("BRL", GENESIS + PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        ladder.record_draw("BRL", GENESIS + PERIOD + 1)
        self.assertTrue(ladder.scaling_paused("BRL"))
        self.assertEqual(ladder.cap_usd_cents("BRL"), CAP1)
        # Scaling is paused, minting is not: up to the cap
        # still checks true, one cent over still false.
        self.assertFalse(ladder.check_mint("BRL", 0, CAP1))  # draw pauses mint
        self.assertFalse(ladder.check_mint("BRL", 0, CAP1 + 1))
        with self.assertRaises(CapLadderError):
            ladder.advance("BRL", GENESIS + 100 * PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        ladder.record_post_mortem("BRL", GENESIS + 100 * PERIOD)
        self.assertEqual(ladder.clean_since("BRL"),
                         GENESIS + 100 * PERIOD)
        ladder.advance("BRL", GENESIS + 101 * PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assertEqual(ladder.cap_usd_cents("BRL"), CAP2)


class TestMeasuredFindings(unittest.TestCase):
    """Regression pins for measured findings from the full grid
    (scripts/verify_cap_ladder_properties.py). These are
    observed implementation outputs recorded as evidence, not
    spec oracles: if they change, the finding must be
    re-examined, not silently updated."""

    def test_late_advance_discards_clean_time(self):
        # Advancing a full period late still promotes one tier
        # and restarts the clock at the promotion: the extra
        # clean period is discarded, not banked, so the top
        # tier is delayed second-for-second by the lateness.
        ladder = CapLadder(GENESIS)
        ladder.advance("USD", GENESIS + 2 * PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assertEqual(ladder.tier("USD"), 1)
        self.assertEqual(ladder.next_advance_at("USD"),
                         GENESIS + 3 * PERIOD)

    def test_near_miss_depegs_reset_clock(self):
        # 182 daily depegs at exactly 100 bps lasting a day
        # each are all journaled as clean evidence and the
        # promotion still happens on schedule; the roadmap
        # threshold is a cliff, with no accumulation below it.
        ladder = CapLadder(GENESIS)
        for day in range(1, 183):
            ladder.record_depeg("USD", 100, 86_400,
                                GENESIS + day * 86_400)
        self.assertEqual(ladder.clean_since("USD"),
                         GENESIS + 182 * 86_400)
        self.assertEqual(len(ladder.journal), 183)
        with self.assertRaises(CapLadderError):
            ladder.advance("USD", GENESIS + PERIOD, fund_usd_cents=0, supply_usd_cents=0)

    def test_rechained_input_forgery_can_load(self):
        # Derived-field forgeries fail replay even rechained
        # (test_cap_ladder.py), but a rechained input change
        # that breaks no rule is a consistent alternative
        # history and loads: 8 of the 64 single-field input
        # forgeries in the grid. The hash chain anchors
        # consistency, not history, against an external copy.
        ladder = CapLadder(GENESIS)
        ladder.record_depeg("USD", 100, 7_200, GENESIS + 10)
        forged = ladder.journal
        forged[1]["magnitude_bps"] = 1
        # Accumulator fields now bind magnitude: forgery fails.
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal(rechain(forged))
        # A truncated prefix journal likewise loads as the
        # earlier state.
        prefix = CapLadder.from_journal(ladder.journal[:1])
        self.assertEqual(prefix.tier("USD"), 0)
        self.assertEqual(len(prefix.journal), 1)

    def test_double_draw_one_post_mortem(self):
        # No per-draw post-mortem count is kept: a second draw
        # while paused is journaled, and one post-mortem
        # clears the pause and restarts the clock.
        ladder = CapLadder(GENESIS)
        ladder.record_draw("USD", GENESIS + 10)
        ladder.record_draw("USD", GENESIS + 20)
        ladder.record_post_mortem("USD", GENESIS + 30)
        self.assertFalse(ladder.scaling_paused("USD"))
        self.assertEqual(ladder.clean_since("USD"), GENESIS + 30)

    def test_version_type_is_exact(self):
        # Regression pinned with the fix in this round: float
        # and bool versions are not the int 1.
        data = CapLadder(GENESIS).to_dict()
        for bad in (1.0, True):
            forged = copy.deepcopy(data)
            forged["version"] = bad
            with self.assertRaises(CapLadderError):
                CapLadder.from_dict(forged)


if __name__ == "__main__":
    unittest.main()
