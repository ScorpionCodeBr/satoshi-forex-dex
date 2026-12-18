# C8 wiring: the keeper that broadcasts a public early reveal
# alone, waits for locktimes, no-ops in band, spends once, and
# names the cooperative successor without inventing a tail price.
import copy
import unittest

from prototype import early_keeper as ek
from prototype.oracle import cohort_attestation as cohort
from prototype.oracle import early_settlement as es
from prototype.oracle import frost

CREATED, MATURITY, TOTAL, FEE = 1_700_000_000, 1_700_604_800, 222_222, 200
STARTS, P0, MINT, SIGNERS = CREATED + 3_600, 9_000_000, 10_000, [1, 2, 3, 4, 5, 6]


class FakeActions:
    def __init__(self, lie=False):
        self.calls = []
        self.lie = lie

    def broadcast_early_cet(self, registration, completion):
        self.calls.append(completion)
        outputs = list(completion["expected_outputs_sats"])
        if self.lie:
            outputs[0] += 1
        return {"txid": "ab" * 32, "outputs_sats": outputs}


def threshold_rows():
    rows = []
    for step in es.trigger_steps("2x"):
        if step == 301:
            price, split = P0 // 2, (TOTAL, 0)
        elif step == 302:
            price = P0 * 2
            split = cohort.settle_sats(TOTAL, MINT, price)
        else:
            price = es._step_price_cents(P0, step, "2x")
            split = cohort.settle_sats(TOTAL, MINT, price)
        rows.append({"step": step, "price_cents": price,
                     "user_sats": split[0], "hp_sats": split[1]})
    return rows


class EarlyKeeperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.event = es.EarlyThresholdEvent(
            event_id="v-early", vault_id_hex="11" * 32, currency="USD",
            starts_at=STARTS, maturity=MATURITY, now=CREATED - 60)
        cls.signed = cls.event.sign_announcement(SIGNERS)
        cls.rows = threshold_rows()
        row = next(r for r in cls.rows if r["step"] == 20)
        shares = {i: cls.event.attestation_share(
            i, step=20, user_sats=row["user_sats"],
            hp_sats=row["hp_sats"], signer_ids=SIGNERS) for i in SIGNERS}
        cls.secret = cls.event.aggregate(
            shares, step=20, user_sats=row["user_sats"],
            hp_sats=row["hp_sats"])
        key = frost.dkg(es.THRESHOLD, es.PARTICIPANTS)
        cls.times = es.checkpoints_for_vault(CREATED, MATURITY)[:2]
        cls.events = [es.CohortCheckpointEvent(
            currency="USD", checkpoint=t, now=CREATED - 86_400,
            key_shares=key) for t in cls.times]
        cls.checkpoints = [
            (e.sign_announcement(SIGNERS),
             es.cohort_early_plan(e.announcement, P0, MINT, "2x"))
            for e in cls.events]

    def keeper(self, lie=False):
        actions = FakeActions(lie)
        return ek.EarlyKeeper(actions), actions

    def register_threshold(self, keeper):
        keeper.register_threshold(
            "v1", signed_announcement=self.signed, rows=self.rows,
            fee_sats=FEE, total_sats=TOTAL, root_id="v1")

    def register_cohort(self, keeper):
        keeper.register_cohort(
            "c1", checkpoints=self.checkpoints, fee_sats=FEE,
            total_sats=TOTAL, maturity=MATURITY, p0_cents=P0)

    def test_threshold_reveal_broadcasts_alone_and_names_successor(self):
        keeper, actions = self.keeper()
        self.register_threshold(keeper)
        reveal = {"event_id": "v-early", "step": 20, "secret": self.secret}
        wait = keeper.observe_threshold_reveal("v1", reveal, now=STARTS - 1)
        self.assertEqual(wait["action"], "wait_locktime")
        self.assertEqual(actions.calls, [])
        entry = keeper.observe_threshold_reveal("v1", reveal, now=STARTS + 7_200)
        self.assertEqual(entry["action"], "early_settlement")
        self.assertEqual(entry["outputs_sats"], [185_185, 37_037 - FEE])
        self.assertEqual(entry["successor"]["successor_id"], "v1#r1")
        self.assertEqual(entry["successor"]["kind"], "cooperative_roll")
        self.assertEqual(entry["successor"]["price_cents"], 5_400_000)
        self.assertEqual(len(actions.calls), 1)
        with self.assertRaises(ek.EarlyKeeperError):
            keeper.observe_threshold_reveal("v1", reveal, now=STARTS + 9_999)

    def test_forged_inband_and_lying_chain_refuse(self):
        keeper, actions = self.keeper()
        self.register_threshold(keeper)
        for reveal in (
                {"event_id": "v-early", "step": 100, "secret": self.secret},
                {"event_id": "v-early", "step": 19, "secret": self.secret},
                {"event_id": "other", "step": 20, "secret": self.secret}):
            with self.assertRaises(ek.EarlyKeeperError):
                keeper.observe_threshold_reveal("v1", reveal, now=STARTS + 1)
        self.assertEqual(actions.calls, [])
        keeper, _ = self.keeper(lie=True)
        self.register_threshold(keeper)
        with self.assertRaises(ek.EarlyKeeperError):
            keeper.observe_threshold_reveal(
                "v1", {"event_id": "v-early", "step": 20,
                       "secret": self.secret}, now=STARTS + 1)
        self.assertNotIn("early_settlement",
                         [e["action"] for e in keeper.journal])

    def test_registration_judges_the_plan(self):
        keeper, _ = self.keeper()
        with self.assertRaises(ek.EarlyKeeperError):
            keeper.register_threshold(
                "x", signed_announcement=self.signed,
                rows=self.rows[:-1], fee_sats=FEE, total_sats=TOTAL)
        broken = copy.deepcopy(self.checkpoints)
        broken[0][1][5]["locktime"] += 1
        with self.assertRaises(ek.EarlyKeeperError):
            keeper.register_cohort(
                "y", checkpoints=broken, fee_sats=FEE, total_sats=TOTAL,
                maturity=MATURITY, p0_cents=P0)

    def test_cohort_in_band_noop_then_tail_settles_priceless(self):
        keeper, actions = self.keeper()
        self.register_cohort(keeper)
        in_band = self.events[0].attest_bucket(
            cohort.bucket_for_price(P0), SIGNERS)
        entry = keeper.observe_checkpoint_reveal(
            "c1", in_band, now=self.times[0] + 60)
        self.assertEqual(entry["action"], "in_band_noop")
        self.assertEqual(actions.calls, [])
        deep = self.events[1].attest_bucket(
            cohort.bucket_for_price(2_700_000), SIGNERS)
        wait = keeper.observe_checkpoint_reveal(
            "c1", deep, now=self.times[1] - 1)
        self.assertEqual(wait["action"], "wait_locktime")
        entry = keeper.observe_checkpoint_reveal(
            "c1", deep, now=self.times[1] + 60)
        self.assertEqual(entry["outputs_sats"], [TOTAL - FEE])
        self.assertTrue(entry["tail"])
        self.assertEqual(entry["successor"]["kind"], "fresh_vault")
        self.assertIsNone(entry["successor"]["price_cents"])
        with self.assertRaises(ek.EarlyKeeperError):
            keeper.observe_checkpoint_reveal("c1", deep, now=self.times[1] + 120)

    def test_forged_digit_refuses(self):
        keeper, actions = self.keeper()
        self.register_cohort(keeper)
        # A reveal shape with secrets that attest nothing.
        reveal = {"event_id": self.events[0].announcement["event_id"],
                  "bucket": cohort.bucket_for_price(5_400_000),
                  "digit_secrets": ["11" * 32] * 7}
        with self.assertRaises(ek.EarlyKeeperError):
            keeper.observe_checkpoint_reveal("c1", reveal, now=self.times[0] + 1)
        self.assertEqual(actions.calls, [])


if __name__ == "__main__":
    unittest.main()
