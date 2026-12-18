# Final-adversarial fund fixes (2026-12-18, H2-H5/M1-M3/M6):
# the package verifier binds premiums, consolidation, cap,
# currency, maturity and every remainder dissolution; dust
# reallocates; the curve's top prices an epoch; terms derive
# the n-of-n; risk is priced; the parametric early tranche pays
# on a real checkpoint reveal. Record:
# docs/fund-final-fixes-2026-12-18.md. Test keys, offline.
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import bip340  # noqa: E402
import cap_ladder  # noqa: E402
import cohort_attestation as cohort  # noqa: E402
import fund_l1 as f  # noqa: E402
from prototype.oracle import early_settlement as es  # noqa: E402

MAT = 1_800_000_000
SECRETS = [i.to_bytes(32, "big") for i in (3, 5, 7)]
KEYS = [bip340.pubkey_from_secret(s) for s in SECRETS]
REF = 9_000_000


def contribution(face, p0, cls, early=False):
    return f.member_contribution_sats(
        face, p0, cls, epoch_seconds=604_800,
        reference_price_cents=REF, early_cover=early)["total_sats"]


def epoch(early=False):
    rows = [("a", 1_000_000, 9_000_000, "2x", 200_000),
            ("b", 500_000, 7_200_000, "2x", 100_000),
            ("c", 1_000_000, 9_000_000, "1.5x", 100_000)]
    members = tuple(f.Member(
        name, KEYS[i], b"\x51\x20" + KEYS[i], face, p0, cls,
        premium_sats=contribution(face, p0, cls, early),
        cumulative_contribution_sats=share)
        for i, (name, face, p0, cls, share) in enumerate(rows))
    return f.EpochFund("USD", MAT, members, 400_000, 1_000, 1_000,
                       MAT + 30 * 86_400, epoch_id="usd-fix")


def terms_and_package(ep, early=False):
    """A complete honest package over a two-bucket table (the
    table's wholeness is test_fund_l1's; signing 3,071 buckets
    in pure Python is the rehearsal's job)."""
    inputs, records = [], {}
    for i, m in enumerate(ep.members):
        out = (f"{i + 1:02x}" * 32, 1, m.premium_sats)
        inputs.append(out)
        records[m.member_id] = {"new_vault": True,
                                "roll_charged": True,
                                "contribution_outpoints": [out]}
    carryover = 400_000 - sum(m.premium_sats for m in ep.members) + 1_000
    inputs.append(("cc" * 32, 0, carryover))
    consolidation = ep.consolidation_tx(inputs, 1_000)
    outpoint = (f.txid_of(consolidation), 0)
    terms = {"epoch_seconds": 604_800, "stability_rate_bps": 300,
             "reference_price_cents": REF, "early_cover": early,
             "members": records,
             "carryover_outpoint": ("cc" * 32, 0),
             "carryover_sats": carryover,
             "consolidation_fee_sats": 1_000,
             "cap": {"ladder": cap_ladder.CapLadder(MAT - 7 * 86_400),
                     "other_insured_supply_usd_cents": 0,
                     "cohort_supply_usd_cents": ep.supply_cents,
                     "fund_usd_cents": 400_000 * REF // 100_000_000}}
    ann = cohort.make_announcement(
        (11).to_bytes(32, "big"), (13).to_bytes(32, "big"),
        event_id="usd-fix", currency="USD", maturity=MAT,
        now=MAT - 7 * 86_400)
    deep = cohort.bucket_for_price(3_600_000)
    shallow = ep.draw_buckets()[-1]     # has a remainder
    ep.draw_buckets = lambda: [deep, shallow]
    package = {"consolidation": [
        [ep.sign_plain(s, consolidation, i) for s in SECRETS]
        for i in range(len(inputs))]}
    for bucket in (deep, shallow):
        point = f.bucket_adaptor(ann, bucket)
        package[("stress", bucket)] = [
            ep.sign_draw(s, outpoint, bucket, MAT, point)
            for s in SECRETS]
        tx, plan = ep.draw_tx(outpoint, bucket, MAT)
        if plan["remainder_sats"]:
            dissolution, _ = ep.dissolution_tx(
                (f.txid_of(tx), len(tx["outputs"]) - 1),
                plan["remainder_sats"])
            package[("remainder", "stress", bucket)] = [
                ep.sign_plain(s, dissolution) for s in SECRETS]
    dissolution, _ = ep.dissolution_tx(outpoint, 400_000)
    package["dissolution"] = [ep.sign_plain(s, dissolution)
                              for s in SECRETS]
    return ann, outpoint, terms, package, shallow


class PackageBinds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ep = epoch()
        (cls.ann, cls.outpoint, cls.terms, cls.package,
         cls.shallow) = terms_and_package(cls.ep)

    def verify(self, package=None, terms="same", ann=None,
               locktime=MAT):
        return f.verify_epoch_package(
            self.ep, self.outpoint,
            [("stress", ann or self.ann, locktime)],
            self.package if package is None else package,
            self.terms if terms == "same" else terms)

    def test_honest_package_verifies_whole(self):
        self.assertEqual(self.verify(), [])

    def test_no_terms_fails_closed(self):
        self.assertTrue(any("H2" in x for x in self.verify(terms=None)))

    def test_missing_remainder_dissolution_named(self):
        package = {k: v for k, v in self.package.items()
                   if not (isinstance(k, tuple) and k[0] == "remainder")}
        self.assertTrue(any("H4" in x
                            for x in self.verify(package=package)))

    def test_wrong_currency_maturity_locktime(self):
        ann = dict(self.ann, currency="EUR")
        self.assertTrue(any("currency/maturity" in x
                            for x in self.verify(ann=ann)))
        self.assertTrue(any("locktime" in x
                            for x in self.verify(locktime=MAT + 1)))

    def test_shaved_contribution_and_invented_carryover(self):
        terms = copy.deepcopy(self.terms)
        terms["members"]["a"]["contribution_outpoints"] = [
            ("01" * 32, 1, 1_000)]
        self.assertTrue(any("do not sum" in x
                            for x in self.verify(terms=terms)))
        terms = copy.deepcopy(self.terms)
        terms["carryover_sats"] += 50_000
        self.assertTrue(any("carryover" in x
                            for x in self.verify(terms=terms)))

    def test_premium_priced_for_another_rate_fails(self):
        terms = copy.deepcopy(self.terms)
        terms["stability_rate_bps"] = 975   # curve rate, not paid
        self.assertTrue(any("derived contribution" in x
                            for x in self.verify(terms=terms)))

    def test_over_cap_and_asserted_fund_figure_fail(self):
        terms = copy.deepcopy(self.terms)
        terms["cap"]["other_insured_supply_usd_cents"] = \
            cap_ladder.CAP_TIERS_USD_CENTS[0]
        self.assertTrue(any("cap" in x
                            for x in self.verify(terms=terms)))
        terms = copy.deepcopy(self.terms)
        terms["cap"]["fund_usd_cents"] = 10**12
        self.assertTrue(any("reference price" in x
                            for x in self.verify(terms=terms)))


class MoneyRules(unittest.TestCase):
    def test_grace_is_named_and_enforced(self):
        ep = epoch()
        for bad in (MAT + 1, MAT + 3_600,
                    MAT + 3_600 + f.DISSOLUTION_GRACE_SECONDS - 1):
            with self.assertRaises(f.FundL1Error):
                f.EpochFund("USD", MAT, ep.members, 400_000, 1_000,
                            1_000, bad)
        f.EpochFund("USD", MAT, ep.members, 400_000, 1_000, 1_000,
                    MAT + 3_600 + f.DISSOLUTION_GRACE_SECONDS)

    def test_dust_reallocates_and_conserves_deep(self):
        keys = [bip340.pubkey_from_secret((i + 20).to_bytes(32, "big"))
                for i in range(16)]
        members = tuple(f.Member(
            f"m{i}", keys[i], b"\x51\x20" + keys[i], 1_000_000,
            9_000_000 - i * 100_000, "2x", premium_sats=100,
            cumulative_contribution_sats=1_000) for i in range(16))
        ep = f.EpochFund("USD", MAT, members, 16_000, 1_500, 1_500,
                         MAT + 30 * 86_400)
        buckets = ep.draw_buckets()
        self.assertEqual(buckets[0], 0)   # deepest bucket has a draw
        for bucket in (0, buckets[len(buckets) // 2], buckets[-1]):
            plan = ep.draw_plan(bucket)
            self.assertEqual(sum(plan["payouts_sats"])
                             + plan["remainder_sats"]
                             + plan["miner_fee_sats"], 16_000)
            self.assertTrue(any(plan["payouts_sats"]))
            self.assertTrue(all(p == 0 or p >= f.DUST_SATS
                                for p in plan["payouts_sats"]))
        tx, payouts = ep.dissolution_tx(("ab" * 32, 0), 2_500)
        self.assertEqual(sum(payouts), 1_000)  # stated fee, exact

    def test_relay_fee_floor(self):
        ep = epoch()
        with self.assertRaises(f.FundL1Error):
            f.EpochFund("USD", MAT, ep.members, 400_000, 1, 1_000,
                        MAT + 30 * 86_400)
        self.assertGreater(f.min_miner_fee_sats(64), 4_000)

    def test_curve_top_prices_and_risk_orders(self):
        for rate in (801, 975, 1_200):
            self.assertGreater(f.epoch_premium_sats(
                1_000_000, 9_000_000, epoch_seconds=604_800,
                stability_rate_bps=rate)["total_sats"], 8_500)
        base = contribution(1_000_000, 9_000_000, "2x")
        safer = contribution(1_000_000, 9_000_000, "1.5x")
        higher = contribution(1_000_000, 12_000_000, "2x")
        # M6's reproduced subsidy, reversed: 1.5x pays less, the
        # high-P0 2x (smaller collateral, closer floor) pays more.
        self.assertLess(safer, base)
        self.assertGreater(higher, base)
        self.assertEqual((base, safer, higher), (18_683, 13_383, 21_135))

    def test_terms_derive_n_of_n_or_refuse(self):
        own = b"\x51\x20" + KEYS[0]
        with self.assertRaises(f.FundL1Error):
            f.insured_terms(1_000_000, 9_000_000, "2x",
                            member_xonly_keys=KEYS,
                            fund_script_pubkey=own,
                            premium_sats=8_500, epoch_id="e")
        terms = f.insured_terms(1_000_000, 9_000_000, "2x",
                                member_xonly_keys=KEYS,
                                premium_sats=8_500, epoch_id="e")
        self.assertEqual(terms["fee_output"]["script_pubkey"],
                         f.fund_output(KEYS)[0])


class EarlyTranchePays(unittest.TestCase):
    def test_checkpoint_reveal_completes_exactly_its_band(self):
        ep = epoch(early=True)
        tranche = f.EarlyTranche(ep, 100_000)
        bands = tranche.bands()
        self.assertEqual(len(bands), 191)
        checkpoint = (MAT - 3 * 86_400) // 21_600 * 21_600
        event = es.CohortCheckpointEvent(
            currency="USD", checkpoint=checkpoint, now=MAT - 7 * 86_400)
        ann = event.announcement
        bucket = cohort.bucket_for_price(3_600_000)   # crash mid-epoch
        band = next(b for b in bands if b[0] <= bucket <= b[1])
        outpoint = ("cd" * 32, 0)
        tx, plan = tranche.draw_tx(outpoint, band, checkpoint)
        self.assertTrue(any(plan["payouts_sats"]))
        self.assertEqual(sum(plan["payouts_sats"])
                         + plan["remainder_sats"]
                         + plan["miner_fee_sats"], 100_000)
        sighash = f.tapscript_sighash(tx, 0, ep.leaf_script)
        point = tranche.band_adaptor(ann, band)
        presigs = [f.adaptor_sign(s, sighash, point) for s in SECRETS]
        reveal = event.attest_bucket(bucket, [1, 2, 3, 4, 5, 6])
        self.assertEqual(es.verify_checkpoint_reveal(ann, reveal), [])
        secret = sum(int(x, 16) for x in reveal["digit_secrets"][:5]) \
            % bip340._N
        for key, pre in zip(KEYS, presigs):
            self.assertTrue(bip340.schnorr_verify(
                key, sighash, f.adaptor_adapt(pre, secret)))
        # A neighbouring band's draw does not open with this reveal.
        other = bands[bands.index(band) - 1]
        tx2, _ = tranche.draw_tx(outpoint, other, checkpoint)
        sighash2 = f.tapscript_sighash(tx2, 0, ep.leaf_script)
        pre2 = f.adaptor_sign(SECRETS[0], sighash2,
                              tranche.band_adaptor(ann, other))
        self.assertFalse(bip340.schnorr_verify(
            KEYS[0], sighash2, f.adaptor_adapt(pre2, secret)))

    def test_maturity_only_is_printed_not_implied(self):
        terms = f.insured_terms(1_000_000, 9_000_000, "2x",
                                member_xonly_keys=KEYS,
                                premium_sats=8_500, epoch_id="e")
        self.assertEqual(terms["cover"],
                         "maturity_only_early_exit_forfeits_cover")


if __name__ == "__main__":
    unittest.main()
