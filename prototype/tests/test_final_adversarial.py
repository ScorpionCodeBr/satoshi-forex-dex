# C8 final adversarial (2026-12-18, head d79223f): reproduced
# defects as expectedFailure regression tests (they turn into
# failures of the suite the day the defect is fixed, which is the
# point), plus the attacks that held. Full record:
# docs/final-adversarial-2026-12-18.md. Test keys only, offline.
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import bip340  # noqa: E402
import cohort_attestation as cohort  # noqa: E402
import fund_l1 as f  # noqa: E402
import funding_curve  # noqa: E402
import lifecycle as L  # noqa: E402
from prototype.oracle import early_settlement as es  # noqa: E402
from prototype.oracle import early_transport as et, transport  # noqa: E402
from prototype.oracle.bip340 import pubkey_from_secret  # noqa: E402

MAT = 1_800_000_000
KEYS = [bip340.pubkey_from_secret((i + 3).to_bytes(32, "big"))
        for i in range(16)]
ID = {i: bytes([i * 7]) * 32 for i in range(1, 8)}
ROSTER = transport.Roster({i: pubkey_from_secret(s)
                           for i, s in ID.items()})


def member(i, p0=9_000_000, cls="2x", premium=8_500, cumulative=100_000):
    return f.Member(f"m{i}", KEYS[i], b"\x51\x20" + bytes([0x20 + i]) * 32,
                    1_000_000, p0, cls, premium_sats=premium,
                    cumulative_contribution_sats=cumulative)


def epoch(members, sats=None, refund=MAT + 30 * 86_400, fee=1_000):
    if sats is None:   # cumulative shares sum to the fund (H2)
        sats = sum(m.cumulative_contribution_sats for m in members)
    return f.EpochFund("USD", MAT, tuple(members), sats,
                       draw_fee_sats=fee, refund_fee_sats=fee,
                       refund_locktime=refund, epoch_id="e")


class GridHeld(unittest.TestCase):
    def test_v2_boundaries_midpoints_tails(self):
        for cls in ("2x", "1.5x"):
            for p0 in (999_983, 9_000_000, 9_000_001):
                tot = L.total_collateral_sats(
                    L.collateral_sats(p0, 1_000_000), cls)
                prices = [L.cet_step_price_cents(p0, s, cls, 2)
                          for s in range(301)]
                rows = [L.cet_payout(p0, 1_000_000, tot, s, cls, 2)
                        for s in range(301)]
                self.assertTrue(all(r["user_sats"] + r["hp_sats"] == tot
                                    for r in rows))
                self.assertTrue(all(a["user_sats"] >= b["user_sats"]
                                    for a, b in zip(rows, rows[1:])))
                for s in range(300):
                    p = (prices[s] + prices[s + 1]) // 2
                    got = L.cet_for_price(p0, 1_000_000, tot, p, cls, 2)
                    self.assertEqual(abs(p - prices[got["step"]]),
                                     min(abs(p - x) for x in prices))
                self.assertEqual(L.outcome_for_price(
                    p0, 1_000_000, tot, prices[0] - 1, cls, 2)["step"], 301)
                cap = L.outcome_for_price(p0, 1_000_000, tot,
                                          prices[300], cls, 2)
                tail = L.outcome_for_price(p0, 1_000_000, tot,
                                           prices[300] + 1, cls, 2)
                self.assertEqual((tail["step"], tail["user_sats"]),
                                 (302, cap["user_sats"]))

    def test_step73_one_split_a_price(self):
        self.assertEqual(es.early_step_for_price(9_000_000, 6_300_000,
                                                 "2x", 2), 73)
        self.assertIsNone(es.early_step_for_price(9_000_000, 6_300_001,
                                                  "2x", 2))
        self.assertEqual(L.outcome_for_price(
            9_000_000, 1_000_000, 22_222_222, 6_300_000,
            "2x", 2)["step"], 73)


class BoardDefects(unittest.TestCase):
    @unittest.expectedFailure
    def test_one_rogue_operator_cannot_squat_the_event_slot(self):
        # Operator 7 (not even a signer) publishes a fake reveal
        # first; BoardFile.publish verifies nothing, the slot is
        # write-once by event (not by author), and the honest
        # reveal is refused forever.
        board = et.BoardFile(ROSTER, os.path.join(
            tempfile.mkdtemp(), "board.json"))
        board.publish(7, "threshold",
                      {"step": 20, "user_sats": 1, "hp_sats": 1},
                      {"event_id": "v1", "step": 20,
                       "secret": "11" * 32}, ID[7])
        result = board.publish(
            1, "threshold",
            {"step": 20, "user_sats": 185_185, "hp_sats": 37_037},
            {"event_id": "v1", "step": 20, "secret": "22" * 32}, ID[1])
        self.assertEqual(result["status"], "published")

    @unittest.expectedFailure
    def test_observation_after_maturity_refuses(self):
        op = et.EarlyOperator.__new__(et.EarlyOperator)
        op.path, op.proposer_id, op.roster = "threshold", 1, ROSTER
        op.refusals, op._observations, op._proposal = [], {}, None
        op._snap = {"burned": None}
        op.announcement = {"event_id": "v1", "vault_id": "11" * 32,
                           "leverage_class": "2x",
                           "starts_at": MAT - 604_800, "maturity": MAT}
        op.event_id = "v1"
        op._clock = lambda: MAT + 30 * 86_400
        with self.assertRaises(et.EarlyTransportError):
            op._on_observation(3, {
                "v": 1, "type": "observation", "event_id": "v1",
                "outcome": {"step": 20, "user_sats": 1, "hp_sats": 1},
                "observed_at": MAT + 30 * 86_400})

    def test_poison_proposal_does_not_stand(self):
        # FIXED here: proposer not in its own signer set used to
        # stand and block the correct proposal. Residual, in
        # the record: a poison proposal that includes the
        # proposer still stands until restart.
        op = et.EarlyOperator.__new__(et.EarlyOperator)
        op.path, op.proposer_id, op.roster = "threshold", 1, ROSTER
        op.refusals, op._observations, op._proposal = [], {}, None
        op._snap = {"burned": None}
        op.announcement = {"event_id": "v1", "vault_id": "11" * 32,
                           "leverage_class": "2x",
                           "starts_at": MAT - 604_800, "maturity": MAT}
        op.event_id = "v1"
        with self.assertRaises(et.EarlyTransportError):
            op._on_proposal(1, {
                "v": 1, "type": "proposal", "event_id": "v1",
                "outcome": {"step": 19, "user_sats": 9, "hp_sats": 9},
                "signer_ids": [2, 3, 4, 5, 6, 7]})


class FundDefects(unittest.TestCase):
    def test_refund_cannot_race_the_normal_draw(self):
        # Normal-tier draw locktime is maturity + 3,600; a
        # dissolution at maturity + 1 is broadcastable by anyone
        # before the draw can even be final.
        with self.assertRaises(f.FundL1Error):
            epoch([member(0), member(1)], refund=MAT + 1)

    def test_ghost_member_pays_nothing_draws_half(self):
        with self.assertRaises(f.FundL1Error):
            epoch([member(0), member(1, premium=0, cumulative=0)])

    def test_deeper_crash_still_has_a_draw(self):
        # Dust is not monotone: shallow, one member is short and
        # draws; deep, pro-rata splits the thin fund under dust
        # for everyone and the bucket leaves the table.
        members = [member(0, premium=100, cumulative=336)] + [
            member(i, p0=6_000_000, premium=100, cumulative=333)
            for i in range(1, 9)]
        ep = epoch(members, sats=3_000)   # 2,000 available, 9 members
        deep = cohort.bucket_for_price(500_000)
        self.assertIn(deep, ep.draw_buckets())

    def test_fund_script_is_the_n_of_n_not_any_p2tr(self):
        own = b"\x51\x20" + KEYS[0]   # one known key, key-path spend
        with self.assertRaises(f.FundL1Error):
            f.insured_terms(1_000_000, 9_000_000, "2x",
                            fund_script_pubkey=own, premium_sats=8_500,
                            epoch_id="e")

    def test_curve_rate_above_800_can_price_an_epoch(self):
        rate = funding_curve.kinked_funding_rate_bps(9_500)
        self.assertEqual(rate, 975)
        f.epoch_premium_sats(1_000_000, 9_000_000, "2x",
                             epoch_seconds=604_800,
                             stability_rate_bps=rate)


if __name__ == "__main__":
    unittest.main()
