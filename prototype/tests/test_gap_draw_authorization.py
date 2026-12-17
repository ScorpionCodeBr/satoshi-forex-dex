# Offline tests for DECISIONS.md section 19: draw /
# draw_in_kind authorization and proof. The event
# authorizes, never a person: a journaled gap settlement
# (attested price below the CET floor) derives the only
# drawable obligation, the caller supplies only its
# reference, covered sats/cents land in the currency's
# holder-settlement escrow, each draw is single-use, and
# legacy caller-asserted entries load only as exact
# pre-section-19 history before the monotone cutover.
#
# Expected amounts are hand-computed literals (arithmetic
# in the comments), never re-derived by replicating the
# implementation's formula as its own oracle. Fixture:
# mint 10,000 USD cents at BASE 9,000,000 cents locks
# 111,111 sats per side (total 222,222), mint fee 111,
# fund floor(111/2) = 55. Gap at 3,600,000 (0.4x BASE):
# owed ceil(10,000 * 10^8 / 3,600,000) = 277,778,
# deductible floor(50 bps of 277,778) = 1,388, shortfall
# 277,778 - 222,222 - 1,388 = 54,168, covered 55,
# uncovered 54,113, in-kind obligation
# floor(54,113 * 3,600,000 / 10^8) = 1,948 cents.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                       / "oracle"))

import attestation_v2  # noqa: E402
import composed  # noqa: E402
import engine  # noqa: E402
import insurance  # noqa: E402
import lifecycle  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}
USER_KEY = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")
HP_KEY = bytes.fromhex(
    "02f9308a019258c31049344f85a89d5229b531c845836f99b08601f113bce036f9")
USD = 100
BASE = 90_000 * USD
GAP_PRICE = 36_000 * USD
DAY = 86_400


def signed(price_cents=BASE, twap_end=NOW, now=NOW,
           ecb_date="2026-12-10"):
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None,
        price_cents)
    rnd, halts = attestation_v2.build_round_v2(
        selection=selection, twap_end=twap_end,
        btc_usd_spot_prices={"coinbase": 90_010.0,
                             "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0,
                             "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date=ecb_date, threshold_tier="normal",
        oracle_set_id=ORACLE_SET_ID, now=now)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS["normal"])


def open_and_mint(keeper, vault_id="vault-1",
                  twap_end=NOW - 300):
    keeper.engine.open_vault(
        vault_id, currency="USD", mint_cents=10_000,
        user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
    result = keeper.mint(vault_id, signed(twap_end=twap_end),
                         stress_fired=False,
                         breaker_active=False, now=NOW)
    assert result.applied, result.failures
    return result


def gap(keeper, vault_id="vault-1", price_cents=GAP_PRICE,
        twap_end=NOW, now=NOW):
    result = keeper.gap_settle(
        vault_id, signed(price_cents, twap_end=twap_end,
                         now=now),
        stress_fired=False, breaker_active=False, now=now)
    assert result.applied, result.failures
    return result


def rechain(journal, module):
    prev = module.GENESIS_PREV_HASH
    for seq, entry in enumerate(journal):
        entry["seq"] = seq
        entry["prev_hash"] = prev
        entry["entry_hash"] = module._entry_hash(entry)
        prev = entry["entry_hash"]


class GapObligationMathTest(unittest.TestCase):
    def test_council_example_hand_literals(self):
        # Council vector: mint 1,000,000 cents, total
        # collateral 20,000,000 sats, p1 4,000,000:
        # owed 25,000,000, deductible 125,000, shortfall
        # 4,875,000.
        self.assertEqual(
            insurance.gap_obligation_sats(
                1_000_000, 4_000_000, 20_000_000),
            (25_000_000, 125_000, 4_875_000))

    def test_ceiling_owed_and_floor_deductible(self):
        # burned 1, p1 3: owed ceil(10^8/3) = 33,333,334;
        # deductible floor(33,333,334 * 50 / 10,000) =
        # floor(166,666.67) = 166,666.
        self.assertEqual(
            insurance.gap_obligation_sats(1, 3, 0),
            (33_333_334, 166_666, 33_166_668))

    def test_malformed_inputs_refuse(self):
        for args in ((0, 3, 0), (1, 0, 0), (1, 3, -1),
                     (True, 3, 0), (1, True, 0),
                     (1.5, 3, 0), ("1", 3, 0)):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(args)):
                insurance.gap_obligation_sats(*args)


class GapSettlementTest(unittest.TestCase):
    def test_gap_settlement_exact_and_obligation(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        fees_before = keeper.engine.fees_sats
        result = gap(keeper)
        entry, eng = result.entry, result.engine_entry
        self.assertEqual(eng["kind"], "gap_settlement")
        self.assertEqual(eng["user_sats"], 222_222)
        self.assertEqual(eng["hp_sats"], 0)
        self.assertEqual(eng["burned_cents"], 10_000)
        # No redeem fee is charged on a gap settlement.
        self.assertEqual(keeper.engine.fees_sats, fees_before)
        self.assertEqual(keeper.engine.supply_cents("USD"), 0)
        self.assertEqual(
            keeper.engine.vault("vault-1")["status"],
            "gap_settled")
        self.assertEqual(entry["owed_sats"], 277_778)
        self.assertEqual(entry["deductible_sats"], 1_388)
        self.assertEqual(entry["shortfall_sats"], 54_168)
        self.assertEqual(entry["obligation_ref"], entry["seq"])
        obligation = keeper.obligation(entry["seq"])
        self.assertEqual(obligation["currency"], "USD")
        self.assertEqual(obligation["shortfall_sats"], 54_168)
        self.assertFalse(obligation["drawn"])
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.obligations(),
                         keeper.obligations())

    def test_gap_at_or_above_floor_refuses_before_booking(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        before = keeper.to_dict()
        # Exactly 0.5x BASE is in CET range: redeem's path.
        for price in (45_000 * USD, BASE):
            with self.assertRaises(insurance.InsuranceError):
                keeper.gap_settle(
                    "vault-1", signed(price),
                    stress_fired=False, breaker_active=False,
                    now=NOW)
            self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(keeper.obligations(), {})

    def test_zero_shortfall_gap_creates_no_obligation(self):
        # At 44,900.00 (below floor): owed 222,718,
        # deductible 1,113, collateral + deductible covers
        # owed, shortfall 0 -- no obligation, and the gap
        # entry itself is the cutover (legacy test below).
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        result = gap(keeper, price_cents=44_900 * USD)
        self.assertEqual(result.entry["owed_sats"], 222_718)
        self.assertEqual(result.entry["deductible_sats"],
                         1_113)
        self.assertEqual(result.entry["shortfall_sats"], 0)
        self.assertIsNone(result.entry["obligation_ref"])
        self.assertEqual(keeper.obligations(), {})

    def test_stability_unpaid_recorded_never_obligation(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        # 30 days at 3% on 111,111 sats: floor(111,111 *
        # 300 * 30 / (10,000 * 365)) = 273 sats payable.
        later = NOW + 30 * DAY
        ecb_date = datetime.datetime.fromtimestamp(
            later, datetime.timezone.utc).date().isoformat()
        result = keeper.gap_settle(
            "vault-1",
            signed(GAP_PRICE, twap_end=later, now=later,
                   ecb_date=ecb_date),
            stress_fired=False, breaker_active=False, now=later)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.entry["payable_before_sats"],
                         273)
        self.assertEqual(
            result.entry["stability_unpaid_sats"], 273)
        self.assertEqual(keeper.stability_unpaid_sats("USD"),
                         273)
        # The only obligation is the peg shortfall; the
        # unpaid stability created none of its own.
        self.assertEqual(len(keeper.obligations()), 1)
        self.assertEqual(
            keeper.obligation(
                result.entry["obligation_ref"])
            ["shortfall_sats"], 54_168)


class DrawAuthorizationTest(unittest.TestCase):
    def keeper_with_obligation(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        result = gap(keeper)
        return keeper, result.entry["obligation_ref"]

    def test_draw_without_obligation_refuses(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        before = keeper.to_dict()
        for bad in (0, 1, -1, True, 1.5, "0", None, 999_999):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.draw(bad)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.draw_in_kind(bad)
            self.assertEqual(keeper.to_dict(), before)

    def test_draw_pays_escrow_not_caller_single_use(self):
        keeper, ref = self.keeper_with_obligation()
        entry = keeper.draw(ref)
        self.assertEqual(entry["covered_sats"], 55)
        self.assertEqual(entry["uncovered_sats"], 54_113)
        self.assertEqual(keeper.fund_sats("USD"), 0)
        self.assertEqual(
            keeper.holder_settlement_escrow_sats("USD"), 55)
        # No caller/HP/keeper ledger received anything.
        self.assertEqual(keeper.hp_claimable_sats("USD"), 0)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         0)
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.draw(ref)
        self.assertEqual(keeper.to_dict(), before)

    def test_uncovered_final_no_second_draw_when_refunded(self):
        keeper, ref = self.keeper_with_obligation()
        keeper.draw(ref)
        # Recompose the fund with a second mint; the first
        # obligation's uncovered remainder stays final.
        open_and_mint(keeper, "vault-2", twap_end=NOW - 360)
        self.assertGreater(keeper.fund_sats("USD"), 0)
        with self.assertRaises(insurance.InsuranceError):
            keeper.draw(ref)
        self.assertEqual(keeper.uncovered_sats("USD"), 54_113)

    def test_in_kind_before_sats_and_partial_and_reuse(self):
        keeper, ref = self.keeper_with_obligation()
        keeper.credit_in_kind("USD", 1_000)
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.draw_in_kind(ref)
        self.assertEqual(keeper.to_dict(), before)
        keeper.draw(ref)
        entry = keeper.draw_in_kind(ref)
        self.assertEqual(entry["obligation_cents"], 1_948)
        self.assertEqual(entry["amount_cents"], 1_000)
        self.assertEqual(entry["uncovered_cents"], 948)
        self.assertEqual(
            keeper.holder_settlement_escrow_cents("USD"),
            1_000)
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.draw_in_kind(ref)
        self.assertEqual(keeper.to_dict(), before)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_in_kind_full_payment_leaves_balance(self):
        keeper, ref = self.keeper_with_obligation()
        keeper.credit_in_kind("USD", 5_000)
        keeper.draw(ref)
        entry = keeper.draw_in_kind(ref)
        self.assertEqual(entry["amount_cents"], 1_948)
        self.assertEqual(entry["uncovered_cents"], 0)
        self.assertEqual(keeper.in_kind_cents("USD"), 3_052)
        self.assertEqual(
            keeper.holder_settlement_escrow_cents("USD"),
            1_948)


class LegacyCutoverTest(unittest.TestCase):
    def legacy_data(self, keeper, kind, currency, amount):
        data = copy.deepcopy(keeper.to_dict())
        balances = keeper.balances(currency)
        if kind == "draw":
            covered = min(balances["fund_sats"], amount)
            entry = {"kind": "draw", "currency": currency,
                     "shortfall_sats": amount,
                     "covered_sats": covered,
                     "uncovered_sats": amount - covered,
                     "fund_balance_after":
                         balances["fund_sats"] - covered,
                     "draws_after": balances["draws"] + 1}
        else:
            entry = {"kind": "in_kind_draw",
                     "currency": currency,
                     "amount_cents": amount,
                     "in_kind_balance_after":
                         balances["in_kind_cents"] - amount,
                     "in_kind_drawn_after":
                         balances["in_kind_drawn_cents"]
                         + amount}
        data["journal"].append(entry)
        rechain(data["journal"], insurance)
        return data

    def test_legacy_entries_load_as_exact_history(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        keeper.credit_in_kind("USD", 500)
        data = self.legacy_data(keeper, "draw", "USD", 500)
        loaded = insurance.InsuranceKeeper.from_dict(data)
        self.assertEqual(loaded.drawn_sats("USD"), 55)
        self.assertEqual(loaded.uncovered_sats("USD"), 445)
        # Escrow is a section 19 destination: legacy draws
        # credit none.
        self.assertEqual(
            loaded.holder_settlement_escrow_sats("USD"), 0)
        data = self.legacy_data(loaded, "in_kind_draw",
                                "USD", 200)
        loaded = insurance.InsuranceKeeper.from_dict(data)
        self.assertEqual(loaded.in_kind_cents("USD"), 300)
        self.assertEqual(loaded.in_kind_drawn_cents("USD"),
                         200)

    def test_legacy_after_gap_settlement_fails_rechained(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        keeper.credit_in_kind("USD", 500)
        gap(keeper)
        for kind, amount in (("draw", 10),
                             ("in_kind_draw", 10)):
            data = self.legacy_data(keeper, kind, "USD",
                                    amount)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=kind):
                insurance.InsuranceKeeper.from_dict(data)

    def test_legacy_after_current_draw_fails_rechained(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        result = gap(keeper)
        keeper.draw(result.entry["obligation_ref"])
        data = self.legacy_data(keeper, "draw", "USD", 10)
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)

    def test_forged_current_draw_fails_rechained(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_and_mint(keeper)
        result = gap(keeper)
        keeper.draw(result.entry["obligation_ref"])
        index = len(keeper.journal) - 1
        for field, value in (
                ("covered_sats", 56),
                ("uncovered_sats", 54_112),
                ("shortfall_sats", 54_169),
                ("escrow_balance_after", 56),
                ("fund_balance_after", 1),
                ("currency", "EUR"),
                ("obligation_ref", result.entry["seq"] + 1),
                ("obligation_ref", True)):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            rechain(data["journal"], insurance)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=field):
                insurance.InsuranceKeeper.from_dict(data)
        # A second draw entry for the same obligation,
        # rechained with consistent balances, still fails:
        # single-use is replay state, not a hash property.
        data = copy.deepcopy(keeper.to_dict())
        duplicate = dict(data["journal"][index])
        duplicate["covered_sats"] = 0
        duplicate["uncovered_sats"] = 54_168
        duplicate["draws_after"] = 2
        data["journal"].append(duplicate)
        rechain(data["journal"], insurance)
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)


class ComposedGapDrawTest(unittest.TestCase):
    def test_composed_gap_draw_in_kind_parity(self):
        keeper = composed.ComposedKeeper(engine.Engine())
        open_and_mint(keeper)
        result = gap(keeper)
        ref = result.entry["obligation_ref"]
        self.assertEqual(keeper.obligation(ref)
                         ["shortfall_sats"], 54_168)
        with self.assertRaises(composed.ComposedError):
            keeper.draw_in_kind(ref)
        entry = keeper.draw(ref)
        self.assertEqual(entry["covered_sats"], 55)
        self.assertEqual(
            keeper.holder_settlement_escrow_sats("USD"), 55)
        in_kind = keeper.draw_in_kind(ref)
        # No in-kind balance: partial payment is 0 of the
        # 1,948-cent residual, recorded single-shot.
        self.assertEqual(in_kind["obligation_cents"], 1_948)
        self.assertEqual(in_kind["amount_cents"], 0)
        self.assertEqual(in_kind["uncovered_cents"], 1_948)
        self.assertEqual(
            [e["kind"] for e in keeper.journal],
            ["mint", "gap_settle", "draw", "draw_in_kind"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.obligations(),
                         keeper.obligations())
        before = keeper.to_dict()
        for bad in (ref, True, None, 999_999):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad)):
                keeper.draw(bad)
            self.assertEqual(keeper.to_dict(), before)

    def test_composed_forged_draw_fails_rechained(self):
        keeper = composed.ComposedKeeper(engine.Engine())
        open_and_mint(keeper)
        result = gap(keeper)
        keeper.draw(result.entry["obligation_ref"])
        for field in ("covered_sats", "uncovered_sats",
                      "escrow_balance_after",
                      "obligation_ref"):
            data = copy.deepcopy(keeper.to_dict())
            entry = next(e for e in data["journal"]
                         if e["kind"] == "draw")
            entry[field] += 1
            rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)


if __name__ == "__main__":
    unittest.main()
