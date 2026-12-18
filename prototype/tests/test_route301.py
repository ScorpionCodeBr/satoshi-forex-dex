# Routed tail 301, safe shape (route301.py; council in
# docs/route301-exit-only-council-2026-12-17.md): the atomic
# gap+draw+fresh-mint route proved a trap with numbers, the
# exit-only route built, the zero-shortfall mint leg removed
# 2026-12-18 (M5), hostile stored routes refused.
# Offline emulation, test keys, no real funds.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import insurance  # noqa: E402
import lifecycle  # noqa: E402
import route301  # noqa: E402
import stress_twap  # noqa: E402
import test_composed_cap_ladder as F  # noqa: E402
import test_engine as E  # noqa: E402

NOW = F.NOW
FACE = 1_000_000            # US$ 10,000
P0 = 9_000_000              # BTC US$ 90,000
TOTAL = 22_222_222          # 2 * floor(1e6 * 1e8 / 9e6)
CRASH = 3_600_000           # -60%
FLOOR = 4_500_000


def keeper(out=None, ladder=True):
    k = F.make_keeper(with_ladder=ladder)
    F.open_vault(k, "v1", "USD", FACE)
    minted = k.mint("v1", F.signed(twap_end=NOW - 300),
                    stress_fired=False, breaker_active=False, now=NOW)
    assert minted.applied, minted.failures
    if out:
        F.open_vault(k, "v2", out[0], out[1])
    return k


def gap_round(price=CRASH, offset=60):
    return F.signed(price, twap_end=NOW - offset)


def exit_only(route, price=CRASH, **kw):
    return route.execute("v1", gap_round(price), stress_fired=False,
                         breaker_active=False, now=NOW, **kw)


class TrapNumbersTest(unittest.TestCase):
    def test_same_face_mint_never_funded_below_floor(self):
        # The arithmetic that kills the advertised route, both
        # classes, from one cent below the floor to -80%:
        # collateral+fee strictly exceeds the whole vault.
        for cls, total, floor in (("2x", TOTAL, FLOOR),
                                  ("1.5x", 33_333_333, 3_000_000)):
            for p1 in (floor - 1, floor * 4 // 5, floor // 2,
                       P0 // 5):
                if p1 >= floor:
                    continue
                coll = lifecycle.collateral_sats(p1, FACE)
                fee = lifecycle.fee_sats(coll, lifecycle.MINT_FEE_BPS)
                self.assertGreater(coll + fee, total, (cls, p1))
        coll = lifecycle.collateral_sats(CRASH, FACE)
        self.assertEqual(
            (coll, lifecycle.fee_sats(coll, lifecycle.MINT_FEE_BPS)),
            (27_777_777, 27_777))          # deficit 5,583,332
        self.assertEqual(coll + 27_777 - TOTAL, 5_583_332)

    def test_fund_thinness_and_first_come_race(self):
        # 5% target per vault at P0 vs the -60% shortfall; ten
        # identical obligations against that fund, first-come.
        fund_one = 555_555
        _owed, _ded, short = insurance.gap_obligation_sats(
            FACE, CRASH, TOTAL)
        self.assertEqual(short, 5_416_668)
        self.assertEqual(short * 100 // fund_one, 975)   # 9.75x
        fund, paid = fund_one * 10, []
        for _ in range(10):
            covered = min(fund, short)
            paid.append(covered)
            fund -= covered
        self.assertEqual(paid[:3], [5_416_668, 138_882, 0])
        self.assertEqual(fund_one * 10 // 10, 555_555)  # pro-rata

    def test_boundary_cliff_measured_route_adds_zero(self):
        # Seven days in: redeem at the floor vs gap one cent
        # below. The cliff is the waived 10 bp fee plus the
        # whole stability payable -- pre-existing policy, named.
        later = NOW + 7 * 86_400
        day = datetime.datetime.fromtimestamp(
            later, datetime.timezone.utc).date().isoformat()
        k = keeper()
        redeemed = k.redeem(
            "v1", F.signed(FLOOR, twap_end=later - 60, now=later,
                           ecb_date=day),
            stress_fired=False, breaker_active=False, now=later)
        self.assertTrue(redeemed.applied, redeemed.failures)
        self.assertEqual(
            (redeemed.entry["fee_sats"],
             redeemed.entry["stability_paid_sats"],
             redeemed.entry["user_net_after_stability_sats"]),
            (22_222, 6_392, 22_193_608))
        k = keeper()
        route = route301.Route301(k)
        entry = route.execute(
            "v1", F.signed(FLOOR - 1, twap_end=later - 60,
                           now=later, ecb_date=day),
            stress_fired=False, breaker_active=False, now=later)
        self.assertEqual(entry["proceeds_sats"] - 22_193_608, 28_614)
        self.assertEqual(entry["shortfall_sats"], 0)
        # And exactly the manual sequence's sats: 0 added.
        k2 = keeper()
        manual = k2.gap_settle(
            "v1", F.signed(FLOOR - 1, twap_end=later - 60,
                           now=later, ecb_date=day),
            stress_fired=False, breaker_active=False, now=later)
        self.assertEqual(manual.entry["user_sats"],
                         entry["proceeds_sats"])
        self.assertEqual(manual.entry["stability_unpaid_sats"], 6_392)


class ExitRouteTest(unittest.TestCase):
    def test_drawn_exit_pause_same_sequence_and_replays(self):
        k = keeper()
        route = route301.Route301(k)
        q = route.quote("v1", gap_round(), breaker_active=False)
        self.assertEqual(
            (q.proceeds_sats, q.owed_sats, q.deductible_sats,
             q.shortfall_sats, q.fund_sats_before,
             q.covered_escrow_sats, q.uncovered_sats),
            (TOTAL, 27_777_778, 138_888, 5_416_668, 5_555, 5_555,
             5_411_113))
        entry = exit_only(route)
        # Escrow is not proceeds; haircut final; pause recorded
        # in the same sequence, no manual call to race.
        self.assertEqual(entry["proceeds_sats"], TOTAL)
        self.assertEqual(entry["covered_escrow_sats"], 5_555)
        self.assertTrue(k.cap_scaling_paused("USD"))
        self.assertEqual([e["kind"] for e in k.journal[-3:]],
                         ["gap_settle", "draw", "cap_draw"])
        self.assertEqual(k.fund_sats("USD"), 0)
        self.assertEqual(k.engine.supply_cents("USD"), 0)
        reloaded = route301.Route301.from_dict(route.to_dict())
        self.assertEqual(reloaded.journal, route.journal)
        self.assertTrue(reloaded.keeper.cap_scaling_paused("USD"))
        # The pause bites the ordinary mint path too.
        F.open_vault(k, "v3", "USD", 100_000)
        with self.assertRaises(Exception):
            k.mint("v3", F.signed(CRASH, twap_end=NOW - 120),
                   stress_fired=False, breaker_active=False, now=NOW)

    def test_mint_after_shortfall_refused_nothing_burned(self):
        k = keeper(out=("USD", 100_000))   # tiny: fundable, still no
        route = route301.Route301(k)
        before = copy.deepcopy(k.to_dict())
        with self.assertRaises(route301.Route301Error) as ctx:
            exit_only(route, mint_vault_id="v2",
                      mint_round=gap_round(CRASH, 120))
        self.assertIn("pauses minting", str(ctx.exception))
        self.assertEqual(k.to_dict(), before)
        # Same unburned round then exits cleanly.
        self.assertEqual(exit_only(route)["shortfall_sats"], 5_416_668)

    def test_cross_currency_and_escrow_funded_mints_refused(self):
        k = keeper(out=("EUR", 100_000))
        q = route301.Route301(k).quote(
            "v1", gap_round(FLOOR - 1), breaker_active=False,
            mint_vault_id="v2", mint_round=gap_round(FLOOR - 1, 120))
        self.assertTrue(any("cross-currency" in r
                            for r in q.mint_refusals))
        k = keeper(out=("USD", FACE))      # same face, deductible band
        q = route301.Route301(k).quote(
            "v1", gap_round(FLOOR - 1), breaker_active=False,
            mint_vault_id="v2", mint_round=gap_round(FLOOR - 1, 120))
        self.assertEqual(q.shortfall_sats, 0)
        self.assertTrue(any("escrow is not" in r
                            for r in q.mint_refusals))

    def test_zero_shortfall_mint_refused_m5(self):
        # 2026-12-18 M5: this exact mint used to be admitted
        # (collateral 20,000,004, fee 20,000). The band re-levers
        # 99.9% of face with fresh insurance one cent above a
        # 1-satoshi pause trigger, so the leg is gone; the exit
        # itself still works on the same unburned round.
        k = keeper(out=("USD", 900_000))
        route = route301.Route301(k)
        before = copy.deepcopy(k.to_dict())
        with self.assertRaises(route301.Route301Error) as ctx:
            route.execute(
                "v1", gap_round(FLOOR - 1), stress_fired=False,
                breaker_active=False, now=NOW, mint_vault_id="v2",
                mint_round=gap_round(FLOOR - 1, 120))
        self.assertIn("M5", str(ctx.exception))
        self.assertEqual(k.to_dict(), before)
        entry = route.execute("v1", gap_round(FLOOR - 1),
                              stress_fired=False,
                              breaker_active=False, now=NOW)
        self.assertEqual((entry["shortfall_sats"],
                          entry["mint_vault_id"]), (0, None))
        self.assertFalse(k.cap_scaling_paused("USD"))
        self.assertEqual(route301.Route301.from_dict(
            route.to_dict()).journal, route.journal)

    def test_breaker_exit_works_mint_refused(self):
        sel = stress_twap.select_attested_price(
            *[x * 3 // 4 for x in (6_300_000, 4_410_000, 5_355_000,
                                  4_646_250, 7_650_000)])
        self.assertEqual(sel.attested_price_cents, 3_484_687)
        rnd = E.signed(sel, tier="stress", twap_end=NOW - 60)
        k = keeper(out=("USD", 100_000))
        route = route301.Route301(k)
        q = route.quote("v1", rnd, breaker_active=True,
                        mint_vault_id="v2",
                        mint_round=gap_round(CRASH, 120))
        self.assertTrue(any("breaker" in r for r in q.mint_refusals))
        entry = route.execute("v1", rnd, stress_fired=True,
                              breaker_active=True, now=NOW)
        self.assertGreater(entry["shortfall_sats"], 0)
        self.assertTrue(k.cap_scaling_paused("USD"))

    def test_already_paused_and_future_ladder_event(self):
        k = keeper(out=("USD", 100_000))
        k.record_cap_draw("USD", NOW + 10_000)   # future-dated pause
        route = route301.Route301(k)
        q = route.quote("v1", gap_round(FLOOR - 1),
                        breaker_active=False, mint_vault_id="v2",
                        mint_round=gap_round(FLOOR - 1, 120))
        self.assertTrue(any("already" in r for r in q.mint_refusals))
        # The exit itself is never blocked by the ladder clock.
        entry = exit_only(route)
        self.assertEqual(entry["pause_at"], NOW + 10_000)

    def test_refusals_by_name(self):
        with self.assertRaises(route301.Route301Error):
            route301.Route301(keeper(ladder=False))
        route = route301.Route301(keeper())
        for price in (FLOOR, P0, 2 * P0 + 1):
            with self.assertRaises(route301.Route301Error):
                route.quote("v1", gap_round(price),
                            breaker_active=False)
        with self.assertRaises(route301.Route301Error):
            route.quote("ghost", gap_round(), breaker_active=False)
        with self.assertRaises(route301.Route301Error):
            route.quote("v1", {"junk": 1}, breaker_active=False)
        with self.assertRaises(route301.Route301Error):
            route.quote("v1", gap_round(), breaker_active=1)
        # A booking rejection on the clone (stale round) leaves
        # the real keeper byte-identical.
        k = keeper()
        route = route301.Route301(k)
        before = copy.deepcopy(k.to_dict())
        with self.assertRaises(route301.Route301Error):
            route.execute("v1", F.signed(CRASH, twap_end=NOW - 90_000),
                          stress_fired=False, breaker_active=False,
                          now=NOW)
        self.assertEqual(k.to_dict(), before)


class HostileReplayTest(unittest.TestCase):
    def drawn(self):
        route = route301.Route301(keeper())
        exit_only(route)
        return route.to_dict()

    def rechain(self, data):
        prev = route301.GENESIS
        for e in data["journal"]:
            e["prev_hash"] = prev
            e["entry_hash"] = route301._hash(e)
            prev = e["entry_hash"]
        return data

    def test_forgeries_fail_even_rechained(self):
        cases = []
        d = self.drawn(); d["journal"][0]["covered_escrow_sats"] += 1
        cases.append(d)
        d = self.drawn()   # escrow smuggled into proceeds
        d["journal"][0]["proceeds_sats"] += 5_555
        cases.append(d)
        d = self.drawn()   # pause dropped from the claim
        d["journal"][0]["composed_seqs"] = \
            d["journal"][0]["composed_seqs"][:2]
        cases.append(d)
        d = self.drawn()   # mint claimed on a drawn exit
        d["journal"][0]["mint_vault_id"] = "v2"
        cases.append(d)
        d = self.drawn(); d["journal"][0]["route_version"] = 2
        cases.append(d)
        d = self.drawn(); d["journal"][0]["shortfall_sats"] = 0
        cases.append(d)
        d = self.drawn()   # second route claiming the same legs
        twin = copy.deepcopy(d["journal"][0]); twin["seq"] = 1
        d["journal"].append(twin)
        cases.append(d)
        for i, data in enumerate(cases):
            with self.assertRaises(route301.Route301Error, msg=i):
                route301.Route301.from_dict(self.rechain(data))
        d = self.drawn(); d["version"] = 2
        with self.assertRaises(route301.Route301Error):
            route301.Route301.from_dict(d)


class M5CliffPricedTest(unittest.TestCase):
    """The cliff, priced where it lives (council 2026-12-18):
    ledger-only, growing with the payable, flat on L1 gross."""

    def test_l1_gross_is_flat_ledger_cliff_is_fee_plus_payable(self):
        step0 = lifecycle.cet_payout(P0, FACE, TOTAL, 0, "2x", 2)
        tail = lifecycle.cet_payout(P0, FACE, TOTAL, 301, "2x", 2)
        # No CET output collects a protocol fee on any outcome, so
        # on L1 the boundary pays the whole vault on both sides.
        self.assertEqual(step0["user_sats"], tail["user_sats"])
        self.assertEqual(tail["user_sats"], TOTAL)
        fee = lifecycle.redeem_fee_for_outcome(0, TOTAL)[1]
        self.assertEqual(fee, 22_222)
        self.assertEqual(lifecycle.redeem_fee_for_outcome(301, TOTAL),
                         (0, 0))
        # Payable at 300 bp/yr on the user side: 6,392 in 7 days
        # (the measured 28,614 cliff), 333,333 in a year at the same
        # collateral -- the cliff grows with lineage age, about
        # 12.9 bp of the vault at a week, 160 bp at a year.
        user = TOTAL // 2
        self.assertEqual(user * 300 * 7 // (10_000 * 365), 6_392)
        self.assertEqual(fee + 6_392, 28_614)
        self.assertEqual(user * 300 // 10_000, 333_333)

    def test_deductible_band_relever_numbers(self):
        # One cent of price is the whole pause trigger.
        self.assertEqual(
            insurance.gap_obligation_sats(FACE, 4_477_501, TOTAL)[2], 0)
        self.assertEqual(
            insurance.gap_obligation_sats(FACE, 4_477_500, TOTAL)[2], 1)
        # At floor-1 the proceeds fund 999,000 of 1,000,000 cents;
        # a second -60% presents 10,822,523 sats for a 22,200 fee.
        coll = lifecycle.collateral_sats(FLOOR - 1, 999_000)
        self.assertEqual((coll, lifecycle.fee_sats(coll, 10)),
                         (22_200_004, 22_200))
        self.assertLessEqual(coll + 22_200, TOTAL)
        self.assertEqual(
            insurance.gap_obligation_sats(999_000, 1_799_999,
                                          2 * coll)[2], 10_822_523)


if __name__ == "__main__":
    unittest.main()
