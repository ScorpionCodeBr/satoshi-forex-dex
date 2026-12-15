# Offline tests for the emulated carrier (carrier.py): phase
# deadlines on a virtual clock, deterministic fault injection
# (delay/reorder, drop, duplicate, partition), liveness reports,
# and the full tier lifecycle running over it instead of the
# instant in-order harness delivery.

import unittest

from prototype.oracle import carrier, threshold_dlc as td
from prototype.oracle.tests.test_tier_operator import (
    HP_SATS, STEP, TERMS, USER_SATS, Harness,
    deterministic_coeffs)


def run_dkg_over_carrier(h, c, prefix):
    ops = h.ops
    reports = []
    reports.append(c.run_phase(
        f"{prefix}-commitment", 10,
        {i: (lambda op=op: getattr(
            op, f"{prefix}_broadcast_commitment")())
         for i, op in ops.items()},
        close={i: (lambda op=op: getattr(
            op, f"{prefix}_close_commitment_phase")())
               for i, op in ops.items()}))
    reports.append(c.run_phase(
        f"{prefix}-shares", 10,
        {i: (lambda op=op: [env for _, env in getattr(
            op, f"{prefix}_send_shares")()])
         for i, op in ops.items()}))
    reports.append(c.run_phase(
        f"{prefix}-complaints", 10,
        {i: (lambda op=op: getattr(
            op, f"{prefix}_close_share_phase")())
         for i, op in ops.items()},
        close={i: (lambda op=op: getattr(
            op, f"{prefix}_close_complaint_phase")())
               for i, op in ops.items()}))
    reports.append(c.run_phase(
        f"{prefix}-responses", 10,
        {i: (lambda op=op: getattr(
            op, f"{prefix}_respond_to_complaints")())
         for i, op in ops.items()},
        close={i: (lambda op=op: getattr(
            op, f"{prefix}_close_response_phase")())
               for i, op in ops.items()}))
    return reports


def ready_over_carrier(h, c):
    run_dkg_over_carrier(h, c, "key")
    for op in h.ops.values():
        op.finalize_key()
    nonce_coeffs = deterministic_coeffs(
        h.threshold, td.PARTICIPANTS, 20_000)
    for i, op in h.ops.items():
        op.begin_event(nonce_coeffs=nonce_coeffs[i], **TERMS)
    run_dkg_over_carrier(h, c, "event")
    return {i: op.finalize_event() for i, op in h.ops.items()}


class FakeOperator:
    def __init__(self, fail=False):
        self.received = []
        self.fail = fail

    def receive(self, env):
        if self.fail:
            raise ValueError("refused by test operator")
        self.received.append(env)
        return {"status": "accepted", "kind": env.get("kind"),
                "sender": env.get("sender")}


def fake_env(sender, recipient, kind="sign_share"):
    return {"sender": sender, "recipient": recipient, "kind": kind}


class CarrierUnitTest(unittest.TestCase):
    def test_delay_reorder_duplicate_drop_and_refusal(self):
        ops = {i: FakeOperator(fail=(i == 3)) for i in (1, 2, 3)}
        c = carrier.EmulatedCarrier(
            ops, delays={(1, 2): 5, (1, 3): 1},
            duplicate_links=[(1, 2)])
        receipt = c.submit(fake_env(1, 0))  # broadcast
        self.assertEqual(
            [d["fate"] for d in receipt["deliveries"]],
            ["scheduled", "scheduled", "scheduled"])
        made = c.advance(to=10)
        # Recipient 3 (delay 1, refuses) lands before recipient 2
        # (delay 5, duplicated): reorder + duplicate + refusal
        # logged, and the refusal blocks nobody.
        self.assertEqual(
            [(e["recipient"], e["status"]) for e in made],
            [(3, "refused"), (2, "accepted"), (2, "accepted")])
        self.assertEqual(len(ops[2].received), 2)
        live = c.liveness()
        self.assertEqual(live[1]["submitted"], 1)
        self.assertEqual(live[2]["delivered"], 2)
        self.assertEqual(live[3]["refused"], 1)

        c2 = carrier.EmulatedCarrier(
            {i: FakeOperator() for i in (1, 2)},
            drop_links=[(1, 2)])
        report = c2.run_phase(
            "only", 5, {1: lambda: fake_env(1, 2)})
        self.assertEqual(report["dropped"], [(1, 2, "sign_share")])
        self.assertEqual(report["silent"], [2])
        self.assertEqual(report["delivered"], 0)
        self.assertEqual(c2.liveness()[2]["dropped_to"], 1)

    def test_partition_hold_heal_and_timed_partition(self):
        ops = {i: FakeOperator() for i in (1, 2, 3)}
        c = carrier.EmulatedCarrier(ops)
        c.partition([{1, 2}, {3}])
        receipt = c.submit(fake_env(1, 0))
        fates = {d["recipient"]: d["fate"]
                 for d in receipt["deliveries"]}
        self.assertEqual(fates, {2: "scheduled", 3: "held"})
        c.run_until_idle()
        self.assertEqual(len(ops[2].received), 1)
        self.assertEqual(len(ops[3].received), 0)
        self.assertEqual(c.pending, 1)
        c.heal()
        c.run_until_idle()
        self.assertEqual(len(ops[3].received), 1)

        c.partition([{1}, {2, 3}], until=c.now + 7)
        c.submit(fake_env(1, 2))
        c.advance(seconds=6)
        self.assertEqual(len(ops[2].received), 1)  # still held back
        c.advance(seconds=1)
        self.assertEqual(len(ops[2].received), 2)  # healed at until

    def test_clock_and_routing_refusals(self):
        ops = {i: FakeOperator() for i in (1, 2)}
        c = carrier.EmulatedCarrier(ops)
        c.advance(seconds=3)
        with self.assertRaises(carrier.CarrierError):
            c.advance(to=2)  # clock never goes back
        with self.assertRaises(carrier.CarrierError):
            c.submit(fake_env(9, 2))  # unknown sender
        with self.assertRaises(carrier.CarrierError):
            c.submit(fake_env(1, 1))  # directed to self
        with self.assertRaises(carrier.CarrierError):
            c.begin_phase("bad", 0)
        c.begin_phase("open", 5)
        with self.assertRaises(carrier.CarrierError):
            c.begin_phase("nested", 5)
        c.end_phase()
        with self.assertRaises(carrier.CarrierError):
            c.end_phase()  # nothing open
        with self.assertRaises(carrier.CarrierError):
            c.partition([{1}, {1, 2}])  # operator in two groups


class LifecycleOverCarrierTest(unittest.TestCase):
    def test_full_lifecycle_with_delay_duplicate_reorder(self):
        h = Harness()
        c = carrier.EmulatedCarrier(
            h.ops,
            delays=lambda s, r, env: (s * 7 + r * 3) % 5,
            duplicate_links=[(2, 5), (6, 1), (3, 4)])
        announcements = ready_over_carrier(h, c)
        self.assertEqual(
            len({a["nonce_pubkey"]
                 for a in announcements.values()}), 1)
        ann = announcements[1]

        signers = [1, 2, 3, 4, 5]
        c.run_phase(
            "sign-commitments", 10,
            {i: (lambda op=op: op.open_announcement_signing(
                signers)) for i, op in h.ops.items()})
        report = c.run_phase(
            "sign-shares", 10,
            {i: (lambda op=h.ops[i]:
                 op.announcement_share_envelope())
             for i in signers})
        # Non-signers are silent in the share phase and named;
        # the threshold still signs -- silence is reported, and
        # 5-of-7 liveness does not need all seven.
        self.assertEqual(report["silent"], [6, 7])
        self.assertEqual(report["submitted_by"], signers)
        signed = h.ops[7].aggregate_announcement()
        self.assertEqual(td.verify_signed_announcement(signed), [])
        for op in h.ops.values():
            op.aggregate_announcement()

        c.run_phase(
            "attest", 10,
            {i: (lambda op=op: op.open_attestation(
                step=STEP, user_sats=USER_SATS, hp_sats=HP_SATS,
                signer_ids=[3, 4, 5, 6, 7]))
             for i, op in h.ops.items()})
        secret = h.ops[1].aggregate_attestation()
        self.assertTrue(td.verify_attestation(
            ann, secret, step=STEP, user_sats=USER_SATS,
            hp_sats=HP_SATS))
        # Duplicates arrived and were idempotent; nothing refused,
        # nothing late, every operator seen submitting.
        self.assertTrue(any(e["status"] == "duplicate"
                            for e in c.log))
        self.assertFalse(any(e["status"] == "refused"
                             for e in c.log))
        self.assertFalse(any(e["late"] for e in c.log))
        self.assertTrue(all(s["submitted"] > 0
                            for s in c.liveness().values()))
        self.assertEqual(c.pending, 0)

    def test_missed_deadline_is_named_and_diverges_visibly(self):
        h = Harness()
        # Dealer 7's event-nonce commitment to operator 1 takes
        # 25s; the commitment phase window is 10s.
        seen = {"commitments_7_to_1": 0}

        def delays(sender, recipient, env):
            # Fast in the key ceremony; slow in the event DKG.
            if sender == 7 and recipient == 1 \
                    and env.get("kind") == "dkg_commitment":
                seen["commitments_7_to_1"] += 1
                if seen["commitments_7_to_1"] > 1:
                    return 25
            return 0
        c = carrier.EmulatedCarrier(h.ops, delays=delays)
        run_dkg_over_carrier(h, c, "key")
        for op in h.ops.values():
            op.finalize_key()
        nonce_coeffs = deterministic_coeffs(
            h.threshold, td.PARTICIPANTS, 20_000)
        for i, op in h.ops.items():
            op.begin_event(nonce_coeffs=nonce_coeffs[i], **TERMS)
        reports = run_dkg_over_carrier(h, c, "event")
        commitment = reports[0]
        # The report names the exact delivery that missed the
        # deadline; nobody was silent, the carrier was slow.
        self.assertEqual(commitment["silent"], [])
        self.assertEqual(
            [(d["sender"], d["recipient"], d["kind"])
             for d in commitment["late_pending"]],
            [(7, 1, "dkg_commitment")])
        announcements = {i: op.finalize_event()
                         for i, op in h.ops.items()}
        # Operator 1 disqualified dealer 7 at its deadline, so
        # its announcement diverges visibly instead of silently
        # agreeing on a different nonce key.
        self.assertNotEqual(announcements[1]["nonce_pubkey"],
                            announcements[2]["nonce_pubkey"])
        # The late envelope lands during a later phase window,
        # logged late against its own deadline, and does not
        # resurrect the dealer operator 1 already disqualified.
        late = [e for e in c.log if e["late"]]
        self.assertEqual(len(late), 1)
        self.assertEqual((late[0]["sender"], late[0]["recipient"]),
                         (7, 1))


if __name__ == "__main__":
    unittest.main()
