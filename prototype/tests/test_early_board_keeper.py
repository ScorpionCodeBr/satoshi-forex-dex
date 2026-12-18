# Board polling, mempool watching and CPFP firing for the early
# keeper: the reveal comes from the authenticated board, never a
# caller's hand; a stuck settlement is bumped only through an
# output this watcher owns, inside its stated cap.
import os
import tempfile
import unittest

from prototype import early_board_keeper as ebk
from prototype import early_keeper as ek
from prototype.oracle import cohort_attestation as cohort
from prototype.oracle import early_settlement as es
from prototype.oracle import early_transport as et
from prototype.oracle import transport
from prototype.oracle.bip340 import pubkey_from_secret

CREATED, STARTS, MATURITY = 1_700_000_000, 1_700_003_600, 1_700_604_800
TOTAL, FEE, P0, MINT = 222_222, 200, 9_000_000, 10_000
SIGNERS = [1, 2, 3, 4, 5, 6]
IDENTITIES = {i: bytes([i * 7]) * 32 for i in range(1, 8)}
ROSTER = transport.Roster({i: pubkey_from_secret(s)
                           for i, s in IDENTITIES.items()})
SCRIPT = "5120" + "ab" * 32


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


class Actions:
    def __init__(self, status="mempool"):
        self.calls = []
        self.bumps = []
        self.status = status

    def broadcast_early_cet(self, registration, completion):
        self.calls.append(completion)
        return {"txid": "ab" * 32,
                "outputs_sats": completion["expected_outputs_sats"]}

    def tx_status(self, txid):
        return self.status

    def broadcast_cpfp(self, bump):
        self.bumps.append(bump)
        return {"txid": "ef" * 32}


class EarlyBoardKeeperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.event = es.EarlyThresholdEvent(
            event_id="v-early", vault_id_hex="11" * 32, currency="USD",
            starts_at=STARTS, maturity=MATURITY, now=CREATED)
        cls.signed = cls.event.sign_announcement(SIGNERS)
        cls.rows = threshold_rows()
        cls.row = next(r for r in cls.rows if r["step"] == 20)
        shares = {i: cls.event.attestation_share(
            i, step=20, user_sats=cls.row["user_sats"],
            hp_sats=cls.row["hp_sats"], signer_ids=SIGNERS)
            for i in SIGNERS}
        cls.secret = cls.event.aggregate(
            shares, step=20, user_sats=cls.row["user_sats"],
            hp_sats=cls.row["hp_sats"])

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="early-board-keeper-")
        self.board = et.BoardFile(
            ROSTER, os.path.join(self.dir, "board.json"),
            announcements=[("threshold", self.signed)])

    def poller(self, actions=None, cpfp=None, **kw):
        actions = actions or Actions()
        keeper = ek.EarlyKeeper(actions)
        keeper.register_threshold(
            "v1", signed_announcement=self.signed, rows=self.rows,
            fee_sats=FEE, total_sats=TOTAL, root_id="v1")
        poller = ebk.BoardPoller(self.board, keeper, actions, **kw)
        poller.watch("v1", "threshold", ["v-early"], cpfp=cpfp)
        return poller, actions, keeper

    def publish(self, secret=None):
        self.board.publish(
            1, "threshold",
            {"step": 20, "user_sats": self.row["user_sats"],
             "hp_sats": self.row["hp_sats"]},
            {"event_id": "v-early", "step": 20,
             "secret": secret or self.secret}, IDENTITIES[1])

    def cpfp(self, **over):
        config = {"owner": "user", "vout": 0,
                  "script_pubkey_hex": SCRIPT,
                  "destination_script_hex": SCRIPT,
                  "target_sat_per_vb": 20, "max_bump_fee_sats": 20_000,
                  "parent_fee_sats": FEE, "parent_vsize": 154,
                  "parent_fee_payer": "hp", "stuck_seconds": 600}
        config.update(over)
        return config

    def test_poll_waits_for_locktime_then_settles_once(self):
        poller, actions, _ = self.poller()
        self.assertEqual(poller.poll_once(now=STARTS - 100), [])
        self.publish()
        records = poller.poll_once(now=STARTS - 1)
        self.assertEqual([r["action"] for r in records],
                         ["waiting_locktime"])
        self.assertEqual(actions.calls, [])
        self.assertEqual(poller.poll_once(now=STARTS - 1), [])
        records = poller.poll_once(now=STARTS + 60)
        self.assertEqual([r["action"] for r in records],
                         ["early_settlement"])
        self.assertEqual(len(actions.calls), 1)
        self.assertEqual(poller.poll_once(now=STARTS + 120), [])
        self.assertEqual(len(actions.calls), 1)

    def test_signed_but_forged_reveal_refused_without_a_slot(self):
        # An operator identity signs it; the secret attests
        # nothing, so the board refuses it against the pinned
        # announcement and burns no slot (H1) -- the honest reveal
        # that follows still settles, where the squatted slot used
        # to kill the event forever.
        poller, actions, _ = self.poller()
        with self.assertRaises(et.EarlyTransportError):
            self.publish(secret="aa" * 32)
        self.assertEqual(poller.poll_once(now=STARTS + 60), [])
        self.publish()
        records = poller.poll_once(now=STARTS + 120)
        self.assertEqual([r["action"] for r in records],
                         ["early_settlement"])
        self.assertEqual(len(actions.calls), 1)

    def test_stuck_settlement_bumped_inside_the_cap(self):
        poller, actions, _ = self.poller(cpfp=self.cpfp())
        self.publish()
        poller.poll_once(now=STARTS + 60)
        self.assertEqual(poller.poll_once(now=STARTS + 300), [])
        records = poller.poll_once(now=STARTS + 60 + 600)
        self.assertEqual([r["action"] for r in records], ["cpfp_fired"])
        self.assertEqual(len(actions.bumps), 1)
        bump = actions.bumps[0]
        self.assertGreaterEqual(bump["package_sat_per_vb"], 20)
        self.assertLessEqual(bump["child_fee_sats"], 20_000)
        self.assertEqual(bump["bumper"], "user")
        self.assertEqual(poller.poll_once(now=STARTS + 9_999), [])
        self.assertEqual(len(actions.bumps), 1)   # fired once

    def test_cap_refusal_is_recorded_never_shrunk(self):
        poller, actions, _ = self.poller(
            cpfp=self.cpfp(max_bump_fee_sats=100))
        self.publish()
        poller.poll_once(now=STARTS + 60)
        records = poller.poll_once(now=STARTS + 660)
        self.assertEqual([r["action"] for r in records],
                         ["cpfp_refused"])
        self.assertIn("cap", records[0]["error"])
        self.assertEqual(actions.bumps, [])

    def test_confirmed_settlement_needs_no_bump(self):
        poller, actions, _ = self.poller(
            Actions(status="confirmed"), cpfp=self.cpfp())
        self.publish()
        records = poller.poll_once(now=STARTS + 60)
        self.assertIn("settlement_confirmed",
                      [r["action"] for r in records])
        self.assertEqual(poller.poll_once(now=STARTS + 99_999), [])
        self.assertEqual(actions.bumps, [])

    def test_unreadable_board_alerts_after_the_stated_silence(self):
        alerts = []

        class Broken:
            def reveals(self):
                raise et.EarlyTransportError("board chain does not "
                                             "verify")

        keeper = ek.EarlyKeeper(Actions())
        poller = ebk.BoardPoller(Broken(), keeper, Actions(),
                                 alert=alerts.append,
                                 board_silence_seconds=3_600)
        self.assertEqual(
            poller.poll_once(now=STARTS)[0]["action"],
            "board_unreadable")
        self.assertEqual(alerts, [])
        poller.poll_once(now=STARTS + 3_600)
        self.assertEqual(len(alerts), 1)
        poller.poll_once(now=STARTS + 7_200)
        self.assertEqual(len(alerts), 1)    # alerted once, not spam


if __name__ == "__main__":
    unittest.main()
