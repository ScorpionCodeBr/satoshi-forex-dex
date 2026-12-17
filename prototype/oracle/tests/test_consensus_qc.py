import hashlib
import itertools
import random
import unittest

from prototype.oracle import consensus_qc as cq
from prototype.oracle import transport
from prototype.oracle.bip340 import pubkey_from_secret

SECRETS = {i: hashlib.sha256(f"sol10-op-{i}".encode()).digest()
           for i in range(1, 8)}
ROSTER = transport.Roster({i: pubkey_from_secret(s) for i, s in SECRETS.items()})
PRICES = {1: 9000000, 2: 9000100, 3: 8999900, 4: 9000200,
          5: 8999800, 6: 9100000, 7: 8900000}


def reports(tier="normal", seq=42, oids=range(1, 8)):
    return [cq.sign_report(ROSTER, SECRETS[i], "BTC/USD", seq, tier, i, PRICES[i])
            for i in oids]


class MedianTest(unittest.TestCase):
    def test_median_lower_properties(self):
        rng = random.Random(10)
        for _ in range(300):
            n = rng.choice([5, 6, 7])
            xs = [rng.randrange(1, 10**7) for _ in range(n)]
            m = cq.median_lower(xs)
            self.assertIn(m, xs)                      # never an average
            self.assertEqual(m, sorted(xs)[(n - 1) // 2])
            self.assertLessEqual(sum(x < m for x in xs), (n - 1) // 2)
            shuffled = xs[:]; rng.shuffle(shuffled)
            self.assertEqual(m, cq.median_lower(shuffled))
        self.assertEqual(3, cq.median_lower([6, 1, 5, 2, 4, 3]))  # n=6, idx2


class QCTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports = reports()

    def test_same_view_any_order_same_digest(self):
        base = cq.canonical_candidate(ROSTER, self.reports, "BTC/USD", 42, "normal")
        # q smallest operator ids, not "first arrivals"
        self.assertEqual([1, 2, 3, 4, 5],
                         [r["operator_id"] for r in base["reports"]])
        for perm in itertools.islice(itertools.permutations(self.reports), 0, 40, 7):
            qc = cq.canonical_candidate(ROSTER, list(perm), "BTC/USD", 42, "normal")
            self.assertEqual(base["digest"], qc["digest"])
            self.assertEqual(base["price_cents"], qc["price_cents"])

    def test_first_q_arrival_order_would_diverge(self):
        # The audit's literal rule, demonstrated unsound: two honest
        # arrival orders give two different QCs for one epoch.
        a = cq.build_qc(ROSTER, self.reports[:5], "BTC/USD", 42, "normal")
        b = cq.build_qc(ROSTER, self.reports[2:], "BTC/USD", 42, "normal")
        self.assertNotEqual(a["digest"], b["digest"])

    def test_finalize_thresholds_and_tamper(self):
        qc = cq.canonical_candidate(ROSTER, self.reports, "BTC/USD", 42, "normal")
        votes = [cq.sign_vote(ROSTER, SECRETS[i], i, qc) for i in range(1, 6)]
        self.assertEqual([1, 2, 3, 4, 5], cq.finalize(ROSTER, qc, votes)["voters"])
        with self.assertRaises(cq.ConsensusError):
            cq.finalize(ROSTER, qc, votes[:4])
        with self.assertRaises(cq.ConsensusError):   # duplicate voter != 5
            cq.finalize(ROSTER, qc, votes[:4] + [votes[0]])
        forged = dict(qc, price_cents=1)
        with self.assertRaises(cq.ConsensusError):
            cq.verify_qc(ROSTER, forged)

    def test_stress_needs_six_reports_and_six_votes(self):
        rs = reports("stress")
        qc = cq.canonical_candidate(ROSTER, rs, "BTC/USD", 42, "stress")
        self.assertEqual(6, len(qc["reports"]))
        votes = [cq.sign_vote(ROSTER, SECRETS[i], i, qc) for i in range(1, 7)]
        with self.assertRaises(cq.ConsensusError):
            cq.finalize(ROSTER, qc, votes[:5])
        self.assertEqual(6, len(cq.finalize(ROSTER, qc, votes)["voters"]))

    def test_vote_once_and_halt_evidence(self):
        a = cq.build_qc(ROSTER, self.reports[:5], "BTC/USD", 42, "normal")
        b = cq.build_qc(ROSTER, self.reports[2:], "BTC/USD", 42, "normal")
        ledger = cq.VoteOnceLedger()
        ledger.vote(ROSTER, SECRETS[3], 3, a)
        with self.assertRaises(cq.ConsensusError):
            ledger.vote(ROSTER, SECRETS[3], 3, b)   # honest path refuses
        # Byzantine bypass: both finalized => >=3 proven double-signers
        fa = cq.finalize(ROSTER, a, [cq.sign_vote(ROSTER, SECRETS[i], i, a)
                                     for i in range(1, 6)])
        fb = cq.finalize(ROSTER, b, [cq.sign_vote(ROSTER, SECRETS[i], i, b)
                                     for i in range(3, 8)])
        ev = cq.halt_evidence(ROSTER, fa, fb)
        self.assertTrue(ev["halt"])
        self.assertEqual([3, 4, 5], ev["double_signers"])
        self.assertEqual(3, ev["minimum_double_signers"])
        self.assertIsNone(cq.halt_evidence(ROSTER, fa, fa))

    def test_equivocation_and_wrong_round_refuse(self):
        bad = cq.sign_report(ROSTER, SECRETS[1], "BTC/USD", 42, "normal", 1, 1)
        with self.assertRaises(cq.ConsensusError):
            cq.canonical_candidate(ROSTER, self.reports + [bad],
                                   "BTC/USD", 42, "normal")
        with self.assertRaises(cq.ConsensusError):
            cq.canonical_candidate(ROSTER, self.reports, "BTC/USD", 43, "normal")


class RotationTest(unittest.TestCase):
    def test_quorum_rotation(self):
        new_secret = hashlib.sha256(b"sol10-new-key").digest()
        new_pub = pubkey_from_secret(new_secret)
        approvals = {i: cq.sign_rotation(ROSTER, SECRETS[i], 1, 7, new_pub)
                     for i in range(1, 6)}          # operator 7 lost its key
        pop = cq.sign_rotation(ROSTER, new_secret, 1, 7, new_pub)
        with self.assertRaises(cq.ConsensusError):  # 4 approvals: no hijack
            cq.apply_quorum_rotation(ROSTER, 1, 7, new_pub,
                                     dict(list(approvals.items())[:4]), pop)
        with self.assertRaises(cq.ConsensusError):  # no possession proof
            cq.apply_quorum_rotation(ROSTER, 1, 7, new_pub, approvals,
                                     approvals[1])
        successor = cq.apply_quorum_rotation(ROSTER, 1, 7, new_pub, approvals, pop)
        self.assertEqual(new_pub, successor.pubkeys[7])
        self.assertNotEqual(ROSTER.roster_id, successor.roster_id)
        with self.assertRaises(cq.ConsensusError):  # aliasing refused
            cq.apply_quorum_rotation(ROSTER, 1, 7, ROSTER.pubkeys[1],
                                     approvals, pop)


if __name__ == "__main__":
    unittest.main()
