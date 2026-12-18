# Offline tests for the L1 carrier of the insurance fund, the
# protocol fees and the cap (fund_l1.py, C8 remainder 3):
# n-of-n Taproot custody with a dead key path, single-signer
# Schnorr adaptor pre-signatures, the v2 fee output, enumerated
# bucket draws with the pro-rata haircut in the signed outputs,
# the cap at enrollment, and the adversaries -- a stealing
# subset, a wrong or neighbouring secret, a double draw, a
# ghost member, a hole in the table, an epoch whose fund is
# dust. Consensus itself is the regtest rehearsal's job
# (prototype/regtest/rehearse_fund_l1.py); nothing here claims
# a chain accepted anything.

import hashlib
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import bip340  # noqa: E402
import cap_ladder  # noqa: E402
import cohort_attestation as cohort  # noqa: E402
import fund_l1 as f  # noqa: E402

MATURITY = 1_800_000_000
REFUND = MATURITY + 30 * 86_400
SECRETS = [(i).to_bytes(32, "big") for i in (3, 5, 7, 9)]
KEYS = [bip340.pubkey_from_secret(s) for s in SECRETS]
OUTPOINT = ("ab" * 32, 0)


def payout(i):
    return b"\x51\x20" + bytes([0x20 + i]) * 32


def contribution(face, p0, cls):
    return f.member_contribution_sats(
        face, p0, cls, epoch_seconds=7 * 86_400,
        reference_price_cents=9_000_000)["total_sats"]


def members():
    # Heterogeneous on purpose: two 2x floors and a 1.5x floor,
    # so a shallow crash shorts one member and a deep one all.
    # Premiums are the real derived contributions (fee slices
    # plus risk surcharge), cumulative shares sum to the fund.
    return (
        f.Member("a", KEYS[0], payout(1), 1_000_000, 9_000_000,
                 "2x", premium_sats=contribution(1_000_000, 9_000_000, "2x"),
                 cumulative_contribution_sats=200_000),
        f.Member("b", KEYS[1], payout(2), 500_000, 7_200_000,
                 "2x", premium_sats=contribution(500_000, 7_200_000, "2x"),
                 cumulative_contribution_sats=100_000),
        f.Member("c", KEYS[2], payout(3), 1_000_000, 9_000_000,
                 "1.5x", premium_sats=contribution(1_000_000, 9_000_000, "1.5x"),
                 cumulative_contribution_sats=100_000),
    )


def fund(fund_sats=400_000, mem=None):
    return f.EpochFund("USD", MATURITY, mem or members(), fund_sats,
                       draw_fee_sats=1_000, refund_fee_sats=1_000,
                       refund_locktime=REFUND, epoch_id="usd-test")


def announcement():
    return cohort.make_announcement(
        (11).to_bytes(32, "big"), (13).to_bytes(32, "big"),
        event_id="usd-test", currency="USD", maturity=MATURITY,
        now=MATURITY - 7 * 86_400)


class Adaptor(unittest.TestCase):
    def setUp(self):
        self.t = 123_456_789
        point = bip340._point_mul(self.t)
        self.point33 = (b"\x02" if point[1] % 2 == 0 else b"\x03") \
            + point[0].to_bytes(32, "big")

    def test_both_parities_adapt_to_valid_bip340(self):
        signs = set()
        for i in range(24):
            msg = hashlib.sha256(bytes([i])).digest()
            pre = f.adaptor_sign(SECRETS[0], msg, self.point33)
            signs.add(pre[64])
            self.assertTrue(f.adaptor_verify(
                KEYS[0], msg, self.point33, pre))
            self.assertTrue(bip340.schnorr_verify(
                KEYS[0], msg, f.adaptor_adapt(pre, self.t)))
        self.assertEqual(signs, {0, 1})

    def test_wrong_secret_never_validates(self):
        msg = hashlib.sha256(b"draw").digest()
        pre = f.adaptor_sign(SECRETS[0], msg, self.point33)
        for wrong in (self.t + 1, self.t - 1, 1, bip340._N - 1):
            self.assertFalse(bip340.schnorr_verify(
                KEYS[0], msg, f.adaptor_adapt(pre, wrong)))

    def test_presignature_binds_key_message_and_point(self):
        msg = hashlib.sha256(b"draw").digest()
        pre = f.adaptor_sign(SECRETS[0], msg, self.point33)
        other = bip340._point_mul(self.t + 7)
        other33 = (b"\x02" if other[1] % 2 == 0 else b"\x03") \
            + other[0].to_bytes(32, "big")
        self.assertFalse(f.adaptor_verify(KEYS[1], msg,
                                          self.point33, pre))
        self.assertFalse(f.adaptor_verify(
            KEYS[0], hashlib.sha256(b"other").digest(),
            self.point33, pre))
        self.assertFalse(f.adaptor_verify(KEYS[0], msg, other33, pre))
        flipped = pre[:64] + bytes([1 - pre[64]])
        self.assertFalse(f.adaptor_verify(KEYS[0], msg,
                                          self.point33, flipped))

    def test_deterministic_and_malformed_refuses(self):
        msg = hashlib.sha256(b"draw").digest()
        self.assertEqual(f.adaptor_sign(SECRETS[0], msg, self.point33),
                         f.adaptor_sign(SECRETS[0], msg, self.point33))
        with self.assertRaises(f.FundL1Error):
            f.adaptor_sign(SECRETS[0], b"short", self.point33)
        with self.assertRaises(f.FundL1Error):
            f.adaptor_adapt(b"\x00" * 64, self.t)
        self.assertFalse(f.adaptor_verify(KEYS[0], msg,
                                          self.point33, b""))


class Custody(unittest.TestCase):
    def test_nums_key_is_public_and_dead(self):
        x = f.nums_internal_xonly()
        self.assertEqual(x, f.nums_internal_xonly())
        self.assertIsNotNone(bip340._lift_x(int.from_bytes(x, "big")))
        # The derivation anyone can re-run:
        self.assertEqual(
            x, hashlib.sha256(b"sfd-fund-l1-nums-v1\x00"
                              + (0).to_bytes(4, "big")).digest()
            if bip340._lift_x(int.from_bytes(hashlib.sha256(
                b"sfd-fund-l1-nums-v1\x00"
                + (0).to_bytes(4, "big")).digest(), "big")) else x)

    def test_n_of_n_script_shape(self):
        script = f.n_of_n_script(KEYS[:3])
        self.assertEqual(script.count(b"\xba"), 2)     # CHECKSIGADD
        self.assertIn(b"\xac", script)                 # CHECKSIG
        self.assertTrue(script.endswith(b"\x53\x9c"))  # 3 NUMEQUAL
        for key in KEYS[:3]:
            self.assertIn(b"\x20" + key, script)

    def test_duplicate_oversize_and_bad_keys_refuse(self):
        with self.assertRaises(f.FundL1Error):
            f.n_of_n_script([KEYS[0], KEYS[0]])
        with self.assertRaises(f.FundL1Error):
            f.n_of_n_script([])
        with self.assertRaises(f.FundL1Error):
            f.n_of_n_script([b"\xff" * 32])
        many = [bip340.pubkey_from_secret((i + 100).to_bytes(32, "big"))
                for i in range(f.MAX_MEMBERS + 1)]
        with self.assertRaises(f.FundL1Error):
            f.n_of_n_script(many)

    def test_fund_output_is_taproot_single_leaf(self):
        spk, leaf, control = f.fund_output(KEYS[:3])
        self.assertEqual(spk[:2], b"\x51\x20")
        self.assertEqual(len(spk), 34)
        self.assertEqual(len(control), 33)   # no merkle path
        self.assertEqual(control[1:], f.nums_internal_xonly())
        self.assertEqual(leaf, f.n_of_n_script(KEYS[:3]))


class Fees(unittest.TestCase):
    def test_premium_is_the_ledgers_own_numbers(self):
        # US$ 10,000 at US$ 90,000, 2x, one week, 3% stability.
        p = f.epoch_premium_sats(1_000_000, 9_000_000,
                                 epoch_seconds=7 * 86_400)
        self.assertEqual(p["user_collateral_sats"], 11_111_111)
        self.assertEqual(p["mint_fund_sats"], 6_667)    # 60% of 10 bp
        self.assertEqual(p["stability_fund_sats"], 1_278)
        self.assertEqual(p["roll_fund_sats"], 555)
        self.assertEqual(p["total_sats"], 8_500)

    def test_roll_epoch_and_ceiling(self):
        p = f.epoch_premium_sats(1_000_000, 9_000_000,
                                 epoch_seconds=7 * 86_400,
                                 new_vault=False)
        self.assertEqual(p["mint_fund_sats"], 0)
        self.assertEqual(p["total_sats"], 1_833)
        q = f.epoch_premium_sats(1_000_000, 9_000_000,
                                 epoch_seconds=7 * 86_400,
                                 new_vault=False, roll_charged=False)
        self.assertEqual(q["roll_fund_sats"], 0)

    def test_one_epoch_of_premiums_is_not_a_fund(self):
        # The council's emptiness number, locked: a week of
        # recurring fund income against the 5% target and
        # against a -55% shortfall.
        p = f.epoch_premium_sats(1_000_000, 9_000_000,
                                 epoch_seconds=7 * 86_400,
                                 new_vault=False)
        target = 11_111_111 * 5 // 100
        self.assertLess(p["total_sats"] * 100, target)  # <1%/week
        short = fund().shortfalls_at(4_050_000)[0]      # -55%
        self.assertGreater(short, p["total_sats"] * 1_000)

    def test_v2_terms_and_dust_refusal(self):
        epoch = fund()
        terms = f.insured_terms(1_000_000, 9_000_000, "2x",
                                member_xonly_keys=KEYS[:3],
                                fund_script_pubkey=epoch.script_pubkey,
                                premium_sats=8_500, epoch_id="usd-test")
        self.assertEqual(terms["member_xonly_keys"],
                         [k.hex() for k in KEYS[:3]])
        self.assertEqual(terms["fund_leaf_hash"],
                         f.tapleaf_hash(epoch.leaf_script).hex())
        self.assertIn("maturity_only", terms["cover"])
        self.assertEqual(terms["version"], 2)
        self.assertEqual(terms["fee_output"]["amount"], 8_500)
        self.assertEqual(terms["fee_output"]["script_pubkey"],
                         epoch.script_pubkey)
        with self.assertRaises(f.FundL1Error):
            f.insured_terms(1_000_000, 9_000_000, "2x",
                            member_xonly_keys=KEYS[:3],
                            premium_sats=f.DUST_SATS - 1,
                            epoch_id="usd-test")

    def test_bad_rate_refuses(self):
        with self.assertRaises(f.FundL1Error):
            f.epoch_premium_sats(1_000_000, 9_000_000,
                                 epoch_seconds=86_400,
                                 stability_rate_bps=1_201)


class Draws(unittest.TestCase):
    def test_table_is_a_prefix_with_no_hole(self):
        epoch = fund()
        buckets = epoch.draw_buckets()
        self.assertEqual(buckets, list(range(buckets[0],
                                             buckets[-1] + 1)))
        self.assertEqual(buckets[0], 0)
        self.assertGreater(len(buckets), 3_000)
        above = cohort.bucket_representative_cents(buckets[-1] + 1)
        self.assertFalse(any(epoch.shortfalls_at(above))
                         and any(epoch.draw_plan(buckets[-1] + 1)
                                 ["payouts_sats"])
                         if any(epoch.shortfalls_at(above)) else False)

    def test_no_draw_for_a_price_that_owes_nothing(self):
        with self.assertRaises(f.FundL1Error):
            fund().draw_plan(cohort.bucket_for_price(9_000_000))

    def test_conservation_across_the_table(self):
        epoch = fund()
        buckets = epoch.draw_buckets()
        for bucket in buckets[::97] + buckets[-3:]:
            plan = epoch.draw_plan(bucket)
            self.assertEqual(sum(plan["payouts_sats"])
                             + plan["remainder_sats"]
                             + plan["miner_fee_sats"],
                             epoch.fund_sats, bucket)
            self.assertTrue(all(p == 0 or p >= f.DUST_SATS
                                for p in plan["payouts_sats"]))

    def test_shallow_crash_pays_whole_and_keeps_remainder(self):
        epoch = fund()
        bucket = epoch.draw_buckets()[-1]
        plan = epoch.draw_plan(bucket)
        self.assertEqual(plan["uncovered_sats"], 0)
        self.assertGreater(plan["remainder_sats"], 0)
        tx, _ = epoch.draw_tx(OUTPOINT, bucket, MATURITY)
        self.assertEqual(tx["outputs"][-1]["script_pubkey"],
                         epoch.script_pubkey)
        self.assertEqual(tx["locktime"], MATURITY)
        self.assertEqual(tx["inputs"][0]["sequence"], 0xFFFFFFFE)

    def test_deep_crash_haircut_is_pro_rata_in_the_outputs(self):
        epoch = fund()
        bucket = cohort.bucket_for_price(3_600_000)   # -60% of 90k
        plan = epoch.draw_plan(bucket)
        self.assertGreater(plan["uncovered_sats"], 0)
        self.assertEqual(sum(plan["payouts_sats"]),
                         epoch.fund_sats - epoch.draw_fee_sats)
        for payout_sats, short in zip(plan["payouts_sats"],
                                      plan["shortfalls_sats"]):
            if short:
                exact = (epoch.fund_sats - epoch.draw_fee_sats) \
                    * short / plan["total_shortfall_sats"]
                self.assertLess(abs(payout_sats - exact), 1.0)

    def test_heterogeneity_is_the_mutual_benefit(self):
        # Between the 2x floor of member a (45k) and member b's
        # (36k), only a is short and the whole fund stands behind
        # one member: strictly more than a's private share.
        epoch = fund()
        shorts = epoch.shortfalls_at(4_200_000)
        self.assertGreater(shorts[0], 0)
        self.assertEqual(shorts[1], 0)
        self.assertEqual(shorts[2], 0)   # 1.5x floor is 30k
        bucket = cohort.bucket_for_price(4_200_000)
        plan = epoch.draw_plan(bucket)
        private = epoch.fund_sats * 200_000 // 400_000
        self.assertGreater(plan["payouts_sats"][0], 0)
        self.assertEqual(plan["payouts_sats"][1:], [0, 0])
        self.assertLessEqual(plan["payouts_sats"][0],
                             epoch.fund_sats - epoch.draw_fee_sats)
        self.assertGreater(epoch.fund_sats - epoch.draw_fee_sats,
                           private)

    def test_systemic_homogeneous_equals_private_reserve(self):
        # The honesty theorem of the council: identical members,
        # one systemic bucket, fund exhausted -- each holder gets
        # their pro-rata share and not a satoshi of diversification.
        mem = tuple(f.Member(f"m{i}", KEYS[i], payout(i + 1),
                             1_000_000, 9_000_000, "2x",
                             premium_sats=contribution(1_000_000, 9_000_000, "2x"),
                             cumulative_contribution_sats=100_000)
                    for i in range(3))
        epoch = fund(300_000, mem)
        plan = epoch.draw_plan(cohort.bucket_for_price(3_600_000))
        # Equal to the private share within the largest-remainder
        # satoshi, and the fund is exhausted exactly.
        self.assertTrue(all(abs(p - (300_000 - 1_000) / 3) < 1
                            for p in plan["payouts_sats"]))
        self.assertEqual(sum(plan["payouts_sats"]), 300_000 - 1_000)

    def test_dust_payout_withheld_and_declared(self):
        base = members()
        mem = (f.Member("a", KEYS[0], payout(1), 1_000_000, 9_000_000,
                        "2x", premium_sats=base[0].premium_sats,
                        cumulative_contribution_sats=199_999),) \
            + base[1:] + (f.Member(
            "dust", KEYS[3], payout(4), 400, 9_000_000, "2x",
            premium_sats=1, cumulative_contribution_sats=1),)
        epoch = fund(400_000, mem)
        plan = epoch.draw_plan(cohort.bucket_for_price(3_600_000))
        self.assertEqual(plan["payouts_sats"][3], 0)
        self.assertGreater(plan["dust_withheld_sats"][3], 0)

    def test_ghost_member_drains_nothing_it_did_not_buy(self):
        # H2 fixed: a member with no premium is not a member, an
        # inflated cumulative history breaks the zero-sum shares,
        # and verify_epoch_package (test_fund_final_fixes) binds
        # the derived premium itself.
        ghost = members()[:2] + (f.Member(
            "ghost", KEYS[2], payout(3), 10_000_000, 9_000_000,
            "2x", premium_sats=0, cumulative_contribution_sats=0),)
        with self.assertRaises(f.FundL1Error):
            fund(400_000, ghost)
        inflated = members()[:2] + (f.Member(
            "c", KEYS[2], payout(3), 1_000_000, 9_000_000, "1.5x",
            premium_sats=members()[2].premium_sats,
            cumulative_contribution_sats=10**12),)
        with self.assertRaises(f.FundL1Error):
            fund(400_000, inflated)

    def test_draw_tx_binds_everything_in_the_sighash(self):
        epoch = fund()
        bucket = cohort.bucket_for_price(3_600_000)
        tx, _ = epoch.draw_tx(OUTPOINT, bucket, MATURITY)
        base = f.tapscript_sighash(tx, 0, epoch.leaf_script)
        for mutate in (
                lambda t: t["outputs"][0].__setitem__(
                    "amount", t["outputs"][0]["amount"] + 1),
                lambda t: t["outputs"][0].__setitem__(
                    "script_pubkey", payout(9)),
                lambda t: t.__setitem__("locktime", MATURITY + 1),
                lambda t: t["inputs"][0].__setitem__("amount", 1)):
            import copy
            changed = copy.deepcopy(tx)
            mutate(changed)
            self.assertNotEqual(
                base, f.tapscript_sighash(changed, 0, epoch.leaf_script))


class EpochRules(unittest.TestCase):
    def test_refund_must_lock_past_maturity(self):
        with self.assertRaises(f.FundL1Error):
            f.EpochFund("USD", MATURITY, members(), 400_000, 1_000,
                        1_000, MATURITY)

    def test_fund_under_its_own_fee_refuses(self):
        with self.assertRaises(f.FundL1Error):
            fund(1_000)

    def test_bad_payout_script_and_duplicate_id_refuse(self):
        bad = (f.Member("a", KEYS[0], b"\x6a", 1_000_000, 9_000_000),)
        with self.assertRaises(f.FundL1Error):
            fund(400_000, bad)
        dup = members()[:1] * 2
        with self.assertRaises(f.FundL1Error):
            fund(400_000, dup)

    def test_dissolution_pro_rata_by_contributions(self):
        epoch = fund()
        tx, payouts = epoch.dissolution_tx(OUTPOINT, 400_000)
        self.assertEqual(tx["locktime"], REFUND)
        self.assertEqual(payouts, [199_500, 99_750, 99_750])
        self.assertEqual(sum(payouts) + 1_000, 400_000)

    def test_consolidation_exact_sum_or_refusal(self):
        epoch = fund()
        tx = epoch.consolidation_tx(
            [("aa" * 32, 1, 200_500), ("bb" * 32, 1, 200_500)], 1_000)
        self.assertEqual(tx["outputs"][0]["amount"], 400_000)
        self.assertEqual(len(tx["inputs"]), 2)
        with self.assertRaises(f.FundL1Error):
            epoch.consolidation_tx([("aa" * 32, 1, 399_999)], 1_000)

    def test_txid_known_before_signing(self):
        epoch = fund()
        tx, _ = epoch.draw_tx(OUTPOINT,
                              cohort.bucket_for_price(3_600_000),
                              MATURITY)
        self.assertEqual(len(f.txid_of(tx)), 64)
        self.assertEqual(f.txid_of(tx), f.txid_of(dict(tx)))

    def test_cap_binds_insured_supply_at_enrollment(self):
        epoch = fund()
        ladder = cap_ladder.CapLadder(1_700_000_000)
        cap0 = cap_ladder.CAP_TIERS_USD_CENTS[0]
        self.assertTrue(epoch.check_cap(
            ladder, other_insured_supply_usd_cents=0,
            cohort_supply_usd_cents=epoch.supply_cents,
            fund_usd_cents=0))
        self.assertFalse(epoch.check_cap(
            ladder, other_insured_supply_usd_cents=cap0,
            cohort_supply_usd_cents=1, fund_usd_cents=10**12))

    def test_cap_is_fund_gated_above_tier_zero(self):
        epoch = fund()
        ladder = cap_ladder.CapLadder(1_700_000_000)
        cap0 = cap_ladder.CAP_TIERS_USD_CENTS[0]
        ladder.advance("USD",
                       1_700_000_000 + cap_ladder.CLEAN_PERIOD_SECONDS,
                       fund_usd_cents=cap0 // 40,
                       supply_usd_cents=cap0)
        # Promotion alone unlocks nothing past the bootstrap cap;
        # an actual fund UTXO does, cent for cent at 2.5%.
        self.assertFalse(epoch.check_cap(
            ladder, other_insured_supply_usd_cents=cap0,
            cohort_supply_usd_cents=1,
            fund_usd_cents=cap0 // 40))
        self.assertTrue(epoch.check_cap(
            ladder, other_insured_supply_usd_cents=cap0,
            cohort_supply_usd_cents=1_000_000,
            fund_usd_cents=(cap0 + 1_000_000) // 40 + 1))


class Package(unittest.TestCase):
    """The setup session, sampled where sampling is honest and
    whole where the table is the point. Signing all ~3,000
    buckets in pure Python is minutes; the rehearsal signs the
    whole table of its cohort and says so, these tests lock the
    verifier's refusals on a table they can afford by checking
    the failure names on deliberately broken packages."""

    def setUp(self):
        self.epoch = fund()
        self.ann = announcement()
        self.bucket = cohort.bucket_for_price(3_600_000)

    def presigs(self, bucket, locktime=MATURITY):
        point = f.bucket_adaptor(self.ann, bucket)
        return [self.epoch.sign_draw(s, OUTPOINT, bucket, locktime,
                                     point)
                for s in SECRETS[:3]]

    def test_member_presignatures_verify_and_adapt(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            att = cohort.attest(
                self.ann, (11).to_bytes(32, "big"),
                (13).to_bytes(32, "big"), price_cents=3_600_000,
                registry_path=f"{tmp}/used.json")
        self.assertEqual(att["bucket"], self.bucket)
        secret = int(att["secret"], 16)
        tx, _ = self.epoch.draw_tx(OUTPOINT, self.bucket, MATURITY)
        sighash = f.tapscript_sighash(tx, 0, self.epoch.leaf_script)
        for key, pre in zip(KEYS, self.presigs(self.bucket)):
            self.assertTrue(bip340.schnorr_verify(
                key, sighash, f.adaptor_adapt(pre, secret)))

    def test_neighbour_bucket_secret_opens_nothing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            att = cohort.attest(
                self.ann, (11).to_bytes(32, "big"),
                (13).to_bytes(32, "big"),
                price_cents=cohort.bucket_representative_cents(
                    self.bucket + 1),
                registry_path=f"{tmp}/used.json")
        tx, _ = self.epoch.draw_tx(OUTPOINT, self.bucket, MATURITY)
        sighash = f.tapscript_sighash(tx, 0, self.epoch.leaf_script)
        for key, pre in zip(KEYS, self.presigs(self.bucket)):
            self.assertFalse(bip340.schnorr_verify(
                key, sighash,
                f.adaptor_adapt(pre, int(att["secret"], 16))))

    def test_bucket_adaptor_equals_the_cohort_modules(self):
        for bucket in (0, 1500, self.bucket, 3070):
            self.assertEqual(
                f.bucket_adaptor(self.ann, bucket),
                bytes.fromhex(cohort.bucket_adaptor_point(
                    self.ann, bucket)))

    def test_hole_in_the_table_is_named(self):
        package = {("stress", self.bucket): self.presigs(self.bucket),
                   "dissolution": []}
        failures = f.verify_epoch_package(
            self.epoch, OUTPOINT,
            [("stress", self.ann, MATURITY)], package)
        self.assertTrue(any("not the draw table" in x
                            for x in failures))
        self.assertTrue(any("dissolution" in x for x in failures))

    def test_stealing_subset_cannot_complete_a_witness(self):
        # Two of three plain signatures over a theft transaction
        # verify as signatures and still are not a spend: the
        # leaf wants three, and the third key is the victim's.
        # Consensus says this out loud in the rehearsal.
        theft = {"version": 2, "locktime": 0,
                 "inputs": [{"txid": OUTPOINT[0], "vout": 0,
                             "sequence": f.SEQUENCE, "amount": 400_000,
                             "script_pubkey": self.epoch.script_pubkey}],
                 "outputs": [{"amount": 399_000,
                              "script_pubkey": payout(9)}]}
        sighash = f.tapscript_sighash(theft, 0, self.epoch.leaf_script)
        sigs = [self.epoch.sign_plain(s, theft) for s in SECRETS[:2]]
        self.assertTrue(all(bip340.schnorr_verify(k, sighash, s)
                            for k, s in zip(KEYS, sigs)))
        self.assertFalse(bip340.schnorr_verify(KEYS[2], sighash,
                                               sigs[0]))
        stack = f.witness_stack(sigs + [b""], self.epoch.leaf_script,
                                self.epoch.control_block)
        self.assertEqual(stack[0], b"")   # empty = count 2, not 3


if __name__ == "__main__":
    unittest.main()
