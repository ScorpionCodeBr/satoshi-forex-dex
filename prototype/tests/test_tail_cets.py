# Enumerated tail CETs (steps 301/302), Python front.
#
# The defect: the per-vault CET grid is 301 steps over the class
# band, and outside it NO CET existed on L1 -- only the refund,
# each side's own collateral. On the README example vault below
# (P0 90,000.00, mint 10,000.00, C = 11,111,111 sats) the 2x user
# held the whole vault at -50.0% and half of it at -50.1%: a
# ~50-point cliff one tenth of a percent wide, mirrored above
# the cap, where a refund at +100.1% hands the user ~200.1% of
# face and the HP eats the rest. The DLC event is
# enumerated-outcome, so the fix is two more announced outcomes:
# 301 (strictly below the step-0 price: whole vault / 0,
# sentinel bps 0) and 302 (strictly above the step-300 price:
# exactly the cap split, sentinel bps 4294967295).
#
# Honest limit, asserted below rather than hidden: a tail is a
# capped split, not the peg. Below the floor the user is short
# by the fall past the floor (the insurance obligation); above
# the cap the user gains past face (125% at +150%) because the
# split stops moving. Both are continuous with the grid edge --
# no cliff -- and neither is the refund.
# Offline emulation only: test keys, no real funds, no mainnet.

import hashlib
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import autoroll  # noqa: E402
import dlc  # noqa: E402
import engine  # noqa: E402
import lifecycle  # noqa: E402
import stress_twap  # noqa: E402
import test_autoroll as A  # noqa: E402
import test_engine as E  # noqa: E402
import test_lifecycle as LF  # noqa: E402
from bip340 import compressed_pubkey, schnorr_sign  # noqa: E402
from prototype.oracle import threshold_dlc as td  # noqa: E402

P0 = 9_000_000
MINT = 1_000_000
C = 11_111_111
TOTALS = {"2x": 22_222_222, "1.5x": 33_333_333}


def face_pct(sats, price_cents):
    """Sats at a price as an exact percent of the mint face."""
    return Fraction(sats * price_cents * 100, 10 ** 8 * MINT)


def outcome(price, cls="2x", p0=P0, mint=MINT, total=None):
    return lifecycle.outcome_for_price(
        p0, mint, TOTALS[cls] if total is None else total, price, cls)


class CliffRegressionTest(unittest.TestCase):
    def test_example_vault_terms(self):
        self.assertEqual(lifecycle.collateral_sats(P0, MINT), C)
        for cls, total in TOTALS.items():
            self.assertEqual(lifecycle.total_collateral_sats(C, cls),
                             total)

    def test_2x_floor_cliff_is_gone(self):
        at_floor = outcome(4_500_000)          # -50.0%
        self.assertEqual((at_floor["step"], at_floor["user_sats"],
                          at_floor["hp_sats"]),
                         (0, 22_222_222, 0))
        just_below = outcome(4_491_000)        # -50.1%
        self.assertEqual((just_below["step"], just_below["user_sats"],
                          just_below["hp_sats"]),
                         (301, 22_222_222, 0))
        # Before: the refund, the user's own C = 49.90% of face.
        # After: the whole vault = 99.80% (short only by the
        # 0.1% fall past the floor, x2 leverage).
        self.assertEqual(round(float(face_pct(C, 4_491_000)), 2),
                         49.90)
        self.assertEqual(
            round(float(face_pct(just_below["user_sats"],
                                 4_491_000)), 2), 99.80)
        crash = outcome(3_600_000)             # -60%
        self.assertEqual((crash["step"], crash["user_sats"]),
                         (301, 22_222_222))
        self.assertEqual(round(float(face_pct(C, 3_600_000)), 2),
                         40.00)
        self.assertEqual(
            round(float(face_pct(crash["user_sats"], 3_600_000)), 2),
            80.00)

    def test_2x_cap_cliff_is_gone(self):
        cap = outcome(18_000_000)              # +100.0%
        self.assertEqual((cap["step"], cap["user_sats"],
                          cap["hp_sats"]),
                         (300, 5_555_556, 16_666_666))
        just_above = outcome(18_009_000)       # +100.1%
        self.assertEqual((just_above["step"], just_above["user_sats"],
                          just_above["hp_sats"]),
                         (302, 5_555_556, 16_666_666))
        # Before: refund C = 200.10% of face. After: the cap
        # split = 100.05% -- continuous, not peg-exact.
        self.assertEqual(round(float(face_pct(C, 18_009_000)), 2),
                         200.10)
        self.assertEqual(
            round(float(face_pct(just_above["user_sats"],
                                 18_009_000)), 2), 100.05)
        # The capped split stops moving: at +150% the user holds
        # 125% of face, still not the refund's 250%.
        far = outcome(22_500_000)
        self.assertEqual(far["step"], 302)
        self.assertEqual(round(float(face_pct(far["user_sats"],
                                              22_500_000)), 2), 125.00)
        self.assertEqual(round(float(face_pct(C, 22_500_000)), 2),
                         250.00)

    def test_1_5x_both_tails(self):
        floor = outcome(3_000_000, "1.5x")     # P0/3
        self.assertEqual((floor["step"], floor["user_sats"],
                          floor["hp_sats"]), (0, 33_333_333, 0))
        crash = outcome(2_700_000, "1.5x")     # -70%
        self.assertEqual((crash["step"], crash["user_sats"],
                          crash["hp_sats"]), (301, 33_333_333, 0))
        self.assertEqual(round(float(face_pct(C, 2_700_000)), 2),
                         30.00)
        self.assertEqual(
            round(float(face_pct(crash["user_sats"], 2_700_000)), 2),
            90.00)
        above = outcome(18_009_000, "1.5x")
        self.assertEqual((above["step"], above["user_sats"],
                          above["hp_sats"]),
                         (302, 5_555_556, 27_777_777))
        # -50.1% is inside the 1.5x grid: no tail, no cliff there.
        self.assertFalse(lifecycle.is_tail_step(
            outcome(4_491_000, "1.5x")["step"]))


class BoundaryAndShapeTest(unittest.TestCase):
    def test_boundary_cents_both_classes_odd_p0_included(self):
        # 9,000,001: odd 2x P0 (floor cent above P0/2);
        # 9,000,002: 1.5x third rounds up. Floor-1 -> 301,
        # floor -> 0, cap -> 300, cap+1 -> 302, every time, and
        # below_cet_floor (legacy 2*p1 < P0 at 2x) agrees cent
        # for cent around the floor.
        for p0 in (P0, 9_000_001, 9_000_002, 1_000_003):
            for cls in ("2x", "1.5x"):
                total = lifecycle.total_collateral_sats(
                    lifecycle.collateral_sats(p0, MINT), cls)
                floor = lifecycle.cet_floor_price_cents(p0, cls)
                cap = lifecycle.cet_cap_price_cents(p0, cls)
                self.assertEqual(cap, 2 * p0)
                steps = [outcome(p, cls, p0=p0, total=total)["step"]
                         for p in (floor - 1, floor, cap, cap + 1)]
                self.assertEqual(steps, [301, 0, 300, 302],
                                 (p0, cls, floor, cap))
                for p in range(floor - 3, floor + 4):
                    self.assertEqual(
                        lifecycle.below_cet_floor(p0, p, cls),
                        p < floor, (p0, cls, p))
                # cet_for_price stays grid-only (roll/gap key on it).
                for p in (floor - 1, cap + 1):
                    self.assertIsNone(lifecycle.cet_for_price(
                        p0, MINT, total, p, cls))

    def test_conservation_sentinels_and_continuity_all_303(self):
        for cls, total in TOTALS.items():
            rows = [lifecycle.cet_payout(P0, MINT, total, step, cls)
                    for step in range(303)]
            for row in rows:
                self.assertEqual(row["user_sats"] + row["hp_sats"],
                                 total, (cls, row["step"]))
                self.assertGreaterEqual(min(row["user_sats"],
                                            row["hp_sats"]), 0)
            below, above = rows[301], rows[302]
            self.assertEqual((below["price_bps"], below["price_cents"]),
                             (0, rows[0]["price_cents"]))
            self.assertEqual((above["price_bps"], above["price_cents"]),
                             (4_294_967_295, rows[300]["price_cents"]))
            self.assertEqual((below["user_sats"], below["hp_sats"]),
                             (total, 0))
            self.assertEqual((above["user_sats"], above["hp_sats"]),
                             (rows[300]["user_sats"],
                              rows[300]["hp_sats"]))
            # No cliff in sats at either edge.
            self.assertGreaterEqual(below["user_sats"],
                                    rows[0]["user_sats"])
            self.assertEqual(lifecycle.cet_price_bps(301, cls), 0)
            self.assertEqual(lifecycle.cet_price_bps(302, cls),
                             4_294_967_295)
            self.assertEqual(lifecycle.cet_step_price_cents(
                P0, 301, cls), rows[0]["price_cents"])
            self.assertEqual(lifecycle.cet_step_price_cents(
                P0, 302, cls), rows[300]["price_cents"])

    def test_valid_price_never_none_garbage_raises(self):
        for cls in TOTALS:
            for price in (1, 1_000, P0, 10 ** 12):
                self.assertIn(outcome(price, cls)["step"],
                              range(303))
        for bad in (0, -1, True, 4_500_000.0, "4500000"):
            with self.assertRaises(lifecycle.LifecycleError):
                outcome(bad)
        for bad_step in (-1, 303, True):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.cet_payout(P0, MINT, TOTALS["2x"], bad_step)


def secret(i):
    return i.to_bytes(32, "big")


VAULT_ID = dlc.vault_id(compressed_pubkey(secret(1)),
                        compressed_pubkey(secret(2)),
                        "USD", 9_000_000, 10_000, 1_700_000_000)


def announcement(cls="2x"):
    return dlc.make_announcement(
        secret(3), secret(4), event_id="sfd-tail-test",
        vault_id_hex=VAULT_ID.hex(), currency="USD",
        maturity=1_700_604_800, now=1_700_000_000,
        leverage_class=cls)


class OracleTailTest(unittest.TestCase):
    def test_descriptors_carry_tails_pre_tail_fails_closed(self):
        for grids in (dlc.GRIDS, td.GRIDS):
            for cls in ("2x", "1.5x"):
                self.assertEqual(grids[cls]["steps"], 301)
                self.assertEqual(grids[cls]["tail_outcomes"], 2)
        self.assertEqual(dlc.GRIDS, td.GRIDS)
        ann = announcement()
        self.assertEqual(dlc.verify_announcement(ann), [])
        # A pre-tail announcement, correctly re-signed, is a
        # different event: exact-dict match fails it closed.
        pre_tail = dict(ann)
        pre_tail["grid"] = {k: v for k, v in ann["grid"].items()
                            if k != "tail_outcomes"}
        pre_tail["signature"] = schnorr_sign(
            secret(3),
            hashlib.sha256(dlc._canonical(pre_tail)).digest()).hex()
        self.assertTrue(any("grid descriptor" in f for f in
                            dlc.verify_announcement(pre_tail)))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                dlc.attest(pre_tail, secret(3), secret(4), step=301,
                           price_bps=0, user_sats=222_222, hp_sats=0,
                           registry_path=f"{tmp}/used.json")

    def test_dlc_attest_tail_exact_sentinel_single_use(self):
        ann = announcement()
        with tempfile.TemporaryDirectory() as tmp:
            registry = f"{tmp}/used.json"
            # Wrong sentinels refuse before the burn.
            for step, bps in ((301, 1), (301, 5_000),
                              (302, 20_000), (302, 4_294_967_294)):
                with self.assertRaises(ValueError):
                    dlc.attest(ann, secret(3), secret(4), step=step,
                               price_bps=bps, user_sats=222_222,
                               hp_sats=0, registry_path=registry)
            att = dlc.attest(ann, secret(3), secret(4), step=301,
                             price_bps=0, user_sats=222_222, hp_sats=0,
                             registry_path=registry)
            # The secret completes exactly this outcome: not the
            # other tail, not the floor grid step, not a refund
            # split under the tail step.
            mine = dlc.cet_message(VAULT_ID, 301, 0, 222_222, 0)
            self.assertTrue(dlc.verify_attestation(
                ann, mine, att["secret"]))
            for step, bps, user, hp in (
                    (302, 4_294_967_295, 55_556, 166_666),
                    (0, 5_000, 222_222, 0),
                    (301, 0, 111_111, 111_111)):
                other = dlc.cet_message(VAULT_ID, step, bps, user, hp)
                self.assertFalse(dlc.verify_attestation(
                    ann, other, att["secret"]), step)
            # Nonce single-use unchanged: a second outcome, tail
            # or grid, is reuse; the same outcome re-releases.
            with self.assertRaises(dlc.NonceReuseError):
                dlc.attest(ann, secret(3), secret(4), step=302,
                           price_bps=4_294_967_295, user_sats=55_556,
                           hp_sats=166_666, registry_path=registry)
            again = dlc.attest(ann, secret(3), secret(4), step=301,
                               price_bps=0, user_sats=222_222,
                               hp_sats=0, registry_path=registry)
            self.assertEqual(again["secret"], att["secret"])

    def test_threshold_outcome_message_tails(self):
        ann = {"grid": dict(td.GRIDS["2x"]),
               "vault_id": VAULT_ID.hex()}
        for step, bps, user, hp in ((301, 0, 222_222, 0),
                                    (302, 4_294_967_295,
                                     55_556, 166_666)):
            self.assertEqual(
                td._outcome_message(ann, step, user, hp),
                td.cet_message(VAULT_ID, step, bps, user, hp))
            self.assertEqual(td.price_bps_for_step(step), bps)
            self.assertEqual(td.price_bps_for_step(step, "1.5x"), bps)
        with self.assertRaises(td.ThresholdDlcError):
            td._outcome_message(ann, 303, 1, 1)


class EngineAndJournalTailTest(unittest.TestCase):
    def test_engine_302_redeem_replays_roll_from_tail_refused(self):
        eng = E.minted()
        high = stress_twap.select_attested_price(
            200_000 * E.USD, 201_000 * E.USD, 200_000 * E.USD, None,
            200_000 * E.USD)
        # A roll above the cap refuses by name, round unburned...
        before = len(eng.booking_ledger)
        with self.assertRaisesRegex(engine.EngineError,
                                    "roll from a tail"):
            eng.roll("vault-1", "vault-2", E.signed(high),
                     stress_fired=False, breaker_active=False,
                     now=E.NOW)
        self.assertEqual(len(eng.booking_ledger), before)
        # ...and the same round then redeems at tail 302.
        result = eng.redeem("vault-1", E.signed(high),
                            stress_fired=False, breaker_active=False,
                            now=E.NOW)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["cet_step"], 302)
        # New tail journal replays; amounts recompute on load.
        reloaded = engine.Engine.from_dict(eng.to_dict())
        self.assertEqual(reloaded.vault("vault-1"),
                         eng.vault("vault-1"))
        self.assertEqual(reloaded.supply_cents("USD"), 0)

    def test_lifecycle_tail_settlements_rederive_on_replay(self):
        for price, step in ((30_000.0, 301), (200_000.0, 302)):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "ledger.jsonl"
                ledger = lifecycle.Ledger(path)
                ledger.pin_oracle(LF.PUBKEY)
                vault = lifecycle.mint(
                    ledger, currency="USD", p0_cents=9_000_000,
                    mint_cents=10_000, user_pubkey=LF.USER_PK,
                    hp_pubkey=LF.HP_PK, created_at=LF.NOW - 86_400)
                entry = lifecycle.settle(
                    ledger, vault_id=vault["vault_id"],
                    attestation=LF.signed_round(price),
                    oracle_pubkey=LF.PUBKEY, now=LF.NOW)
                self.assertEqual(entry["settlement"]["cet_step"], step)
                self.assertEqual(
                    entry["settlement"]["user_sats"]
                    + entry["settlement"]["hp_sats"],
                    vault["total_sats"])
                reloaded = lifecycle.Ledger(path)
                self.assertEqual(reloaded.close_record_mismatches(),
                                 [])
                self.assertEqual(reloaded.vaults(), ledger.vaults())


    def test_301_charges_no_redeem_fee_in_any_ledger(self):
        # C8 remainder 5c: lifecycle settle() recorded the 10 bp
        # redeem-fee line on tail 301 while the engine gap path
        # (the same whole-vault split, the exit the insurance
        # obligation keys on) charges none -- one crash, two
        # ledgers, 222 sats apart on this vault. The fee is
        # waived on 301 everywhere: the claim is already impaired
        # (whole vault < face), the HP share is 0, and the
        # insurance shortfall keys on the gross total, so the
        # fee would be covered by no one. 302 and the grid
        # keep the normal fee. Conservation per line: user net +
        # HP + fee == total, payer named (the user, or nobody).
        with tempfile.TemporaryDirectory() as tmp:
            ledger = lifecycle.Ledger(Path(tmp) / "ledger.jsonl")
            ledger.pin_oracle(LF.PUBKEY)
            vault = lifecycle.mint(
                ledger, currency="USD", p0_cents=9_000_000,
                mint_cents=10_000, user_pubkey=LF.USER_PK,
                hp_pubkey=LF.HP_PK, created_at=LF.NOW - 86_400)
            s = lifecycle.settle(
                ledger, vault_id=vault["vault_id"],
                attestation=LF.signed_round(30_000.0),
                oracle_pubkey=LF.PUBKEY, now=LF.NOW)["settlement"]
            self.assertEqual(s["cet_step"], 301)
            self.assertEqual(
                (s["redeem_fee_bps"], s["redeem_fee_sats"],
                 s["user_net_sats"], s["hp_sats"]),
                (0, 0, vault["total_sats"], 0))
            self.assertEqual(s["user_net_sats"] + s["hp_sats"]
                             + s["redeem_fee_sats"],
                             vault["total_sats"])
            self.assertEqual(ledger.close_record_mismatches(), [])
            life_net = s["user_net_sats"]
        # The engine gap path credits its whole total too and
        # collects no fee (mint fee only; its P0 is the round's,
        # so its total is its own, not the fixture's).
        eng = E.minted()
        total = eng.vault("vault-1")["total_sats"]
        fees_before = eng.fees_sats
        low = stress_twap.select_attested_price(
            30_000 * E.USD, 31_000 * E.USD, 30_000 * E.USD, None,
            30_000 * E.USD)
        result = eng.gap_settle("vault-1", E.signed(low),
                                stress_fired=False,
                                breaker_active=False, now=E.NOW)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["user_sats"], total)
        self.assertEqual(eng.fees_sats, fees_before)
        self.assertEqual(life_net, 222_222)
        # One rule, one source: 301 waived, floor/302/grid normal.
        for step, user in ((0, 222_222), (301, 222_222),
                           (302, 55_556), (150, 111_111)):
            bps, fee = lifecycle.redeem_fee_for_outcome(step, user)
            if step == 301:
                self.assertEqual((bps, fee), (0, 0))
            else:
                self.assertEqual(bps, lifecycle.REDEEM_FEE_BPS)
                self.assertEqual(fee, user * 10 // 10_000)

    def test_autoroll_pre_tail_journal_still_replays(self):
        keeper = A.make_keeper()
        A.flagged_due(keeper)
        blocked = A.step(keeper, "vault-1",
                         A.signed(40_000 * A.USD,
                                  twap_end=A.NOW - 120))
        self.assertEqual(blocked.action,
                         autoroll.ACTION_BLOCKED_OUT_OF_RANGE)
        self.assertTrue(any("tail outcome" in f
                            for f in blocked.failures))
        data = keeper.to_dict()
        entry = data["journal"][-1]
        # Rewrite the last entry as a pre-tail keeper wrote it
        # (legacy failure string, chain recomputed): it must
        # still load. Any other stored text must not.
        entry["failures"] = [autoroll._blocked_out_of_range_failure(
            entry["price_cents"], "2x", entry["p0_cents"],
            legacy=True)]
        self.assertIn("no CET exists", entry["failures"][0])
        entry["entry_hash"] = autoroll._entry_hash(entry)
        reloaded = autoroll.AutoRollKeeper.from_dict(data)
        self.assertTrue(reloaded.is_due("vault-1"))
        entry["failures"] = ["forged refusal"]
        entry["entry_hash"] = autoroll._entry_hash(entry)
        with self.assertRaises(autoroll.AutoRollError):
            autoroll.AutoRollKeeper.from_dict(data)


if __name__ == "__main__":
    unittest.main()
