# A14: oracle price-round liveness under fault (liveness.py),
# measured through scripts/oracle_liveness_harness.py so the tests
# and the published numbers are the same execution, never two
# copies that drift. Emulated carrier, virtual clock (12 phases of
# 10); real consensus_qc signatures throughout. The exhaustive
# sweeps here are the harness --quick set; the full harness adds
# stress bipartitions, every single dropped link and seeded random
# drop graphs.
#
# The bound under test: a normal round finalizes whenever five
# honest live relaying operators are mutually reachable through
# live honest operators over non-dropped links whose delay fits
# the phase window (six for stress), reports present at
# dissemination start; outside it, fail-closed, never two prices
# (liveness.run_round raises on two finalized digests, so every
# case below also asserts safety by construction).
#
# Test only. No mainnet keys, no real funds.

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]
                       / "scripts"))
import oracle_liveness_harness as h  # noqa: E402


class LivenessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = h.measure(quick=True)

    def test_healthy_both_tiers(self):
        for tier in ("normal", "stress"):
            r = self.m["healthy"][tier]
            self.assertEqual(r["finalized_by"], list(range(1, 8)))
            self.assertEqual(r["price_cents"], 9000000)
            self.assertEqual(r["first_finalized_at"], 70)
            self.assertEqual(r["phases"], 12)

    def test_crash_boundaries_exhaustive(self):
        # Every dead set at and past each tier's threshold.
        self.assertEqual(
            [(c["tier"], c["dead"], c["finalized"], c["cases"])
             for c in self.m["crashes"]],
            [("normal", 2, 21, 21), ("normal", 3, 0, 35),
             ("stress", 1, 7, 7), ("stress", 2, 0, 21)])

    def test_bipartitions_normal_exhaustive(self):
        b = self.m["bipartitions"][0]
        self.assertEqual(b["cases"], 63)
        # Majority side finalizes iff it holds the threshold; the
        # minority never does, and 4/3 finalizes nothing.
        self.assertEqual(b["shapes"]["6/1"],
                         {"cases": 7, "finalized": 7,
                          "wrong_side": 0})
        self.assertEqual(b["shapes"]["5/2"],
                         {"cases": 21, "finalized": 21,
                          "wrong_side": 0})
        self.assertEqual(b["shapes"]["4/3"],
                         {"cases": 35, "finalized": 0,
                          "wrong_side": 0})

    def test_timed_partition_recovery(self):
        t = self.m["timed_partition_4_3"]
        # A 4/3 partition healing by the vote (t=60) finalizes;
        # one virtual second later the round is lost, fail-closed.
        self.assertEqual(t["heals_at_30"]["finalized_by"],
                         list(range(1, 8)))
        self.assertEqual(t["heals_at_60"]["finalized_by"],
                         list(range(1, 8)))
        self.assertEqual(t["heals_at_61"]["finalized_by"], [])

    def test_ring_needs_the_full_flood(self):
        t = self.m["topologies"]
        # Six report phases realise the ring's reachability; four
        # or five leave divergent views and finalize nothing. This
        # is why the schedule is n-1, measured, not asserted.
        self.assertEqual(t["ring_6_report_rounds"]["finalized_by"],
                         list(range(1, 8)))
        self.assertEqual(t["ring_6_report_rounds"]["distinct_votes"],
                         1)
        for rounds in (4, 5):
            r = t[f"ring_{rounds}_report_rounds"]
            self.assertEqual(r["finalized_by"], [])
            self.assertGreater(r["distinct_votes"], 1)
        self.assertEqual(t["ring_minus_one_link"]["finalized_by"],
                         [])
        self.assertEqual(t["core5_isolated2"]["finalized_by"],
                         [1, 2, 3, 4, 5])

    def test_delay_boundary(self):
        d = self.m["delays"]
        self.assertTrue(d["ring_hop_10"]["finalized"])   # fits phase
        self.assertFalse(d["ring_hop_11"]["finalized"])  # breaks it
        self.assertTrue(d["uniform_60"]["finalized"])
        self.assertFalse(d["uniform_61"]["finalized"])
        self.assertEqual(d["reorder_and_duplicates"]["finalized_by"],
                         list(range(1, 8)))

    def test_slow_operator_at_threshold(self):
        s = self.m["slow_and_forged"]
        self.assertEqual(s["slow5_delay_10"]["finalized_by"],
                         [1, 2, 3, 4, 5])
        self.assertEqual(s["slow5_delay_50"]["finalized_by"],
                         [1, 2, 3, 4, 5])
        self.assertEqual(s["slow5_delay_50"]["first_finalized_at"],
                         110)
        self.assertEqual(s["slow5_delay_61"]["finalized_by"], [])
        self.assertEqual(s["slow5_delay_61"]["votes"], 0)

    def test_equivocation_excluded_not_obeyed(self):
        e = self.m["equivocation"]
        # The raw rule refuses the whole candidate on ONE
        # equivocator -- the defect this session fixes.
        self.assertIn("refused", e["raw_rule_one_equivocator"])
        self.assertEqual(e["normal_2"]["finalized_by"],
                         [1, 2, 3, 4, 5])
        self.assertEqual(e["normal_2"]["excluded"], [6, 7])
        self.assertEqual(e["normal_2"]["price_cents"], 9000000)
        self.assertEqual(e["normal_3"]["finalized_by"], [])
        self.assertEqual(e["stress_1"]["finalized_by"],
                         [1, 2, 3, 4, 5, 6])
        self.assertEqual(e["stress_2"]["finalized_by"], [])
        # Adaptive late injection: honest limit, fail-closed at
        # threshold, survives with one spare operator.
        self.assertEqual(
            e["late_injection_at_threshold"]["finalized_by"], [])
        self.assertEqual(
            e["late_injection_one_spare"]["finalized_by"],
            [1, 2, 3, 4, 5, 6])
        self.assertEqual(e["forged_report"]["rejected_by_1"], 1)

    def test_forged_ballot_cannot_poison_finalization(self):
        f = self.m["slow_and_forged"]["forged_ballot"]
        self.assertEqual(f["rejected_by_1"], 1)
        self.assertEqual(f["finalized_by"], list(range(1, 8)))
        self.assertEqual(f["price_cents"], 9000000)

    def test_split_vote_recovers_next_sequence_only(self):
        s = self.m["split_vote"]
        self.assertEqual(s["one_phase"]["finalized_by"], [])
        self.assertEqual(s["one_phase"]["distinct_votes"], 2)
        # Vote-once makes the split sequence permanently stuck,
        # even healed; recovery is the next sequence.
        self.assertEqual(s["same_sequence_after_heal"]
                         ["finalized_by"], [])
        self.assertEqual(s["next_sequence"]["finalized_by"],
                         list(range(1, 8)))
        self.assertEqual(s["full_schedule_same_graph"]
                         ["finalized_by"], list(range(1, 8)))

    def test_random_drop_graphs_sufficient_condition(self):
        r = h.random_drops(cases=12)
        self.assertEqual(r["cases"], 12)
        self.assertEqual(r["bound_applied"], r["bound_finalized"])


if __name__ == "__main__":
    unittest.main()
