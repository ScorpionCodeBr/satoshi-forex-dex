# A15 sub-items 3 and 4: driver cohort choice pinning
# cohort_set_id (cohort_driver.py, wired into wp5.py) and
# per-operator transport of the cohort event over the section 31
# leaderless flood (oracle/cohort_transport.py). One shared
# fixture because threshold DKGs in pure Python are the slow
# part: the real cohort, a second signed pair for the same
# cohort under the same tier keys (equivocation), last week's
# cohort (replay), and a wholesale attacker's cohort under
# unpinned keys. Emulation in one process, labelled as such in
# both modules; every signature and secret is real.

import copy
import json
import tempfile
import unittest
from pathlib import Path

from prototype import cohort_driver as cd
from prototype import wp5
from prototype.oracle import cohort_attestation as cohort
from prototype.oracle import cohort_transport as ct
from prototype.oracle import threshold_cohort as tc

NOW = 1_799_000_000
DAY = 86_400
MATURITY = tc.cohort_maturity_for_mint(NOW)
BUCKET = cohort.bucket_for_price(9_450_000)
FIXTURE = {}


def _signed(events):
    return {"normal": tc.sign_announcement(events["normal"],
                                           [1, 2, 3, 4, 5]),
            "stress": tc.sign_announcement(events["stress"],
                                           [1, 2, 3, 4, 5, 6])}


def _reveal(events, tier, bucket):
    ids = [1, 2, 3, 4, 5] if tier == "normal" else [1, 2, 3, 4, 5, 6]
    ev = events[tier]
    shares = {i: ev.participants[i].cohort_share(
        ev.announcement, bucket=bucket, signer_ids=ids) for i in ids}
    secret = tc.aggregate_attestation(
        ev.announcement, shares, bucket=bucket,
        verification_shares=ev.verification_shares())
    anns = {t: e.announcement for t, e in events.items()}
    return tc.make_reveal(anns, tier, bucket, secret)


def fixture():
    if FIXTURE:
        return FIXTURE
    events = tc.make_cohort_set(currency="USD", maturity=MATURITY,
                                now=MATURITY - 9 * DAY)
    keys = {t: e._key_shares for t, e in events.items()}
    second = tc.make_cohort_set(currency="USD", maturity=MATURITY,
                                now=MATURITY - 9 * DAY,
                                key_shares=keys)
    old = tc.make_cohort_set(currency="USD",
                             maturity=MATURITY - 7 * DAY,
                             now=MATURITY - 16 * DAY, key_shares=keys)
    attacker = tc.make_cohort_set(currency="USD", maturity=MATURITY,
                                  now=MATURITY - 9 * DAY)
    pristine = copy.deepcopy(events)   # unburned shares, for the
    # Byzantine second reveal and the outside-band bucket
    FIXTURE.update(
        events=events, second=second, old=old,
        signed=_signed(events), signed_second=_signed(second),
        signed_old=_signed(old), signed_attacker=_signed(attacker),
        tier_pubkeys={t: e.announcement["oracle_pubkey"]
                      for t, e in events.items()},
        reveal_normal=_reveal(events, "normal", BUCKET),
        reveal_stress=_reveal(events, "stress", BUCKET),
        reveal_other_bucket=_reveal(copy.deepcopy(pristine),
                                    "normal", BUCKET + 3),
        reveal_outside=_reveal(copy.deepcopy(pristine), "normal",
                               cohort.bucket_for_price(2_000_000)),
        reveal_second_set=_reveal(second, "normal", BUCKET))
    FIXTURE["pin"] = cd.choose_cohort(
        [FIXTURE["signed"]], vault_key="USD", currency="USD",
        now=NOW, tier_pubkeys=FIXTURE["tier_pubkeys"])
    return FIXTURE


class ScheduleTest(unittest.TestCase):
    def test_fundable_maturity_is_not_the_announcement_agenda(self):
        # Regression: agenda() claimed a 7-day vault funded today
        # finds its maturity on it; every agenda maturity is 8-9+
        # days out. The fundable cohort was announced yesterday.
        agenda = [a["maturity"] for a in tc.agenda("USD", NOW)]
        self.assertNotIn(MATURITY, agenda)
        self.assertEqual(MATURITY % DAY, 0)
        self.assertTrue(7 * DAY <= MATURITY - NOW < 8 * DAY)
        self.assertLessEqual(MATURITY - 8 * DAY, NOW)
        midnight = NOW // DAY * DAY
        self.assertEqual(tc.cohort_maturity_for_mint(midnight),
                         midnight + 7 * DAY)
        self.assertEqual(tc.cohort_maturity_for_mint(midnight + 1),
                         midnight + 8 * DAY)
        for now in (midnight, midnight + 1, midnight + 43_200,
                    midnight + DAY - 1):
            m = tc.cohort_maturity_for_mint(now)
            self.assertTrue(7 * DAY <= m - now < 8 * DAY)


class DriverChoiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = fixture()

    def choose(self, candidates, **kw):
        return cd.choose_cohort(
            candidates, vault_key="USD",
            currency=kw.get("currency", "USD"), now=NOW,
            tier_pubkeys=self.f["tier_pubkeys"])

    def test_choose_pins_the_set_and_dedupes(self):
        pin = self.choose([self.f["signed"],
                           copy.deepcopy(self.f["signed"])])
        self.assertEqual(pin, self.f["pin"])
        self.assertEqual(pin["maturity"], MATURITY)
        self.assertEqual(pin["cohort_set_id"], tc.cohort_set_id(
            {t: s["announcement"]
             for t, s in self.f["signed"].items()}))
        self.assertNotIn("vault_id", json.dumps(
            pin["signed_announcements"]))

    def test_refusals_by_name(self):
        f = self.f
        late = copy.deepcopy(f["signed"])
        late["normal"]["announcement"]["announced_at"] = \
            MATURITY - DAY
        riding = copy.deepcopy(f["signed"])
        riding["stress"]["announcement"]["vault_id"] = "00" * 32
        inconsistent = {"normal": f["signed"]["normal"],
                        "stress": f["signed_old"]["stress"]}
        cases = [
            ([late], {}, "less than 8 days"),
            ([f["signed"]], {"currency": "EUR"}, "is not the vault's"),
            ([f["signed_old"]], {}, "not the cohort this mint"),
            ([riding], {}, "fields"),
            ([inconsistent], {}, "tiers disagree"),
            # Valid schedule, valid FROST signatures, attacker's
            # keys: only the pinned tier keys catch this one.
            ([f["signed_attacker"]], {}, "not the pinned"),
            ([f["signed"], f["signed_second"]], {}, "equivocation"),
            ([], {}, "does not fall back"),
        ]
        for candidates, kw, needle in cases:
            with self.subTest(needle=needle):
                with self.assertRaises(cd.CohortDriverError) as ctx:
                    self.choose(candidates, **kw)
                self.assertIn(needle, str(ctx.exception))

    def test_journal_replay_and_tampering(self):
        f = self.f
        journal = cd.CohortPinJournal()
        journal.record(f["pin"], f["tier_pubkeys"])
        journal.record(copy.deepcopy(f["pin"]), f["tier_pubkeys"])
        self.assertEqual(len(journal), 1)   # idempotent re-pin
        other = cd.choose_cohort(
            [f["signed_second"]], vault_key="USD", currency="USD",
            now=NOW, tier_pubkeys=f["tier_pubkeys"])
        with self.assertRaises(cd.CohortDriverError):
            journal.record(other, f["tier_pubkeys"])
        loaded = cd.CohortPinJournal.from_dict(
            json.loads(json.dumps(journal.to_dict())),
            f["tier_pubkeys"])
        self.assertEqual(loaded.pin("USD"), f["pin"])

        def tampered(mutate, rehash=False):
            data = json.loads(json.dumps(journal.to_dict()))
            mutate(data["entries"][0])
            if rehash:   # attacker with the code, not just an editor
                data["entries"][0]["entry_hash"] = \
                    cd._entry_hash(data["entries"][0])
            return data

        edits = [
            lambda e: e.update(cohort_set_id="00" * 32),
            lambda e: e.update(minted_at=NOW - 7 * DAY),
            lambda e: e.update(leverage_class="3x"),
            lambda e: e["signed_announcements"].update(
                normal=f["signed_second"]["normal"]),
            lambda e: e.update(
                signed_announcements=copy.deepcopy(
                    f["signed_second"]),
                cohort_set_id=tc.cohort_set_id(
                    {t: s["announcement"] for t, s in
                     f["signed_second"].items()})),
        ]
        # The last edit is a consistent second cohort: the chain
        # hash is the only thing between it and a swapped pin, so
        # it must fail un-rehashed; the rest must fail even
        # rehashed, because the pin is re-judged, not just hashed.
        for index, edit in enumerate(edits):
            with self.subTest(edit=index):
                with self.assertRaises(cd.CohortDriverError):
                    cd.CohortPinJournal.from_dict(
                        tampered(edit), f["tier_pubkeys"])
                if index < len(edits) - 1:
                    with self.assertRaises(cd.CohortDriverError):
                        cd.CohortPinJournal.from_dict(
                            tampered(edit, rehash=True),
                            f["tier_pubkeys"])

    def test_reveal_acceptance(self):
        f = self.f
        settled = cd.accept_reveal(
            f["pin"], f["reveal_normal"],
            tier_pubkeys=f["tier_pubkeys"], p0_cents=9_000_000,
            mint_cents=10_000)
        self.assertTrue(settled["settled"])
        self.assertEqual(settled["bucket"], BUCKET)
        self.assertEqual(settled["user_sats"] + settled["hp_sats"],
                         222_222)
        outside = cd.accept_reveal(
            f["pin"], f["reveal_outside"],
            tier_pubkeys=f["tier_pubkeys"], p0_cents=9_000_000,
            mint_cents=10_000)
        # Outside the band settles at the clamp since the
        # cohort-tail council: the whole total to the user,
        # never the refund fallback this reveal used to prove.
        self.assertTrue(outside["settled"])
        self.assertEqual(outside["user_sats"], 222_222)
        self.assertEqual(outside["hp_sats"], 0)
        # A real secret, for the second signed pair: not this pin.
        with self.assertRaises(cd.CohortDriverError) as ctx:
            cd.accept_reveal(f["pin"], f["reveal_second_set"],
                             tier_pubkeys=f["tier_pubkeys"],
                             p0_cents=9_000_000, mint_cents=10_000)
        self.assertIn("cohort_set_id", str(ctx.exception))
        relabelled = dict(f["reveal_normal"], bucket=BUCKET + 1)
        with self.assertRaises(cd.CohortDriverError):
            cd.accept_reveal(f["pin"], relabelled,
                             tier_pubkeys=f["tier_pubkeys"],
                             p0_cents=9_000_000, mint_cents=10_000)


class TransportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = fixture()

    def run_session(self, **kw):
        f = self.f
        kw.setdefault("seeded_announcements",
                      {1: [f["signed"]["normal"]],
                       2: [f["signed"]["stress"]]})
        kw.setdefault("seeded_reveals", {3: [f["reveal_normal"],
                                             f["reveal_stress"]]})
        return ct.run_cohort_session(
            "USD", MATURITY, f["tier_pubkeys"], **kw)

    def test_flood_reaches_everyone_and_settles_the_pin(self):
        result = self.run_session(duplicate_links=[(1, 2), (3, 4)])
        self.assertEqual(result["cohort_set_ids_seen"],
                         [self.f["pin"]["cohort_set_id"]])
        for oid, view in result["views"].items():
            self.assertEqual(
                view["accepted_reveals"]["normal"]["bucket"], BUCKET,
                oid)
            self.assertEqual(
                view["accepted_reveals"]["stress"]["bucket"], BUCKET)
            self.assertEqual(view["equivocation_evidence"], {})
        # What operator 7 relayed is what the vault accepts.
        settled = cd.accept_reveal(
            self.f["pin"],
            result["views"][7]["accepted_reveals"]["normal"],
            tier_pubkeys=self.f["tier_pubkeys"],
            p0_cents=9_000_000, mint_cents=10_000)
        self.assertTrue(settled["settled"])

    def test_malicious_replay_and_vault_id_rejected_on_arrival(self):
        f = self.f
        false_bucket = dict(f["reveal_normal"], bucket=BUCKET + 1)
        riding = copy.deepcopy(f["signed"]["normal"])
        riding["announcement"]["vault_id"] = "00" * 32
        result = self.run_session(
            seeded_announcements={
                1: [f["signed"]["normal"]], 2: [f["signed"]["stress"]],
                4: [riding, f["signed_old"]["normal"],
                    f["signed_attacker"]["normal"]]},
            seeded_reveals={3: [f["reveal_normal"]],
                            4: [false_bucket, f["reveal_second_set"]]})
        self.assertGreaterEqual(result["views"][4]["rejected"], 5)
        for oid, view in result["views"].items():
            self.assertEqual(view["cohort_set_id"],
                             f["pin"]["cohort_set_id"], oid)
            self.assertEqual(
                view["accepted_reveals"]["normal"]["bucket"], BUCKET)
            self.assertEqual(view["equivocation_evidence"], {})

    def test_announcement_equivocation_excluded_with_evidence(self):
        f = self.f
        result = self.run_session(seeded_announcements={
            1: [f["signed"]["normal"]], 2: [f["signed"]["stress"]],
            5: [f["signed_second"]["normal"]]})
        for view in result["views"].values():
            self.assertIsNone(view["cohort_set_id"])
            self.assertEqual(view["accepted_reveals"], {})
            self.assertEqual(
                len(view["equivocation_evidence"]["normal"]
                    ["announcements"]), 2)

    def test_reveal_equivocation_obeys_neither_bucket(self):
        f = self.f
        result = self.run_session(seeded_reveals={
            3: [f["reveal_normal"], f["reveal_stress"]],
            6: [f["reveal_other_bucket"]]})
        for view in result["views"].values():
            self.assertNotIn("normal", view["accepted_reveals"])
            self.assertEqual(
                view["equivocation_evidence"]["normal"]["buckets"],
                [BUCKET, BUCKET + 3])
            self.assertEqual(
                view["accepted_reveals"]["stress"]["bucket"], BUCKET)

    def test_down_and_delayed_operators_block_nobody(self):
        result = self.run_session(
            live=[1, 2, 3, 4, 5],
            drop_links=[(1, 5), (2, 5), (3, 5)],
            delays={(4, 5): 9, (5, 4): 9})
        self.assertIsNone(result["views"][6])
        for oid in (1, 2, 3, 4, 5):
            self.assertEqual(
                result["views"][oid]["accepted_reveals"]["normal"]
                ["bucket"], BUCKET, oid)

    def test_partition_fails_closed_on_the_far_side(self):
        result = self.run_session(partition=[[1, 2, 3], [4, 5, 6, 7]])
        for oid in (1, 2, 3):
            self.assertEqual(result["views"][oid]["cohort_set_id"],
                             self.f["pin"]["cohort_set_id"])
        for oid in (4, 5, 6, 7):
            self.assertIsNone(result["views"][oid]["cohort_set_id"])
            self.assertEqual(result["views"][oid]["accepted_reveals"],
                             {})


class Wp5WiringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f = fixture()

    def test_pin_then_setup_never_falls_back_to_the_leak(self):
        f = self.f
        with tempfile.TemporaryDirectory() as tmp:
            summary = wp5.pin_cohort(
                tmp, currency="USD", candidates=[f["signed"]],
                tier_pubkeys=f["tier_pubkeys"], now=NOW)
            self.assertEqual(summary["cohort_set_id"],
                             f["pin"]["cohort_set_id"])
            self.assertEqual(
                wp5.load_cohort_pin(tmp, currency="USD",
                                    tier_pubkeys=f["tier_pubkeys"]),
                f["pin"])
            # Setup now consumes the pin (the real build is
            # test_cohort_wp5_setup.py); a malformed UTXO refuses
            # on the cohort path too, and no per-vault
            # announcement or oracle nonce appears either way.
            with self.assertRaises(wp5.Wp5Error) as ctx:
                wp5.setup_vault(
                    tmp, currency="USD", p0_cents=9_000_000,
                    user_utxo="unused", hp_utxo="unused",
                    user_change_script="unused",
                    hp_change_script="unused")
            self.assertIn("UTXO spec is malformed",
                          str(ctx.exception))
            self.assertFalse(
                (Path(tmp) / "announcement-usd.json").exists())
            self.assertFalse(
                (Path(tmp) / "oracle-nonce-usd.key").exists())
            # Tampered state does not load as a pin.
            state_path = Path(tmp) / "state.json"
            state = json.loads(state_path.read_text())
            state["cohort_pin_journal"]["entries"][0][
                "cohort_set_id"] = "00" * 32
            state_path.write_text(json.dumps(state))
            with self.assertRaises(wp5.Wp5Error):
                wp5.load_cohort_pin(tmp, currency="USD")

    def test_wp5_stays_2x_only_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(wp5.Wp5Error) as ctx:
                wp5.pin_cohort(
                    tmp, currency="USD",
                    candidates=[self.f["signed"]],
                    tier_pubkeys=self.f["tier_pubkeys"], now=NOW,
                    leverage_class="1.5x")
            self.assertIn("2x only", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
