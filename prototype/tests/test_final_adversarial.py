# C8 final adversarial (2026-12-18, head d79223f): reproduced
# defects as expectedFailure regression tests (they turn into
# failures of the suite the day the defect is fixed, which is the
# point), plus the attacks that held. H1 and M4 were fixed the
# same day (hard19, board/transport) and their tests below now
# assert the fix; the fund defects stay expectedFailure. Record:
# docs/final-adversarial-2026-12-18.md. Test keys only, offline.
import copy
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
from prototype.oracle import bulletin_board  # noqa: E402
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
    """H1/M4, fixed in hard19: these were the expectedFailure
    reproductions, now asserting the repair with a real event
    and a reveal that really attests."""

    OUTCOME = {"step": 20, "user_sats": 185_185, "hp_sats": 37_037}

    @classmethod
    def setUpClass(cls):
        cls.event = es.EarlyThresholdEvent(
            event_id="v1", vault_id_hex="11" * 32, currency="USD",
            starts_at=MAT - 604_800, maturity=MAT, now=MAT - 700_000)
        cls.signed = cls.event.sign_announcement([1, 2, 3, 4, 5, 6])
        event = copy.deepcopy(cls.event)
        shares = {i: event.attestation_share(
            i, step=20, user_sats=185_185, hp_sats=37_037,
            signer_ids=[1, 2, 3, 4, 5, 6]) for i in range(1, 7)}
        cls.reveal = {"event_id": "v1", "step": 20,
                      "secret": event.aggregate(
                          shares, step=20, user_sats=185_185,
                          hp_sats=37_037)}

    def board(self):
        return et.BoardFile(
            ROSTER, os.path.join(tempfile.mkdtemp(), "board.json"),
            announcements=[("threshold", self.signed)])

    def test_one_rogue_operator_cannot_squat_the_event_slot(self):
        # Operator 7, not even a signer, publishes a fake reveal
        # first. It used to stand forever; now publish verifies
        # against the pinned announcement and touches no slot,
        # a rogue-minted event under the same id cannot re-pin
        # the board, and the honest reveal still publishes.
        board = self.board()
        with self.assertRaises(et.EarlyTransportError):
            board.publish(7, "threshold",
                          {"step": 20, "user_sats": 1, "hp_sats": 1},
                          {"event_id": "v1", "step": 20,
                           "secret": "11" * 32}, ID[7])
        self.assertEqual(board.snapshot()["entries"], [])
        rogue = es.EarlyThresholdEvent(
            event_id="v1", vault_id_hex="22" * 32, currency="USD",
            starts_at=MAT - 604_800, maturity=MAT, now=MAT - 700_000)
        with self.assertRaises(et.EarlyTransportError):
            board.pin("threshold",
                      rogue.sign_announcement([1, 2, 3, 4, 5, 6]))
        result = board.publish(1, "threshold", self.OUTCOME,
                               self.reveal, ID[1])
        self.assertEqual(result["status"], "published")
        self.assertEqual(board.reveals()["v1"]["reveal"], self.reveal)

    def test_malformed_signed_entry_takes_no_event_down(self):
        # H1's second half: one signed entry that is not the
        # reveal shape made reveals() raise for all events,
        # forever. Appended directly to the file here, past
        # publish, it quarantines alone -- and so does a fake
        # reveal in a squatted bare slot.
        board = self.board()
        board.publish(1, "threshold", self.OUTCOME, self.reveal,
                      ID[1])
        raw = bulletin_board.BulletinBoard.from_snapshot(
            ROSTER, board.context, board.snapshot())
        raw.post(7, "garbage", b"not json", ID[7])
        raw.post(7, "v1", et._canonical(
            {"v": 1, "path": "threshold", "outcome": self.OUTCOME,
             "reveal": {"event_id": "v1", "step": 20,
                        "secret": "11" * 32}}), ID[7])
        et._atomic_write(board.path,
                         et._canonical(raw.snapshot()) + b"\n")
        self.assertEqual(board.reveals()["v1"]["reveal"], self.reveal)
        quarantined = board.quarantined()
        self.assertEqual([q["author"] for q in quarantined], [7, 7])
        self.assertIn("not JSON", quarantined[0]["reason"])
        self.assertIn("slot is not bound", quarantined[1]["reason"])

    def test_observation_after_maturity_refuses(self):
        op = et.EarlyOperator.__new__(et.EarlyOperator)
        op.path, op.proposer_id, op.roster = "threshold", 1, ROSTER
        op.refusals, op._observations, op._proposal = [], {}, None
        op._candidates, op._evidence = [], []
        op._snap = {"burned": None}
        op.announcement = self.event.announcement
        op.event_id = "v1"
        op._clock = lambda: MAT + 30 * 86_400
        with self.assertRaises(et.EarlyTransportError) as caught:
            op._on_observation(3, {
                "v": 1, "type": "observation", "event_id": "v1",
                "outcome": self.OUTCOME,
                "observed_at": MAT + 30 * 86_400})
        self.assertIn("deadline", str(caught.exception))
        # The window itself: one TWAP hour past maturity, no more.
        self.assertEqual(
            et.event_deadline("threshold", op.announcement),
            MAT + 3_600)

    def test_poison_proposal_does_not_stand(self):
        # Proposer not in its own signer set: refused outright.
        # The residual this record named -- a poison proposal
        # including the proposer standing until restart, inbox and
        # equivocation forgotten across it -- is fixed with
        # persisted candidates and verified selection, evidenced
        # end to end in test_early_transport.py
        # (test_poison_proposal_and_evidence_survive_restart).
        op = et.EarlyOperator.__new__(et.EarlyOperator)
        op.path, op.proposer_id, op.roster = "threshold", 1, ROSTER
        op.refusals, op._observations, op._proposal = [], {}, None
        op._candidates, op._evidence = [], []
        op._snap = {"burned": None}
        op.announcement = self.event.announcement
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
