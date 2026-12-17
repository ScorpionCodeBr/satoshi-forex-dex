# Offline tests for the SFD per-currency supply-cap ladder
# (cap_ladder.py, ROADMAP.md Phases 3-4): genesis tier, clean
# period promotion, draw pause / post-mortem, depeg boundary,
# mint cap check, monotonic time, malformed-input refusal and
# strict journal replay. Expected values are hand-computed
# literals, not derived from the module's formulas: caps are
# US$ 100,000 / 1,000,000 / 10,000,000 in cents and the clean
# period is 182.5 days = 15,768,000 seconds.

import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import cap_ladder  # noqa: E402
from cap_ladder import CapLadder, CapLadderError  # noqa: E402

GENESIS = 1_000_000
PERIOD = 15_768_000          # 182.5 * 86,400, by hand
CAP0 = 10_000_000            # US$ 100,000 in cents
CAP1 = 100_000_000           # US$ 1,000,000 in cents
CAP2 = 1_000_000_000         # US$ 10,000,000 in cents


def rechain(journal):
    """Recompute seq/prev_hash/entry_hash over a (possibly
    forged) journal, so replay must catch the forgery by
    recomputing derived fields, not by the hash chain."""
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


class CapLadderTest(unittest.TestCase):
    def setUp(self):
        self.ladder = CapLadder(GENESIS)

    def assert_refuses(self, fn, *args):
        before = len(self.ladder.journal)
        with self.assertRaises(CapLadderError):
            fn(*args)
        self.assertEqual(len(self.ladder.journal), before)

    # -- genesis / constants -------------------------------------------

    def test_constants(self):
        self.assertEqual(cap_ladder.CAP_TIERS_USD_CENTS,
                         (CAP0, CAP1, CAP2))
        self.assertEqual(cap_ladder.CLEAN_PERIOD_SECONDS, PERIOD)
        self.assertEqual(cap_ladder.DEPEG_THRESHOLD_BPS, 100)
        self.assertEqual(cap_ladder.DEPEG_MAX_SECONDS, 3_600)

    def test_genesis_state_two_currencies_independent(self):
        for currency in ("USD", "EUR"):
            self.assertEqual(self.ladder.tier(currency), 0)
            self.assertEqual(self.ladder.cap_usd_cents(currency),
                             CAP0)
            self.assertFalse(self.ladder.scaling_paused(currency))
            self.assertEqual(self.ladder.clean_since(currency),
                             GENESIS)
            self.assertEqual(
                self.ladder.next_advance_at(currency),
                GENESIS + PERIOD)          # 16,768,000
        # Advancing USD leaves EUR untouched.
        self.ladder.advance("USD", GENESIS + PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assertEqual(self.ladder.tier("USD"), 1)
        self.assertEqual(self.ladder.tier("EUR"), 0)
        self.assertEqual(self.ladder.cap_usd_cents("EUR"), CAP0)
        self.assertEqual(self.ladder.clean_since("EUR"), GENESIS)

    def test_genesis_malformed(self):
        for bad in (None, True, -1, 1.5, "1000000"):
            with self.assertRaises(CapLadderError):
                CapLadder(bad)

    def test_unknown_currency_everywhere(self):
        # BRL was the unknown example until the 2026-12-17
        # lifecycle widening made it a known currency here too
        # (cap_ladder validates against lifecycle.CURRENCIES).
        for bad in ("JPY", "usd", "", None, True, 7):
            self.assert_refuses(self.ladder.record_draw, bad,
                                GENESIS)
            with self.assertRaises(CapLadderError):
                self.ladder.tier(bad)
            with self.assertRaises(CapLadderError):
                self.ladder.check_mint(bad, 0, 1)

    # -- advance ---------------------------------------------------------

    def test_advance_too_early_then_exactly_at_period(self):
        self.assert_refuses(self.ladder.advance, "USD",
                            GENESIS + PERIOD - 1)
        entry = self.ladder.advance("USD", GENESIS + PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assertEqual(entry["tier_before"], 0)
        self.assertEqual(entry["tier_after"], 1)
        self.assertEqual(entry["cap_usd_cents_after"], CAP1)
        self.assertEqual(self.ladder.cap_usd_cents("USD"), CAP1)
        self.assertEqual(self.ladder.clean_since("USD"),
                         GENESIS + PERIOD)
        self.assertEqual(self.ladder.next_advance_at("USD"),
                         GENESIS + 2 * PERIOD)

    def test_one_tier_per_advance_even_after_two_periods(self):
        self.ladder.advance("EUR", GENESIS + 2 * PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assertEqual(self.ladder.tier("EUR"), 1)
        self.assertEqual(self.ladder.cap_usd_cents("EUR"), CAP1)
        # Clock restarted at promotion: immediate re-advance
        # refuses, a full further period promotes to top.
        self.assert_refuses(self.ladder.advance, "EUR",
                            GENESIS + 2 * PERIOD)
        self.ladder.advance("EUR", GENESIS + 3 * PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assertEqual(self.ladder.tier("EUR"), 2)
        self.assertEqual(self.ladder.cap_usd_cents("EUR"), CAP2)
        self.assertIsNone(self.ladder.next_advance_at("EUR"))

    def test_top_tier_advance_refuses(self):
        self.ladder.advance("USD", GENESIS + PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.ladder.advance("USD", GENESIS + 2 * PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assert_refuses(self.ladder.advance, "USD",
                            GENESIS + 3 * PERIOD)
        self.assertEqual(self.ladder.tier("USD"), 2)

    # -- draw / post-mortem ----------------------------------------------

    def test_draw_pauses_resets_clock_post_mortem_restarts(self):
        draw_at = GENESIS + 5_000_000
        self.ladder.record_draw("USD", draw_at)
        self.assertTrue(self.ladder.scaling_paused("USD"))
        self.assertEqual(self.ladder.clean_since("USD"), draw_at)
        self.assertIsNone(self.ladder.next_advance_at("USD"))
        # Even a full clean period later, paused advance refuses.
        self.assert_refuses(self.ladder.advance, "USD",
                            draw_at + PERIOD)
        post_at = draw_at + PERIOD + 10
        self.ladder.record_post_mortem("USD", post_at)
        self.assertFalse(self.ladder.scaling_paused("USD"))
        self.assertEqual(self.ladder.clean_since("USD"), post_at)
        self.assertEqual(self.ladder.next_advance_at("USD"),
                         post_at + PERIOD)
        self.assert_refuses(self.ladder.advance, "USD",
                            post_at + PERIOD - 1)
        self.ladder.advance("USD", post_at + PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.assertEqual(self.ladder.tier("USD"), 1)
        # EUR never paused by USD's draw.
        self.assertFalse(self.ladder.scaling_paused("EUR"))

    def test_post_mortem_when_not_paused_refuses(self):
        self.assert_refuses(self.ladder.record_post_mortem,
                            "EUR", GENESIS + 1)

    def test_draw_does_not_demote(self):
        self.ladder.advance("USD", GENESIS + PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        self.ladder.record_draw("USD", GENESIS + PERIOD + 1)
        self.assertEqual(self.ladder.tier("USD"), 1)
        self.assertEqual(self.ladder.cap_usd_cents("USD"), CAP1)

    # -- depeg boundary ----------------------------------------------------

    def test_depeg_boundary(self):
        t = GENESIS + 1_000
        # Exactly 100 bps for 2 hours: clean, clock unchanged,
        # but journaled as observed evidence.
        entry = self.ladder.record_depeg("USD", 100, 7_200, t)
        self.assertFalse(entry["disqualifying"])
        self.assertEqual(self.ladder.clean_since("USD"), GENESIS)
        # 101 bps for exactly 1 hour: clean.
        entry = self.ladder.record_depeg("USD", 101, 3_600, t + 1)
        self.assertFalse(entry["disqualifying"])
        # Cumulative budget (SOL-12) resets though neither
        # depeg alone disqualifies.
        self.assertEqual(self.ladder.clean_since("USD"), t + 1)
        # 101 bps for 3601 s: disqualifying, clock resets.
        entry = self.ladder.record_depeg("USD", 101, 3_601, t + 2)
        self.assertTrue(entry["disqualifying"])
        self.assertEqual(self.ladder.clean_since("USD"), t + 2)
        self.assertEqual(self.ladder.next_advance_at("USD"),
                         t + 2 + PERIOD)
        self.assertFalse(self.ladder.scaling_paused("USD"))

    def test_depeg_malformed_refuses(self):
        for magnitude, duration in ((0, 3_601), (-5, 3_601),
                                    (True, 3_601), (101, 0),
                                    (101, -1), (101, True),
                                    (101.0, 3_601), (101, "3601")):
            self.assert_refuses(self.ladder.record_depeg, "USD",
                                magnitude, duration, GENESIS + 1)

    # -- check_mint ---------------------------------------------------------

    def test_check_mint_at_and_over_cap(self):
        self.assertTrue(self.ladder.check_mint("USD", 0, CAP0))
        self.assertTrue(
            self.ladder.check_mint("USD", CAP0 - 1, 1))
        self.assertFalse(self.ladder.check_mint("USD", 0, CAP0 + 1))
        self.assertFalse(self.ladder.check_mint("USD", CAP0, 1))
        before = len(self.ladder.journal)
        self.ladder.check_mint("USD", 0, 1)
        self.assertEqual(len(self.ladder.journal), before)
        # After promotion the larger mint fits only with a fund
        # that covers it (DECISIONS 24; dynamic tests own the
        # gate itself). Fund = 2.5% of CAP1 unlocks the tier.
        self.ladder.advance("USD", GENESIS + PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        fund = CAP1 // 40
        self.assertTrue(self.ladder.check_mint("USD", CAP0, CAP0, fund_usd_cents=fund))
        self.assertTrue(self.ladder.check_mint("USD", 0, CAP1, fund_usd_cents=fund))
        self.assertFalse(
            self.ladder.check_mint("USD", 0, CAP1 + 1, fund_usd_cents=fund))

    def test_check_mint_malformed(self):
        for supply, mint in ((-1, 1), (True, 1), (0, 0), (0, -1),
                             (0, True), (0, 1.5), ("0", 1)):
            with self.assertRaises(CapLadderError):
                self.ladder.check_mint("USD", supply, mint)

    # -- time discipline -----------------------------------------------------

    def test_time_backwards_refuses_per_currency(self):
        self.ladder.record_depeg("USD", 50, 60, GENESIS + 100)
        self.assert_refuses(self.ladder.record_draw, "USD",
                            GENESIS + 99)
        self.assert_refuses(self.ladder.advance, "USD",
                            GENESIS - 1)
        # EUR's clock is independent: genesis time is fine.
        self.ladder.record_depeg("EUR", 50, 60, GENESIS)
        # Equal time is not backwards.
        self.ladder.record_depeg("USD", 50, 60, GENESIS + 100)

    def test_malformed_now_refuses(self):
        for bad in (True, -1, 1.5, "now", None):
            self.assert_refuses(self.ladder.record_draw, "USD", bad)
            self.assert_refuses(self.ladder.advance, "USD", bad)

    # -- journal replay --------------------------------------------------------

    def _exercised(self):
        ladder = CapLadder(GENESIS)
        ladder.record_depeg("USD", 100, 7_200, GENESIS + 10)
        ladder.record_depeg("EUR", 250, 7_200, GENESIS + 20)
        ladder.advance("USD", GENESIS + PERIOD, fund_usd_cents=0, supply_usd_cents=0)
        ladder.record_draw("USD", GENESIS + PERIOD + 5)
        ladder.record_post_mortem("USD", GENESIS + PERIOD + 50)
        return ladder

    def test_replay_round_trip_state_equality(self):
        ladder = self._exercised()
        replayed = CapLadder.from_journal(ladder.journal)
        self.assertEqual(replayed.journal, ladder.journal)
        self.assertEqual(replayed.genesis_at, GENESIS)
        for currency in ("USD", "EUR"):
            self.assertEqual(replayed.tier(currency),
                             ladder.tier(currency))
            self.assertEqual(replayed.cap_usd_cents(currency),
                             ladder.cap_usd_cents(currency))
            self.assertEqual(replayed.clean_since(currency),
                             ladder.clean_since(currency))
            self.assertEqual(replayed.scaling_paused(currency),
                             ladder.scaling_paused(currency))
            self.assertEqual(replayed.next_advance_at(currency),
                             ladder.next_advance_at(currency))
        # Hand-checked end state: USD promoted then draw +
        # post-mortem restarted its clock; EUR's disqualifying
        # depeg reset its clock, still tier 0.
        self.assertEqual(replayed.tier("USD"), 1)
        self.assertEqual(replayed.clean_since("USD"),
                         GENESIS + PERIOD + 50)
        self.assertEqual(replayed.tier("EUR"), 0)
        self.assertEqual(replayed.clean_since("EUR"), GENESIS + 20)
        # to_dict/from_dict and constructor-journal forms agree.
        self.assertEqual(
            CapLadder.from_dict(ladder.to_dict()).journal,
            ladder.journal)
        self.assertEqual(
            CapLadder(GENESIS, journal=ladder.journal).journal,
            ladder.journal)
        with self.assertRaises(CapLadderError):
            CapLadder(GENESIS + 1, journal=ladder.journal)

    def test_version_and_genesis_types_are_exact(self):
        # Regression (2026-12-17 property-verification round):
        # Python equality made version=1.0 and, with genesis 1,
        # genesis_at=True / 1.0 load despite the exact writer
        # shape (bool is not an int anywhere in this module).
        ladder = CapLadder(1)
        for bad_version in (1.0, True, "1", None, 2):
            data = ladder.to_dict()
            data["version"] = bad_version
            with self.assertRaises(CapLadderError):
                CapLadder.from_dict(data)
        for bad_genesis in (True, 1.0, "1"):
            with self.assertRaises(CapLadderError):
                CapLadder(bad_genesis, journal=ladder.journal)
        self.assertEqual(
            CapLadder(1, journal=ladder.journal).genesis_at, 1)

    def test_forged_tier_rechained_fails_load(self):
        journal = self._exercised().journal
        advance = next(e for e in journal
                       if e["kind"] == "advance")
        advance["tier_after"] = 2
        advance["cap_usd_cents_after"] = CAP2
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal(rechain(journal))

    def test_forged_clean_since_rechained_fails_load(self):
        journal = self._exercised().journal
        draw = next(e for e in journal if e["kind"] == "draw")
        draw["clean_since_after"] = GENESIS
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal(rechain(journal))

    def test_forged_disqualifying_flag_rechained_fails_load(self):
        journal = self._exercised().journal
        depeg = next(e for e in journal
                     if e["kind"] == "depeg"
                     and e["disqualifying"])
        depeg["disqualifying"] = False
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal(rechain(journal))

    def test_impossible_advance_rechained_fails_load(self):
        # An advance one second after genesis, hashes valid:
        # replay re-judges the clean period and refuses.
        journal = CapLadder(GENESIS).journal
        journal.append({
            "seq": 1, "prev_hash": "0" * 64, "kind": "advance",
            "currency": "USD", "now": GENESIS + 1,
            "tier_before": 0, "tier_after": 1,
            "cap_usd_cents_after": CAP1,
            "clean_since_after": GENESIS + 1,
            "scaling_paused_after": False, "entry_hash": "0" * 64})
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal(rechain(journal))

    def test_tampered_hash_fails_load(self):
        journal = self._exercised().journal
        journal[1]["entry_hash"] = "f" * 64
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal(journal)

    def test_extra_and_missing_field_fail_load(self):
        journal = self._exercised().journal
        extra = copy.deepcopy(journal)
        extra[1]["note"] = "forged"
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal(rechain(extra))
        missing = copy.deepcopy(journal)
        del missing[1]["now"]
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal(rechain(missing))

    def test_journal_must_open_with_genesis(self):
        journal = self._exercised().journal[1:]
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal(rechain(journal))
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal([])
        with self.assertRaises(CapLadderError):
            CapLadder.from_journal("not a journal")


if __name__ == "__main__":
    unittest.main()
