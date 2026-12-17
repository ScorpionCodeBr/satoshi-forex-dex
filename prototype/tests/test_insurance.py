# Offline tests for the SFD Phase 2 emulated insurance fund
# + stability fee (insurance.py, whitepaper sections 7/8):
# per-currency fund routing of mint/redeem fees, stability
# accrual on the user-side collateral, settlement at redeem,
# carry at roll, draws with recorded haircut, and the
# journal re-derives on load.
#
# Rounds are built and signed exactly as in test_engine.py /
# test_autoroll.py (attestation_v2.build_round_v2 +
# oracle.sign_round under the tier keys): no signing shortcut
# bypasses validation. A calm selection attests exactly the
# price named.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import attestation_v2  # noqa: E402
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
MINT_CENTS = 10_000  # SATUSD 100.00
DAY = 86_400
MATURITY = NOW + lifecycle.MATURITY_SECONDS


def signed(price_cents=BASE, tier="normal", twap_end=NOW, now=NOW,
           ecb_date="2026-12-10"):
    """A calm signed round attesting exactly price_cents."""
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None, price_cents)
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
        ecb_date=ecb_date, threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=now)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def signed_at(epoch, price_cents=BASE, tier="normal", offset=0):
    """A calm signed round fresh at a future epoch."""
    ecb_date = datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()
    return signed(price_cents, tier=tier,
                  twap_end=epoch - offset, now=epoch,
                  ecb_date=ecb_date)


def make_keeper():
    return insurance.InsuranceKeeper(engine.Engine())


def open_vault(keeper, vault_id="vault-1", currency="USD",
               mint_cents=MINT_CENTS):
    keeper.engine.open_vault(
        vault_id, currency=currency, mint_cents=mint_cents,
        user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)


def mint(keeper, vault_id="vault-1", twap_end=NOW - 300, **overrides):
    kwargs = dict(stress_fired=False, breaker_active=False, now=NOW)
    kwargs.update(overrides)
    return keeper.mint(vault_id, signed(twap_end=twap_end), **kwargs)


def minted_keeper(vault_id="vault-1", currency="USD",
                  mint_cents=MINT_CENTS):
    keeper = make_keeper()
    open_vault(keeper, vault_id, currency, mint_cents)
    result = mint(keeper, vault_id)
    assert result.applied, result.failures
    return keeper, result


def gap_settle(keeper, vault_id="vault-1",
               price_cents=36_000 * USD, twap_end=NOW, now=NOW):
    """Gap-settle a minted vault below the CET floor
    (section 19). At the default 0.4x BASE price a
    10,000-cent USD vault journaled at BASE derives, by
    hand: owed ceil(10,000 * 10^8 / 3,600,000) = 277,778,
    deductible floor(50 bps of owed) = 1,388, shortfall
    277,778 - 222,222 - 1,388 = 54,168 sats."""
    result = keeper.gap_settle(
        vault_id, signed(price_cents, twap_end=twap_end,
                         now=now),
        stress_fired=False, breaker_active=False, now=now)
    assert result.applied, result.failures
    return result


def legacy_draw_keeper(keeper, kind, currency, amount):
    """Load a copy of keeper with one exact pre-section-19
    legacy draw/in_kind_draw entry appended and rechained:
    the only way the asserted-amount shape still exists
    (history), for reporting tests whose subject is not
    draw authorization. Covered/uncovered and balances
    are computed here from the keeper's current balances,
    as a pre-section-19 writer would have journaled."""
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
        assert amount <= balances["in_kind_cents"]
        entry = {"kind": "in_kind_draw", "currency": currency,
                 "amount_cents": amount,
                 "in_kind_balance_after":
                     balances["in_kind_cents"] - amount,
                 "in_kind_drawn_after":
                     balances["in_kind_drawn_cents"] + amount}
    data["journal"].append(entry)
    prev = insurance.GENESIS_PREV_HASH
    for seq, journal_entry in enumerate(data["journal"]):
        journal_entry["seq"] = seq
        journal_entry["prev_hash"] = prev
        journal_entry["entry_hash"] = insurance._entry_hash(
            journal_entry)
        prev = journal_entry["entry_hash"]
    return insurance.InsuranceKeeper.from_dict(data)


class InsuranceTest(unittest.TestCase):
    def test_mint_fee_split_exact_and_conserved(self):
        keeper, result = minted_keeper()
        coll = lifecycle.collateral_sats(BASE, MINT_CENTS)
        fee = lifecycle.fee_sats(coll, lifecycle.MINT_FEE_BPS)
        self.assertEqual(result.engine_entry["mint_fee_sats"], fee)
        self.assertEqual(result.entry["kind"], "mint_fee")
        self.assertEqual(result.entry["fee_sats"], fee)
        # Floor 50% to the fund, remainder unallocated: with an
        # odd fee the unallocated side keeps the extra satoshi.
        self.assertEqual(result.entry["fund_sats"], fee // 2)
        self.assertEqual(result.entry["unallocated_sats"],
                         fee - fee // 2)
        self.assertEqual(result.entry["fund_sats"]
                         + result.entry["unallocated_sats"], fee)
        self.assertEqual(keeper.fund_sats("USD"), fee // 2)
        self.assertEqual(keeper.unallocated_sats("USD"),
                         fee - fee // 2)
        self.assertEqual(keeper.fund_sats("EUR"), 0)
        self.assertEqual(keeper.payable_sats("vault-1"), 0)
        self.assertEqual(keeper.stability("vault-1")["checkpoint"],
                         NOW)

    def test_redeem_routes_fee_and_settles_stability_exact(self):
        keeper, minted = minted_keeper()
        fund_after_mint = keeper.fund_sats("USD")
        unallocated_after_mint = keeper.unallocated_sats("USD")
        accrued = keeper.accrue("vault-1", NOW + 30 * DAY)
        payable = accrued["amount_sats"]
        self.assertGreater(payable, 0)
        # Accrual credits nobody: fund/HP move only when paid.
        self.assertEqual(keeper.fund_sats("USD"), fund_after_mint)
        self.assertEqual(keeper.hp_claimable_sats("USD"), 0)
        result = keeper.redeem(
            "vault-1", signed_at(NOW + 30 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 30 * DAY)
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        fee = result.engine_entry["redeem_fee_sats"]
        user_net = result.engine_entry["user_net_sats"]
        self.assertEqual(entry["fee_sats"], fee)
        self.assertEqual(entry["fund_from_fee_sats"], fee // 2)
        self.assertEqual(entry["unallocated_sats"], fee - fee // 2)
        self.assertEqual(entry["payable_before_sats"], payable)
        self.assertEqual(entry["stability_paid_sats"], payable)
        self.assertEqual(entry["fund_from_stability_sats"],
                         payable // 5)  # floor 20%
        self.assertEqual(entry["hp_claimable_sats"],
                         payable - payable // 5)
        self.assertEqual(entry["stability_unpaid_sats"], 0)
        self.assertEqual(entry["user_net_after_stability_sats"],
                         user_net - payable)
        # Conservation: every routed satoshi is accounted for.
        self.assertEqual(
            keeper.fund_sats("USD"),
            fund_after_mint + fee // 2 + payable // 5)
        self.assertEqual(keeper.unallocated_sats("USD"),
                         unallocated_after_mint + fee - fee // 2)
        self.assertEqual(keeper.hp_claimable_sats("USD"),
                         payable - payable // 5)
        self.assertEqual(keeper.payable_sats("vault-1"), 0)
        self.assertEqual(keeper.engine.supply_cents("USD"), 0)

    def test_per_currency_isolation(self):
        keeper = make_keeper()
        open_vault(keeper, "usd-1", "USD")
        open_vault(keeper, "eur-1", "EUR")
        self.assertTrue(mint(keeper, "usd-1").applied)
        self.assertTrue(mint(keeper, "eur-1",
                             twap_end=NOW - 360).applied)
        usd_fund = keeper.fund_sats("USD")
        eur_fund = keeper.fund_sats("EUR")
        self.assertGreater(usd_fund, 0)
        self.assertGreater(eur_fund, 0)
        # A EUR obligation larger than the EUR fund cannot
        # touch USD: gap-settle the EUR vault at 0.4x and
        # draw by reference only (section 19).
        gap = gap_settle(keeper, "eur-1")
        shortfall = gap.entry["shortfall_sats"]
        self.assertGreater(shortfall, eur_fund)
        drawn = keeper.draw(gap.entry["obligation_ref"])
        self.assertEqual(drawn["currency"], "EUR")
        self.assertEqual(drawn["covered_sats"], eur_fund)
        self.assertEqual(drawn["uncovered_sats"],
                         shortfall - eur_fund)
        self.assertEqual(keeper.fund_sats("EUR"), 0)
        self.assertEqual(keeper.fund_sats("USD"), usd_fund)
        self.assertEqual(
            keeper.holder_settlement_escrow_sats("EUR"),
            eur_fund)
        self.assertEqual(
            keeper.holder_settlement_escrow_sats("USD"), 0)
        self.assertEqual(keeper.draw_count("EUR"), 1)
        self.assertEqual(keeper.draw_count("USD"), 0)

    def test_stability_math_matches_whitepaper_example(self):
        # Section 7: EUR 10,000 SATEUR over 30 days at 3% is
        # EUR 24.66 of stability (10000 * 0.03 * 30 / 365).
        keeper, minted = minted_keeper("eur-1", "EUR", 1_000_000)
        p0 = minted.engine_entry["p0_cents"]
        coll = minted.engine_entry["collateral_sats_per_side"]
        accrued = keeper.accrue("eur-1", NOW + 30 * DAY)
        self.assertEqual(accrued["rate_bps"], 300)
        self.assertEqual(
            accrued["amount_sats"],
            coll * 300 * (30 * DAY) // (10_000 * 365 * DAY))
        # The accrued sats valued at P0 are EUR 24.66, to the
        # floor dust of the collateral and fee floors.
        value_cents = (accrued["amount_sats"] * p0
                       // lifecycle.SATS_PER_BTC)
        self.assertLessEqual(abs(value_cents - 2_466), 2)
        self.assertEqual(keeper.payable_sats("eur-1"),
                         accrued["amount_sats"])

    def test_rate_bounds_and_default(self):
        keeper, _ = minted_keeper()
        for bad in (99, 801, 0, -300, 300.0, True, "300"):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.accrue("vault-1", NOW + DAY, rate_bps=bad)
        self.assertEqual(keeper.payable_sats("vault-1"), 0)
        low = keeper.accrue("vault-1", NOW + DAY, rate_bps=100)
        self.assertEqual(low["rate_bps"], 100)
        high = keeper.accrue("vault-1", NOW + 2 * DAY,
                             rate_bps=800)
        self.assertEqual(high["rate_bps"], 800)
        default = keeper.accrue("vault-1", NOW + 3 * DAY)
        self.assertEqual(default["rate_bps"],
                         insurance.STABILITY_DEFAULT_BPS)
        with self.assertRaises(insurance.InsuranceError):
            keeper.accrue("vault-1", NOW + 2 * DAY)  # backwards
        with self.assertRaises(insurance.InsuranceError):
            keeper.accrue("no-such-vault", NOW + 4 * DAY)

    def test_checkpoint_accruals_vs_single_floor_dust(self):
        split, _ = minted_keeper()
        first = split.accrue("vault-1", NOW + 15 * DAY)
        second = split.accrue("vault-1", NOW + 30 * DAY)
        single, _ = minted_keeper()
        whole = single.accrue("vault-1", NOW + 30 * DAY)
        # The exact sub-satoshi accumulator (audit P2/G2):
        # splitting equals the single accrual exactly,
        # whole sats and remainder -- cadence loses nothing.
        self.assertEqual(first["amount_sats"]
                         + second["amount_sats"],
                         split.payable_sats("vault-1"))
        self.assertEqual(whole["amount_sats"],
                         split.payable_sats("vault-1"))
        self.assertEqual(
            second["payable_remainder_after_num"],
            whole["payable_remainder_after_num"])
        self.assertEqual(second["checkpoint_before"], NOW + 15 * DAY)
        self.assertEqual(second["elapsed_seconds"], 15 * DAY)

    def test_redeem_unpaid_shortfall_when_user_net_small(self):
        keeper, minted = minted_keeper()
        coll = minted.engine_entry["collateral_sats_per_side"]
        # Eight years at the 8% ceiling accrues 64% of the
        # user-side collateral; redeeming at the 2.0x CET cap
        # nets the user only ~50% of it, so part is unpaid.
        later = NOW + 8 * 365 * DAY
        ecb_date = datetime.datetime.fromtimestamp(
            later, datetime.timezone.utc).date().isoformat()
        result = keeper.redeem(
            "vault-1",
            signed(180_000 * USD, twap_end=later, now=later,
                   ecb_date=ecb_date),
            stress_fired=False, breaker_active=False, now=later,
            rate_bps=800)
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        payable = coll * 800 * (8 * 365 * DAY) \
            // (10_000 * 365 * DAY)
        user_net = result.engine_entry["user_net_sats"]
        self.assertEqual(entry["payable_before_sats"], payable)
        self.assertGreater(payable, user_net)
        self.assertEqual(entry["stability_paid_sats"], user_net)
        self.assertEqual(entry["stability_unpaid_sats"],
                         payable - user_net)
        self.assertEqual(entry["user_net_after_stability_sats"], 0)
        self.assertEqual(entry["fund_from_stability_sats"],
                         user_net // 5)
        self.assertEqual(entry["hp_claimable_sats"],
                         user_net - user_net // 5)
        self.assertEqual(
            keeper.balances("USD")["stability_unpaid_sats"],
            payable - user_net)

    def test_roll_carries_payable_to_successor(self):
        keeper, _ = minted_keeper()
        result = keeper.roll(
            "vault-1", "vault-2",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"),
            stress_fired=False, breaker_active=False, now=MATURITY)
        self.assertTrue(result.applied, result.failures)
        # The roll accrued 7 days at the default rate first;
        # the whole payable carries, nothing settles.
        accrual = keeper.journal[-2]
        self.assertEqual(accrual["kind"], "accrual")
        self.assertEqual(accrual["elapsed_seconds"],
                         lifecycle.MATURITY_SECONDS)
        carried = accrual["amount_sats"]
        self.assertGreater(carried, 0)
        self.assertEqual(result.entry["kind"], "roll_carry")
        self.assertEqual(result.entry["payable_carried_sats"],
                         carried)
        self.assertEqual(keeper.payable_sats("vault-1"), 0)
        self.assertEqual(keeper.payable_sats("vault-2"), carried)
        successor = keeper.stability("vault-2")
        self.assertEqual(successor["checkpoint"], MATURITY)
        self.assertEqual(successor["status"], "open")
        # Protocol roll fee (DECISIONS.md section 5): 1 bp of
        # the successor collateral, user side pays, floor-50%
        # to the fund and the remainder to the keeper.
        fee = (result.entry["new_collateral_sats_per_side"]
               * insurance.ROLL_FEE_BPS // 10_000)
        self.assertGreater(fee, 0)
        self.assertEqual(result.entry["roll_fee_bps"], 1)
        self.assertEqual(result.entry["roll_fee_sats"], fee)
        self.assertEqual(result.entry["roll_fee_fund_sats"],
                         fee // 2)
        self.assertEqual(result.entry["roll_fee_keeper_sats"],
                         fee - fee // 2)
        self.assertEqual(
            keeper.fund_sats("USD"),
            keeper.journal[0]["fund_balance_after"] + fee // 2)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         fee - fee // 2)
        # Conservation: excess-after + fee = gross excess, or
        # the shortfall lands in the user top-up exactly.
        gross_excess = result.engine_entry["user_excess_sats"]
        gross_top_up = result.engine_entry["user_top_up_sats"]
        self.assertEqual(
            result.entry["user_excess_after_roll_fee_sats"]
            + fee,
            gross_excess
            + (result.entry["user_top_up_after_roll_fee_sats"]
               - gross_top_up))
        # The successor accrues on its new collateral, then a
        # redeem settles carried + new payable together.
        more = keeper.accrue("vault-2", MATURITY + 7 * DAY)
        redeemed = keeper.redeem(
            "vault-2", signed_at(MATURITY + 7 * DAY),
            stress_fired=False, breaker_active=False,
            now=MATURITY + 7 * DAY)
        self.assertTrue(redeemed.applied, redeemed.failures)
        self.assertEqual(redeemed.entry["payable_before_sats"],
                         carried + more["amount_sats"])
        self.assertEqual(redeemed.entry["stability_unpaid_sats"], 0)

    def test_roll_fee_charged_at_most_once_per_seven_days(self):
        # Pure-function ceiling: inside 7 days free, at
        # exactly 7 days charged again, floor 0 for dust.
        coll = 10_000_000
        self.assertEqual(
            insurance.roll_fee_sats(coll, None, NOW), coll // 10_000)
        self.assertEqual(
            insurance.roll_fee_sats(coll, NOW, NOW + 7 * DAY - 1), 0)
        self.assertEqual(
            insurance.roll_fee_sats(coll, NOW, NOW + 7 * DAY),
            coll // 10_000)
        self.assertEqual(insurance.roll_fee_sats(9_999, None, NOW), 0)
        # End to end: an early roll one day after a charged
        # maturity roll pays no second fee; the next maturity
        # roll charges again. Price +30% triggers early.
        keeper, _ = minted_keeper()
        first = keeper.roll(
            "vault-1", "vault-2",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"),
            stress_fired=False, breaker_active=False, now=MATURITY)
        self.assertTrue(first.applied, first.failures)
        self.assertGreater(first.entry["roll_fee_sats"], 0)
        fund_after_first = keeper.fund_sats("USD")
        keeper_after_first = keeper.keeper_claimable_sats("USD")
        early_at = MATURITY + DAY
        early = keeper.roll(
            "vault-2", "vault-3",
            signed_at(early_at, 117_000 * USD),
            stress_fired=False, breaker_active=False, now=early_at)
        self.assertTrue(early.applied, early.failures)
        self.assertEqual(early.entry["roll_fee_bps"], 0)
        self.assertEqual(early.entry["roll_fee_sats"], 0)
        self.assertEqual(keeper.fund_sats("USD"), fund_after_first)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         keeper_after_first)
        # Successor maturity is early_at + 7 days, which is
        # also >= 7 days after the charged roll: charged.
        again_at = early_at + 7 * DAY
        again = keeper.roll(
            "vault-3", "vault-4", signed_at(again_at, 117_000 * USD),
            stress_fired=False, breaker_active=False, now=again_at)
        self.assertTrue(again.applied, again.failures)
        self.assertGreater(again.entry["roll_fee_sats"], 0)
        # Journal replay recomputes every fee exactly.
        loaded = insurance.InsuranceKeeper.from_dict(keeper.to_dict())
        self.assertEqual(loaded.balances("USD"),
                         keeper.balances("USD"))
        self.assertEqual(loaded.journal, keeper.journal)

    def test_draw_covered_uncovered_and_count(self):
        # Section 19: draws name only a derived obligation.
        # Two 10,000-cent USD vaults at BASE put 55 + 55 =
        # 110 sats in the fund. Vault-1 gap-settles at
        # 44,770.00 (just below the 45,000 floor): owed
        # ceil(10^12 / 4,477,000) = 223,364, deductible
        # 1,116, shortfall 223,364 - 222,222 - 1,116 = 26.
        keeper, _ = minted_keeper()
        open_vault(keeper, "vault-2", "USD")
        self.assertTrue(mint(keeper, "vault-2",
                             twap_end=NOW - 360).applied)
        self.assertEqual(keeper.fund_sats("USD"), 110)
        gap1 = gap_settle(keeper, "vault-1",
                          price_cents=44_770 * USD)
        self.assertEqual(gap1.entry["shortfall_sats"], 26)
        first = keeper.draw(gap1.entry["obligation_ref"])
        self.assertEqual(first["covered_sats"], 26)
        self.assertEqual(first["uncovered_sats"], 0)
        self.assertEqual(first["fund_balance_after"], 84)
        self.assertEqual(first["escrow_balance_after"], 26)
        self.assertEqual(first["draws_after"], 1)
        # Vault-2 gap-settles at 0.4x BASE: shortfall
        # 54,168 (helper), covered only by the 84 left.
        gap2 = gap_settle(keeper, "vault-2", twap_end=NOW - 60)
        self.assertEqual(gap2.entry["shortfall_sats"], 54_168)
        second = keeper.draw(gap2.entry["obligation_ref"])
        self.assertEqual(second["covered_sats"], 84)
        self.assertEqual(second["uncovered_sats"], 54_084)
        self.assertEqual(second["fund_balance_after"], 0)
        self.assertEqual(second["escrow_balance_after"], 110)
        self.assertEqual(keeper.draw_count("USD"), 2)
        balances = keeper.balances("USD")
        self.assertEqual(balances["drawn_sats"], 110)
        self.assertEqual(balances["uncovered_sats"], 54_084)
        # Reuse, unknown/future/malformed references refuse
        # whole; the asserted-amount API no longer exists.
        before = keeper.to_dict()
        for bad in (gap1.entry["obligation_ref"],
                    gap2.entry["obligation_ref"],
                    0, -1, 1.5, True, "2", None, 999_999):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.draw(bad)
            self.assertEqual(keeper.to_dict(), before)
        with self.assertRaises(TypeError):
            keeper.draw("USD", 1)
        self.assertEqual(keeper.draw_count("USD"), 2)

    def test_target_and_coverage_reporting(self):
        keeper = make_keeper()
        self.assertEqual(keeper.target_cents("EUR"), 0)
        self.assertIsNone(keeper.coverage_bps("EUR", BASE))
        open_vault(keeper, "eur-1", "EUR", 1_000_000)
        minted = mint(keeper, "eur-1")
        self.assertTrue(minted.applied, minted.failures)
        # Target is floor 5% of supply; the fund holds half of
        # one 0.10% mint fee, i.e. ~5 bps of supply value --
        # far below the 500 bps target, as section 7 implies.
        self.assertEqual(keeper.target_cents("EUR"), 50_000)
        p0 = minted.engine_entry["p0_cents"]
        fund_cents = (keeper.fund_sats("EUR") * p0
                      // lifecycle.SATS_PER_BTC)
        self.assertEqual(keeper.coverage_bps("EUR", p0),
                         fund_cents * 10_000 // 1_000_000)
        self.assertLess(keeper.coverage_bps("EUR", p0),
                        insurance.FUND_TARGET_BPS)
        # Reporting price moves nothing.
        before = keeper.balances("EUR")
        keeper.coverage_bps("EUR", p0 * 2)
        self.assertEqual(keeper.balances("EUR"), before)
        for bad in (0, -1, 1.5, True):
            with self.assertRaises(insurance.InsuranceError):
                keeper.coverage_bps("EUR", bad)

    def test_rejected_booking_routes_and_settles_nothing(self):
        keeper = make_keeper()
        open_vault(keeper)
        # Normal tier during a breaker: booking refuses.
        refused = keeper.mint(
            "vault-1", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=True, now=NOW)
        self.assertFalse(refused.applied)
        self.assertEqual(keeper.journal, [])
        self.assertEqual(keeper.fund_sats("USD"), 0)
        self.assertTrue(mint(keeper, twap_end=NOW - 360).applied)
        fund = keeper.fund_sats("USD")
        # Rejected redeem: the accrual stands (time passed),
        # but nothing routes or settles.
        refused = keeper.redeem(
            "vault-1", signed_at(NOW + 30 * DAY),
            stress_fired=False, breaker_active=True,
            now=NOW + 30 * DAY)
        self.assertFalse(refused.applied)
        self.assertGreater(keeper.payable_sats("vault-1"), 0)
        self.assertEqual(keeper.stability("vault-1")["checkpoint"],
                         NOW + 30 * DAY)
        self.assertEqual(keeper.fund_sats("USD"), fund)
        self.assertEqual(keeper.hp_claimable_sats("USD"), 0)
        self.assertEqual([e["kind"] for e in keeper.journal],
                         ["mint_fee", "accrual"])
        # The same payable settles on a stress-tier redeem.
        settled = keeper.redeem(
            "vault-1",
            signed_at(NOW + 30 * DAY, tier="stress", offset=60),
            stress_fired=False, breaker_active=True,
            now=NOW + 30 * DAY)
        self.assertTrue(settled.applied, settled.failures)
        self.assertEqual(settled.entry["stability_unpaid_sats"], 0)
        self.assertGreater(keeper.hp_claimable_sats("USD"), 0)

    def test_roll_rejected_accrual_stands_no_carry(self):
        keeper, _ = minted_keeper()
        refused = keeper.roll(
            "vault-1", "vault-2",
            signed_at(NOW + DAY, 63_000 * USD),
            stress_fired=False, breaker_active=True,
            now=NOW + DAY)
        self.assertFalse(refused.applied)
        self.assertGreater(keeper.payable_sats("vault-1"), 0)
        self.assertIsNone(keeper.stability("vault-2"))
        self.assertIsNone(keeper.engine.vault("vault-2"))
        rolled = keeper.roll(
            "vault-1", "vault-2",
            signed_at(NOW + DAY, 63_000 * USD, tier="stress",
                      offset=60),
            stress_fired=False, breaker_active=True,
            now=NOW + DAY)
        self.assertTrue(rolled.applied, rolled.failures)
        self.assertEqual(keeper.payable_sats("vault-2"),
                         rolled.entry["payable_carried_sats"])
        self.assertGreater(keeper.payable_sats("vault-2"), 0)

    def test_prechecks_leave_keeper_unchanged(self):
        keeper, _ = minted_keeper()
        journal_before = keeper.journal
        booking_before = len(keeper.engine.booking_ledger)
        # Out of CET range: raises before accruing or booking.
        with self.assertRaises(insurance.InsuranceError):
            keeper.redeem("vault-1",
                          signed(40_000 * USD, twap_end=NOW - 360),
                          stress_fired=False, breaker_active=False,
                          now=NOW + 30 * DAY)
        # Roll not due inside the band before maturity.
        with self.assertRaises(insurance.InsuranceError):
            keeper.roll("vault-1", "vault-2",
                        signed(twap_end=NOW - 360),
                        stress_fired=False, breaker_active=False,
                        now=NOW + DAY)
        # Rate outside [100, 800] on redeem.
        with self.assertRaises(insurance.InsuranceError):
            keeper.redeem("vault-1", signed(twap_end=NOW - 360),
                          stress_fired=False, breaker_active=False,
                          now=NOW + DAY, rate_bps=900)
        self.assertEqual(keeper.journal, journal_before)
        self.assertEqual(keeper.payable_sats("vault-1"), 0)
        self.assertEqual(keeper.stability("vault-1")["checkpoint"],
                         NOW)
        self.assertEqual(len(keeper.engine.booking_ledger),
                         booking_before)
        self.assertEqual(keeper.engine.vault("vault-1")["status"],
                         "open")

    def exercised(self):
        keeper = make_keeper()
        open_vault(keeper, "usd-1", "USD")
        open_vault(keeper, "eur-1", "EUR")
        open_vault(keeper, "eur-2", "EUR")
        assert mint(keeper, "usd-1").applied
        assert mint(keeper, "eur-1", twap_end=NOW - 360).applied
        assert mint(keeper, "eur-2", twap_end=NOW - 420).applied
        keeper.accrue("usd-1", NOW + 3 * DAY)
        gap = gap_settle(keeper, "eur-2")
        keeper.draw(gap.entry["obligation_ref"])
        rolled = keeper.roll(
            "usd-1", "usd-2",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"),
            stress_fired=False, breaker_active=False, now=MATURITY)
        assert rolled.applied, rolled.failures
        redeemed = keeper.redeem(
            "eur-1", signed_at(NOW + 30 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 30 * DAY)
        assert redeemed.applied, redeemed.failures
        return keeper

    def test_roundtrip_preserves_state_and_work_continues(self):
        keeper = self.exercised()
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        for currency in ("USD", "EUR"):
            self.assertEqual(loaded.balances(currency),
                             keeper.balances(currency))
            self.assertEqual(loaded.draw_count(currency),
                             keeper.draw_count(currency))
        self.assertEqual(loaded.payable_sats("usd-2"),
                         keeper.payable_sats("usd-2"))
        # Work continues on the loaded keeper and reloads.
        loaded.accrue("usd-2", MATURITY + 7 * DAY)
        settled = loaded.redeem(
            "usd-2", signed_at(MATURITY + 7 * DAY),
            stress_fired=False, breaker_active=False,
            now=MATURITY + 7 * DAY)
        self.assertTrue(settled.applied, settled.failures)
        reloaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(loaded.to_dict()))
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def test_bypass_mint_or_redeem_fails_load(self):
        # Mint bypassing the keeper: fee never routed.
        keeper = make_keeper()
        open_vault(keeper)
        bypassed = keeper.engine.mint(
            "vault-1", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(bypassed.applied)
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
        # Redeem bypassing the keeper after a routed mint.
        keeper, _ = minted_keeper()
        bypassed = keeper.engine.redeem(
            "vault-1", signed(twap_end=NOW - 360),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(bypassed.applied)
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
        with self.assertRaises(insurance.InsuranceError):
            keeper.accrue("vault-1", NOW + DAY)

    def rechain(self, data):
        prev = insurance.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = insurance._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_tamper_fails_load_even_rechained(self):
        keeper = self.exercised()
        kinds = [e["kind"] for e in keeper.journal]
        self.assertEqual(
            kinds,
            ["mint_fee", "mint_fee", "mint_fee", "accrual",
             "accrual", "gap_settlement", "draw",
             "accrual", "roll_carry", "accrual", "redeem"])
        for index, field, value in (
                (0, "fund_sats",
                 keeper.journal[0]["fund_sats"] + 1),
                (0, "fund_balance_after",
                 keeper.journal[0]["fund_balance_after"] + 1),
                (0, "currency", "EUR"),
                (3, "amount_sats",
                 keeper.journal[3]["amount_sats"] + 1),
                (3, "rate_bps", 800),
                (3, "rate_bps", 900),
                (3, "payable_after_sats",
                 keeper.journal[3]["payable_after_sats"] + 1),
                (5, "shortfall_sats",
                 keeper.journal[5]["shortfall_sats"] + 1),
                (5, "owed_sats",
                 keeper.journal[5]["owed_sats"] + 1),
                (6, "covered_sats",
                 keeper.journal[6]["covered_sats"] + 1),
                (6, "fund_balance_after",
                 keeper.journal[6]["fund_balance_after"] + 1),
                (6, "escrow_balance_after",
                 keeper.journal[6]["escrow_balance_after"] + 1),
                (8, "payable_carried_sats",
                 keeper.journal[8]["payable_carried_sats"] + 1),
                (10, "hp_claimable_sats",
                 keeper.journal[10]["hp_claimable_sats"] + 1),
                (10, "user_net_after_stability_sats",
                 keeper.journal[10]
                 ["user_net_after_stability_sats"] + 1)):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            with self.assertRaises(insurance.InsuranceError,
                                   msg=f"{index} {field}"):
                insurance.InsuranceKeeper.from_dict(
                    self.rechain(data))



class InKindCreditTest(unittest.TestCase):
    """credit_in_kind: per-currency cents ledger segregated
    from the sats fund (insurance.py header)."""

    def test_credit_per_currency_exact_and_segregated(self):
        keeper = make_keeper()
        entry = keeper.credit_in_kind("USD", 108)
        self.assertEqual(entry["kind"], "in_kind_credit")
        self.assertEqual(entry["amount_cents"], 108)
        self.assertEqual(entry["in_kind_balance_after"], 108)
        self.assertEqual(entry["in_kind_credited_after"], 108)
        keeper.credit_in_kind("EUR", 250)
        keeper.credit_in_kind("USD", 42)
        self.assertEqual(keeper.in_kind_cents("USD"), 150)
        self.assertEqual(keeper.in_kind_credited_cents("USD"),
                         150)
        self.assertEqual(keeper.in_kind_cents("EUR"), 250)
        self.assertEqual(keeper.in_kind_credited_cents("EUR"),
                         250)
        # No sats balance moved and no price was invented:
        # fund/coverage/target see sats only.
        for currency in ("USD", "EUR"):
            balances = keeper.balances(currency)
            self.assertEqual(balances["fund_sats"], 0)
            self.assertEqual(balances["unallocated_sats"], 0)
            self.assertEqual(keeper.coverage_bps(
                currency, BASE), None)  # zero supply
            self.assertEqual(keeper.target_cents(currency), 0)
        # Conservation: journal credits sum to the ledger.
        for currency in ("USD", "EUR"):
            self.assertEqual(
                sum(e["amount_cents"] for e in keeper.journal
                    if e["kind"] == "in_kind_credit"
                    and e["currency"] == currency),
                keeper.in_kind_credited_cents(currency))

    def test_credit_refusals_mutate_and_journal_nothing(self):
        keeper = make_keeper()
        keeper.credit_in_kind("USD", 10)
        before = keeper.to_dict()
        for currency, amount in (
                ("USD", 0), ("USD", -1), ("EUR", 0),
                ("USD", True), ("USD", 1.5), ("USD", "10"),
                ("USD", None), ("GBP", 10), ("usd", 10),
                (None, 10), (123, 10)):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=f"{currency} {amount!r}"):
                keeper.credit_in_kind(currency, amount)
            self.assertEqual(keeper.to_dict(), before)
        for currency in ("GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError):
                keeper.in_kind_cents(currency)

    def test_in_kind_not_drawable(self):
        # Draw pays sats only; in-kind cents cannot cover a
        # sats shortfall (no conversion invented). The
        # 54,168-sat obligation is covered only by the
        # 55-sat sats fund, however large the in-kind
        # balance (section 19).
        keeper, _ = minted_keeper()
        keeper.credit_in_kind("USD", 10_000)
        gap = gap_settle(keeper)
        entry = keeper.draw(gap.entry["obligation_ref"])
        self.assertEqual(entry["covered_sats"], 55)
        self.assertEqual(entry["uncovered_sats"], 54_113)
        self.assertEqual(keeper.in_kind_cents("USD"), 10_000)

    def test_round_trip_and_old_journal_loads_unchanged(self):
        keeper = make_keeper()
        keeper.credit_in_kind("EUR", 7)
        keeper.credit_in_kind("USD", 108)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.in_kind_cents("USD"), 108)
        # A journal with no in-kind entries (pre-crediting
        # shape) loads exactly as before.
        old = make_keeper()
        loaded_old = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(old.to_dict()))
        self.assertEqual(loaded_old.to_dict(), old.to_dict())
        self.assertEqual(loaded_old.in_kind_cents("USD"), 0)

    def test_forged_credit_fails_load_even_rechained(self):
        keeper = make_keeper()
        keeper.credit_in_kind("USD", 108)
        keeper.credit_in_kind("USD", 42)
        for index, field, value in (
                (0, "amount_cents", 109),
                (0, "in_kind_balance_after", 109),
                (0, "in_kind_credited_after", 109),
                (0, "currency", "EUR"),
                (1, "amount_cents", 0),
                (1, "amount_cents", -42),
                (1, "amount_cents", True),
                (1, "in_kind_balance_after", 151)):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            prev = insurance.GENESIS_PREV_HASH
            for entry in data["journal"]:
                entry["prev_hash"] = prev
                entry["entry_hash"] = \
                    insurance._entry_hash(entry)
                prev = entry["entry_hash"]
            with self.assertRaises(insurance.InsuranceError,
                                   msg=f"{index} {field}"):
                insurance.InsuranceKeeper.from_dict(data)


class InKindDrawTest(unittest.TestCase):
    """draw_in_kind (DECISIONS.md section 19): only after
    the same obligation's sats draw, only on its uncovered
    residual in cents at the attested p1, partial payment
    into the holder-settlement in-kind escrow,
    single-shot. Hand literals for the USD fixture
    (gap_settle helper): shortfall 54,168, fund 55,
    covered 55, uncovered 54,113, obligation cents
    floor(54,113 * 3,600,000 / 10^8) = 1,948."""

    def obligation_keeper(self):
        keeper, _ = minted_keeper()
        keeper.credit_in_kind("USD", 108)
        keeper.credit_in_kind("EUR", 250)
        gap = gap_settle(keeper)
        return keeper, gap.entry["obligation_ref"]

    def test_draw_partial_into_escrow_and_segregated(self):
        keeper, ref = self.obligation_keeper()
        # Before the sats draw it refuses whole.
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.draw_in_kind(ref)
        self.assertEqual(keeper.to_dict(), before)
        keeper.draw(ref)
        sats_before = {c: {k: v for k, v in
                           keeper.balances(c).items()
                           if not k.startswith("in_kind")
                           and k !=
                           "holder_settlement_escrow_cents"}
                       for c in ("USD", "EUR")}
        entry = keeper.draw_in_kind(ref)
        self.assertEqual(entry["kind"], "in_kind_draw")
        self.assertEqual(entry["obligation_ref"], ref)
        self.assertEqual(entry["obligation_cents"], 1_948)
        # Partial: min(balance 108, obligation 1,948).
        self.assertEqual(entry["amount_cents"], 108)
        self.assertEqual(entry["uncovered_cents"], 1_840)
        self.assertEqual(entry["in_kind_balance_after"], 0)
        self.assertEqual(entry["in_kind_drawn_after"], 108)
        self.assertEqual(
            entry["escrow_in_kind_balance_after"], 108)
        self.assertEqual(keeper.in_kind_cents("USD"), 0)
        self.assertEqual(keeper.in_kind_drawn_cents("USD"), 108)
        self.assertEqual(
            keeper.holder_settlement_escrow_cents("USD"), 108)
        # EUR untouched; conservation per currency.
        self.assertEqual(keeper.in_kind_cents("EUR"), 250)
        for currency in ("USD", "EUR"):
            self.assertEqual(
                keeper.in_kind_credited_cents(currency),
                keeper.in_kind_cents(currency)
                + keeper.in_kind_drawn_cents(currency))
            self.assertEqual(
                sum(e["amount_cents"] for e in keeper.journal
                    if e["kind"] == "in_kind_draw"
                    and e["currency"] == currency),
                keeper.in_kind_drawn_cents(currency))
        # No sats balance or sats draw count moved: no
        # conversion was invented (section 12).
        for currency in ("USD", "EUR"):
            self.assertEqual(
                {k: v for k, v in
                 keeper.balances(currency).items()
                 if not k.startswith("in_kind")
                 and k != "holder_settlement_escrow_cents"},
                sats_before[currency])
        self.assertEqual(keeper.draw_count("USD"), 1)

    def test_draw_refusals_mutate_and_journal_nothing(self):
        keeper, ref = self.obligation_keeper()
        keeper.draw(ref)
        keeper.draw_in_kind(ref)
        before = keeper.to_dict()
        # Single-shot reuse and malformed/unknown/future
        # references refuse whole; asserted amounts are
        # no longer an API.
        for bad in (ref, 0, -1, True, 1.5, "50", None,
                    999_999):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.draw_in_kind(bad)
            self.assertEqual(keeper.to_dict(), before)
        with self.assertRaises(TypeError):
            keeper.draw_in_kind("USD", 50)
        for currency in ("GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError):
                keeper.in_kind_drawn_cents(currency)

    def test_round_trip_and_old_journal_loads_unchanged(self):
        keeper, ref = self.obligation_keeper()
        keeper.draw(ref)
        keeper.draw_in_kind(ref)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.in_kind_cents("USD"), 0)
        self.assertEqual(loaded.in_kind_drawn_cents("USD"), 108)
        self.assertEqual(loaded.obligations(),
                         keeper.obligations())
        # Journals with no in-kind draw (credit-only and
        # pre-crediting shapes) load exactly as before.
        for old in (make_keeper(),):
            loaded_old = insurance.InsuranceKeeper.from_dict(
                copy.deepcopy(old.to_dict()))
            self.assertEqual(loaded_old.to_dict(), old.to_dict())
            self.assertEqual(
                loaded_old.in_kind_drawn_cents("USD"), 0)
        credit_only = make_keeper()
        credit_only.credit_in_kind("USD", 108)
        loaded_credit = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(credit_only.to_dict()))
        self.assertEqual(loaded_credit.to_dict(),
                         credit_only.to_dict())
        self.assertEqual(loaded_credit.in_kind_cents("USD"),
                         108)

    def test_forged_draw_fails_load_even_rechained(self):
        keeper, ref = self.obligation_keeper()
        keeper.draw(ref)
        keeper.draw_in_kind(ref)
        index = len(keeper.journal) - 1
        for field, value in (
                ("amount_cents", 109),
                ("obligation_cents", 1_949),
                ("uncovered_cents", 1_839),
                ("in_kind_balance_after", 1),
                ("in_kind_drawn_after", 109),
                ("escrow_in_kind_balance_after", 109),
                ("currency", "EUR"),
                ("obligation_ref", ref + 1),
                ("obligation_ref", True),
                ("amount_cents", 0),
                ("amount_cents", -108),
                ("amount_cents", True)):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            prev = insurance.GENESIS_PREV_HASH
            for entry in data["journal"]:
                entry["prev_hash"] = prev
                entry["entry_hash"] = \
                    insurance._entry_hash(entry)
                prev = entry["entry_hash"]
            with self.assertRaises(insurance.InsuranceError,
                                   msg=field):
                insurance.InsuranceKeeper.from_dict(data)


class InKindCoverageReportingTest(unittest.TestCase):
    """in_kind_coverage_bps / coverage_bps_including_in_kind:
    hypothetical reporting only (insurance.py header).
    Section 12 decided in-kind counts zero and is never
    converted, so these show only the face size and gate
    nothing; decided coverage excludes in-kind."""

    def test_zero_supply_is_none_for_both(self):
        keeper = make_keeper()
        keeper.credit_in_kind("USD", 108)
        self.assertIsNone(keeper.in_kind_coverage_bps("USD"))
        self.assertIsNone(
            keeper.coverage_bps_including_in_kind("USD", BASE))
        self.assertIsNone(keeper.in_kind_coverage_bps("EUR"))
        self.assertIsNone(
            keeper.coverage_bps_including_in_kind("EUR", BASE))

    def test_exact_floor_arithmetic_and_coverage_excludes(self):
        keeper, _ = minted_keeper()
        supply = keeper.engine.supply_cents("USD")
        self.assertEqual(supply, MINT_CENTS)
        fund_cents = (keeper.fund_sats("USD") * BASE
                      // lifecycle.SATS_PER_BTC)
        coverage_before = keeper.coverage_bps("USD", BASE)
        self.assertEqual(coverage_before,
                         fund_cents * 10_000 // supply)
        self.assertEqual(keeper.in_kind_coverage_bps("USD"), 0)
        self.assertEqual(
            keeper.coverage_bps_including_in_kind("USD", BASE),
            coverage_before)
        keeper.credit_in_kind("USD", 108)
        # Cents against cents of the same currency: exact
        # floor, no price involved.
        self.assertEqual(keeper.in_kind_coverage_bps("USD"),
                         108 * 10_000 // supply)
        # coverage_bps is unchanged and still excludes the
        # in-kind balance; the hypothetical including
        # variant adds exactly the in-kind cents to the
        # fund-cents numerator before the same floor.
        self.assertEqual(keeper.coverage_bps("USD", BASE),
                         coverage_before)
        including = keeper.coverage_bps_including_in_kind(
            "USD", BASE)
        self.assertEqual(
            including,
            (fund_cents + 108) * 10_000 // supply)
        self.assertGreater(including, coverage_before)
        self.assertEqual(
            including - coverage_before,
            keeper.in_kind_coverage_bps("USD"))
        # The other currency is untouched.
        self.assertIsNone(keeper.in_kind_coverage_bps("EUR"))

    def test_draw_in_kind_reduces_reported_coverage(self):
        keeper, _ = minted_keeper()
        supply = keeper.engine.supply_cents("USD")
        fund_cents = (keeper.fund_sats("USD") * BASE
                      // lifecycle.SATS_PER_BTC)
        keeper.credit_in_kind("USD", 108)
        before = keeper.in_kind_coverage_bps("USD")
        # Legacy in-kind draw history (section 19: the
        # asserted-amount shape loads only as history);
        # reporting is this test's subject.
        keeper = legacy_draw_keeper(keeper, "in_kind_draw",
                                    "USD", 50)
        self.assertEqual(keeper.in_kind_coverage_bps("USD"),
                         58 * 10_000 // supply)
        self.assertLess(keeper.in_kind_coverage_bps("USD"),
                        before)
        self.assertEqual(
            keeper.coverage_bps_including_in_kind("USD", BASE),
            (fund_cents + 58) * 10_000 // supply)
        # Drawing everything reports zero, not None: supply
        # still exists.
        keeper = legacy_draw_keeper(keeper, "in_kind_draw",
                                    "USD", 58)
        self.assertEqual(keeper.in_kind_coverage_bps("USD"), 0)

    def test_malformed_inputs_raise_and_mutate_nothing(self):
        keeper, _ = minted_keeper()
        keeper.credit_in_kind("USD", 108)
        before = keeper.to_dict()
        journal_len = len(keeper.journal)
        for currency in ("GBP", "usd", None, 123, True):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.in_kind_coverage_bps(currency)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.coverage_bps_including_in_kind(
                    currency, BASE)
        for bad_price in (0, -1, True, 1.5, "9000000", None):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad_price)):
                keeper.coverage_bps_including_in_kind(
                    "USD", bad_price)
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(len(keeper.journal), journal_len)

    def test_reporting_mutates_and_journals_nothing(self):
        keeper, _ = minted_keeper()
        keeper.credit_in_kind("USD", 108)
        before = keeper.to_dict()
        balances_before = {c: keeper.balances(c)
                           for c in ("USD", "EUR")}
        journal_len = len(keeper.journal)
        for price in (BASE, BASE * 2, 1):
            keeper.in_kind_coverage_bps("USD")
            keeper.coverage_bps_including_in_kind("USD", price)
            keeper.coverage_bps("USD", price)
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(len(keeper.journal), journal_len)
        for currency in ("USD", "EUR"):
            self.assertEqual(keeper.balances(currency),
                             balances_before[currency])


class DecidedInKindCountingTest(unittest.TestCase):
    """DECISIONS.md section 12: in-kind counts zero toward
    coverage and the 500 bps target, and no conversion
    exists. Hand-computed literals: minting 10,000 cents
    at BASE (BTC 90,000.00) locks 111,111 sats per side,
    the 10 bps mint fee is 111 sats and the fund keeps
    floor(111/2) = 55 sats; at BASE those 55 sats are
    floor(55 * 9,000,000 / 100,000,000) = 4 cents, i.e.
    4 bps of the 10,000-cent supply."""

    def test_face_sum_past_target_still_not_met(self):
        keeper, _ = minted_keeper()
        self.assertEqual(keeper.fund_sats("USD"), 55)
        self.assertEqual(keeper.decided_coverage_bps(
            "USD", BASE), 4)
        self.assertFalse(keeper.coverage_target_met(
            "USD", BASE))
        self.assertEqual(keeper.coverage_shortfall_bps(
            "USD", BASE), 496)
        self.assertEqual(keeper.in_kind_counted_cents(
            "USD"), 0)
        # 500 in-kind cents are 500 bps of face: the
        # hypothetical face sum is 504 bps, past target.
        keeper.credit_in_kind("USD", 500)
        self.assertEqual(keeper.in_kind_coverage_bps("USD"),
                         500)
        self.assertEqual(
            keeper.coverage_bps_including_in_kind(
                "USD", BASE), 504)
        # Decided figures do not move at all.
        self.assertEqual(keeper.in_kind_counted_cents(
            "USD"), 0)
        self.assertEqual(keeper.decided_coverage_bps(
            "USD", BASE), 4)
        self.assertFalse(keeper.coverage_target_met(
            "USD", BASE))
        self.assertEqual(keeper.coverage_shortfall_bps(
            "USD", BASE), 496)
        self.assertEqual(keeper.fund_sats("USD"), 55)
        # Spending it all in kind changes nothing either
        # (legacy draw history, as above).
        keeper = legacy_draw_keeper(keeper, "in_kind_draw",
                                    "USD", 500)
        self.assertEqual(keeper.decided_coverage_bps(
            "USD", BASE), 4)
        self.assertFalse(keeper.coverage_target_met(
            "USD", BASE))

    def test_target_met_on_sats_alone(self):
        keeper, _ = minted_keeper()
        keeper.credit_in_kind("USD", 500)
        # At 200x BASE the same 55 sats are worth
        # floor(55 * 1,800,000,000 / 100,000,000) = 990
        # cents = 990 bps: target met on sats alone,
        # shortfall zero, in-kind still counted zero.
        self.assertEqual(keeper.decided_coverage_bps(
            "USD", BASE * 200), 990)
        self.assertTrue(keeper.coverage_target_met(
            "USD", BASE * 200))
        self.assertEqual(keeper.coverage_shortfall_bps(
            "USD", BASE * 200), 0)
        self.assertEqual(keeper.in_kind_counted_cents(
            "USD"), 0)

    def test_zero_supply_and_malformed(self):
        keeper = make_keeper()
        keeper.credit_in_kind("EUR", 10_000)
        self.assertEqual(keeper.in_kind_counted_cents(
            "EUR"), 0)
        self.assertIsNone(keeper.decided_coverage_bps(
            "EUR", BASE))
        self.assertIsNone(keeper.coverage_target_met(
            "EUR", BASE))
        self.assertIsNone(keeper.coverage_shortfall_bps(
            "EUR", BASE))
        before = keeper.to_dict()
        journal_len = len(keeper.journal)
        for currency in ("GBP", "usd", None, 123, True):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.in_kind_counted_cents(currency)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.decided_coverage_bps(currency, BASE)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.coverage_target_met(currency, BASE)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.coverage_shortfall_bps(currency, BASE)
        for bad_price in (0, -1, True, 1.5, "9000000", None):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad_price)):
                keeper.decided_coverage_bps("EUR", bad_price)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad_price)):
                keeper.coverage_target_met("EUR", bad_price)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad_price)):
                keeper.coverage_shortfall_bps(
                    "EUR", bad_price)
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(len(keeper.journal), journal_len)

    def test_no_conversion_api_and_reporting_journals_nothing(
            self):
        keeper, _ = minted_keeper()
        keeper.credit_in_kind("USD", 500)
        # Section 12: no in-kind-to-sats conversion exists
        # on the keeper, at any price.
        for name in ("convert_in_kind", "convert_in_kind_to_sats",
                     "redeem_in_kind", "burn_in_kind"):
            self.assertFalse(hasattr(keeper, name), name)
        before = keeper.to_dict()
        journal_len = len(keeper.journal)
        keeper.in_kind_counted_cents("USD")
        keeper.decided_coverage_bps("USD", BASE)
        keeper.coverage_target_met("USD", BASE)
        keeper.coverage_shortfall_bps("USD", BASE)
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(len(keeper.journal), journal_len)
        # Reloaded state reports the same decided figures:
        # legacy journal shapes load unchanged and the
        # accessors derive from replayed balances.
        loaded = insurance.InsuranceKeeper.from_dict(
            keeper.to_dict())
        self.assertEqual(loaded.decided_coverage_bps(
            "USD", BASE), 4)
        self.assertFalse(loaded.coverage_target_met(
            "USD", BASE))
        self.assertEqual(loaded.in_kind_counted_cents(
            "USD"), 0)


class UnallocatedInsuranceClaimTest(unittest.TestCase):
    """claim_unallocated_insurance: the insurance slice of
    the unallocated mint/redeem half moves into the fund
    itself (insurance.py header; DECISIONS.md section 8)."""

    @staticmethod
    def rechain(journal):
        prev = insurance.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = insurance._entry_hash(entry)
            prev = entry["entry_hash"]

    def test_claim_moves_exact_slice_and_conserves(self):
        # Default mint + redeem: fee 111 sats each way, so
        # the unallocated half credited is 56 + 56 = 112;
        # split(112) = lp 89 / insurance 23 / protocol 0
        # (insurance takes the rounding remainder: 112 -
        # floor(80% of 112) = 23, above floor(20%) = 22).
        keeper, _ = minted_keeper()
        redeemed = keeper.redeem(
            "vault-1", signed_at(NOW + 30 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 30 * DAY)
        self.assertTrue(redeemed.applied, redeemed.failures)
        balances = keeper.balances("USD")
        self.assertEqual(balances["unallocated_credited_sats"],
                         112)
        self.assertEqual(
            balances["unallocated_insurance_claimed_sats"], 0)
        self.assertEqual(keeper.unallocated_sats("USD"), 112)
        self.assertEqual(
            keeper.unallocated_insurance_claimable_sats("USD"),
            23)
        split = keeper.unallocated_split_sats("USD")
        self.assertEqual(split, {"lp": 89, "insurance": 23,
                                 "protocol": 0})
        self.assertEqual(sum(split.values()),
                         keeper.unallocated_sats("USD"))
        fund_before = keeper.fund_sats("USD")
        total_before = fund_before + 112
        entry = keeper.claim_unallocated_insurance("USD")
        self.assertEqual(entry["kind"],
                         "unallocated_insurance_claim")
        self.assertEqual(entry["amount_sats"], 23)
        self.assertEqual(entry["insurance_allocation_sats"], 23)
        self.assertEqual(entry["unallocated_balance_after"], 89)
        self.assertEqual(entry["fund_balance_after"],
                         fund_before + 23)
        self.assertEqual(keeper.unallocated_sats("USD"), 89)
        self.assertEqual(keeper.fund_sats("USD"),
                         fund_before + 23)
        # Conservation: unallocated + fund is unchanged.
        self.assertEqual(keeper.fund_sats("USD")
                         + keeper.unallocated_sats("USD"),
                         total_before)
        self.assertEqual(
            keeper.balances("USD")
            ["unallocated_insurance_claimed_sats"], 23)
        self.assertEqual(
            keeper.unallocated_insurance_claimable_sats("USD"),
            0)
        # Outstanding split now sums to the reduced balance:
        # the claimed insurance slice has left it.
        split = keeper.unallocated_split_sats("USD")
        self.assertEqual(split, {"lp": 89, "insurance": 0,
                                 "protocol": 0})
        self.assertEqual(sum(split.values()),
                         keeper.unallocated_sats("USD"))
        # The other currency is untouched.
        self.assertEqual(keeper.fund_sats("EUR"), 0)
        self.assertEqual(keeper.unallocated_sats("EUR"), 0)

    def test_claim_after_more_fees_pays_only_increment(self):
        keeper, _ = minted_keeper()
        # One mint: credited 56, split lp 44 / insurance 12.
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 44, "insurance": 12,
                          "protocol": 0})
        first = keeper.claim_unallocated_insurance("USD")
        self.assertEqual(first["amount_sats"], 12)
        self.assertEqual(keeper.unallocated_sats("USD"), 44)
        self.assertEqual(keeper.fund_sats("USD"), 55 + 12)
        # A second mint credits another 56 (cumulative 112,
        # allocation 23): only the 11-sat increment is new.
        open_vault(keeper, "vault-2")
        self.assertTrue(mint(keeper, "vault-2",
                             twap_end=NOW - 360).applied)
        self.assertEqual(keeper.unallocated_sats("USD"), 100)
        self.assertEqual(
            keeper.unallocated_insurance_claimable_sats("USD"),
            11)
        split = keeper.unallocated_split_sats("USD")
        self.assertEqual(split, {"lp": 89, "insurance": 11,
                                 "protocol": 0})
        self.assertEqual(sum(split.values()), 100)
        second = keeper.claim_unallocated_insurance("USD")
        self.assertEqual(second["amount_sats"], 11)
        self.assertEqual(second["insurance_allocation_sats"],
                         23)
        self.assertEqual(keeper.unallocated_sats("USD"), 89)
        self.assertEqual(keeper.fund_sats("USD"), 55 + 12
                         + 55 + 11)
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 89, "insurance": 0,
                          "protocol": 0})
        # Journal claims sum to the cumulative claimed.
        self.assertEqual(
            sum(e["amount_sats"] for e in keeper.journal
                if e["kind"] == "unallocated_insurance_claim"),
            keeper.balances("USD")
            ["unallocated_insurance_claimed_sats"])

    def test_rounding_remainder_accrues_to_insurance(self):
        # Dust mint (100 cents): fee 1 sat, fund floor-half
        # 0, unallocated credited 1. split(1) gives lp 0 and
        # insurance the whole sat -- above floor(20% of 1)
        # = 0, the rounding remainder to the fund.
        keeper, minted = minted_keeper(mint_cents=100)
        self.assertEqual(minted.entry["fee_sats"], 1)
        self.assertEqual(keeper.fund_sats("USD"), 0)
        self.assertEqual(keeper.unallocated_sats("USD"), 1)
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 0, "insurance": 1,
                          "protocol": 0})
        entry = keeper.claim_unallocated_insurance("USD")
        self.assertEqual(entry["amount_sats"], 1)
        self.assertEqual(keeper.fund_sats("USD"), 1)
        self.assertEqual(keeper.unallocated_sats("USD"), 0)
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 0, "insurance": 0,
                          "protocol": 0})

    def test_claim_refusals_mutate_and_journal_nothing(self):
        # Zero fees: nothing claimable anywhere.
        keeper = make_keeper()
        before = keeper.to_dict()
        for currency in ("USD", "EUR", "GBP", "usd", None, 123):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.claim_unallocated_insurance(currency)
            self.assertEqual(keeper.to_dict(), before)
        # Unknown currency refuses even with fees present,
        # and the other currency's zero claimable refuses
        # without touching this currency's slice.
        keeper, _ = minted_keeper()
        before = keeper.to_dict()
        for currency in ("EUR", "GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.claim_unallocated_insurance(currency)
            self.assertEqual(keeper.to_dict(), before)
        for currency in ("GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError):
                keeper.unallocated_insurance_claimable_sats(
                    currency)
        # Second claim with no new fees refuses whole.
        keeper.claim_unallocated_insurance("USD")
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_unallocated_insurance("USD")
        self.assertEqual(keeper.to_dict(), before)

    def test_round_trip_and_old_journal_loads_unchanged(self):
        keeper, _ = minted_keeper()
        keeper.claim_unallocated_insurance("USD")
        open_vault(keeper, "vault-2")
        self.assertTrue(mint(keeper, "vault-2",
                             twap_end=NOW - 360).applied)
        keeper.claim_unallocated_insurance("USD")
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.balances("USD"),
                         keeper.balances("USD"))
        self.assertEqual(
            loaded.unallocated_insurance_claimable_sats("USD"),
            0)
        # A journal with no claim entry (pre-claim shape)
        # loads unchanged, claimable derived by replay.
        old, _ = minted_keeper()
        loaded_old = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(old.to_dict()))
        self.assertEqual(loaded_old.to_dict(), old.to_dict())
        self.assertEqual(
            loaded_old.unallocated_insurance_claimable_sats(
                "USD"), 12)
        self.assertEqual(
            loaded_old.balances("USD")
            ["unallocated_credited_sats"], 56)

    def test_forged_claim_fails_load_even_rechained(self):
        keeper, _ = minted_keeper()
        keeper.claim_unallocated_insurance("USD")
        index = len(keeper.journal) - 1
        for field, value in (
                ("amount_sats", 13),
                ("amount_sats", 0),
                ("insurance_allocation_sats", 13),
                ("unallocated_balance_after", 43),
                ("fund_balance_after", 68),
                ("currency", "EUR")):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            self.rechain(data["journal"])
            with self.assertRaises(insurance.InsuranceError,
                                   msg=field):
                insurance.InsuranceKeeper.from_dict(data)
        # Internally consistent forgery (amount and both
        # balances shifted together, hashes recomputed)
        # still fails: replay recomputes the claimable.
        data = copy.deepcopy(keeper.to_dict())
        claim = data["journal"][index]
        claim["amount_sats"] += 1
        claim["insurance_allocation_sats"] += 1
        claim["unallocated_balance_after"] -= 1
        claim["fund_balance_after"] += 1
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)

    def test_stored_zero_claim_fails_load(self):
        # A stored claim when nothing is claimable -- here
        # a second claim with no new fees, balances
        # unchanged and hashes recomputed -- is one no live
        # keeper produced and fails replay.
        keeper, _ = minted_keeper()
        keeper.claim_unallocated_insurance("USD")
        data = copy.deepcopy(keeper.to_dict())
        second = copy.deepcopy(data["journal"][-1])
        second["seq"] = len(data["journal"])
        second["amount_sats"] = 0
        data["journal"].append(second)
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)
        # Same with no fees at all.
        data = copy.deepcopy(make_keeper().to_dict())
        data["journal"].append({
            "seq": 0, "prev_hash": insurance.GENESIS_PREV_HASH,
            "kind": "unallocated_insurance_claim",
            "currency": "USD", "amount_sats": 0,
            "insurance_allocation_sats": 0,
            "unallocated_balance_after": 0,
            "fund_balance_after": 0, "entry_hash": "0" * 64})
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)



class KeeperFeeClaimTest(unittest.TestCase):
    """claim_keeper_fees: the roll-fee keeper remainder
    (DECISIONS.md section 5) moves out of accrual into the
    collective keeper-paid ledger (insurance.py header)."""

    @staticmethod
    def rechain(journal):
        prev = insurance.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = insurance._entry_hash(entry)
            prev = entry["entry_hash"]

    @staticmethod
    def rolled_keeper():
        keeper, _ = minted_keeper()
        result = keeper.roll(
            "vault-1", "vault-2",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"),
            stress_fired=False, breaker_active=False, now=MATURITY)
        assert result.applied, result.failures
        return keeper, result

    def test_claim_moves_exact_remainder_and_conserves(self):
        keeper, rolled = self.rolled_keeper()
        share = rolled.entry["roll_fee_keeper_sats"]
        self.assertGreater(share, 0)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         share)
        self.assertEqual(keeper.keeper_paid_sats("USD"), 0)
        balances = keeper.balances("USD")
        self.assertEqual(balances["keeper_credited_sats"], share)
        fund_before = keeper.fund_sats("USD")
        unallocated_before = keeper.unallocated_sats("USD")
        entry = keeper.claim_keeper_fees("USD")
        self.assertEqual(entry["kind"], "keeper_fee_claim")
        self.assertEqual(entry["amount_sats"], share)
        self.assertEqual(
            entry["keeper_claimable_balance_after"], 0)
        self.assertEqual(entry["keeper_paid_after"], share)
        self.assertEqual(keeper.keeper_claimable_sats("USD"), 0)
        self.assertEqual(keeper.keeper_paid_sats("USD"), share)
        # Conservation: credited == claimable + paid, and no
        # other balance moves (fund, unallocated, HP, EUR).
        balances = keeper.balances("USD")
        self.assertEqual(
            balances["keeper_credited_sats"],
            keeper.keeper_claimable_sats("USD")
            + keeper.keeper_paid_sats("USD"))
        self.assertEqual(keeper.fund_sats("USD"), fund_before)
        self.assertEqual(keeper.unallocated_sats("USD"),
                         unallocated_before)
        self.assertEqual(keeper.hp_claimable_sats("USD"), 0)
        self.assertEqual(keeper.keeper_claimable_sats("EUR"), 0)
        self.assertEqual(keeper.keeper_paid_sats("EUR"), 0)

    def test_claim_after_more_rolls_pays_only_increment(self):
        keeper, first_roll = self.rolled_keeper()
        first_share = first_roll.entry["roll_fee_keeper_sats"]
        first = keeper.claim_keeper_fees("USD")
        self.assertEqual(first["amount_sats"], first_share)
        # The successor rolls again at its maturity, at
        # least 7 days after the charged roll, so the fee
        # charges again and only its remainder is new.
        again_at = MATURITY + 7 * DAY
        second_roll = keeper.roll(
            "vault-2", "vault-3", signed_at(again_at),
            stress_fired=False, breaker_active=False,
            now=again_at)
        self.assertTrue(second_roll.applied,
                        second_roll.failures)
        second_share = second_roll.entry["roll_fee_keeper_sats"]
        self.assertGreater(second_share, 0)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         second_share)
        second = keeper.claim_keeper_fees("USD")
        self.assertEqual(second["amount_sats"], second_share)
        self.assertEqual(second["keeper_paid_after"],
                         first_share + second_share)
        self.assertEqual(keeper.keeper_claimable_sats("USD"), 0)
        balances = keeper.balances("USD")
        self.assertEqual(balances["keeper_credited_sats"],
                         first_share + second_share)
        # Journal claims sum to the cumulative paid.
        self.assertEqual(
            sum(e["amount_sats"] for e in keeper.journal
                if e["kind"] == "keeper_fee_claim"),
            keeper.keeper_paid_sats("USD"))

    def test_claim_refusals_mutate_and_journal_nothing(self):
        # No charged roll: nothing claimable anywhere, and
        # malformed currencies refuse the same way.
        keeper = make_keeper()
        before = keeper.to_dict()
        for currency in ("USD", "EUR", "GBP", "usd", None, 123,
                         True):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.claim_keeper_fees(currency)
            self.assertEqual(keeper.to_dict(), before)
        # Minted but never rolled: still zero claimable.
        keeper, _ = minted_keeper()
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_keeper_fees("USD")
        self.assertEqual(keeper.to_dict(), before)
        # The other currency's zero claimable and unknown
        # currencies refuse without touching this slice.
        keeper, _ = self.rolled_keeper()
        before = keeper.to_dict()
        for currency in ("EUR", "GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.claim_keeper_fees(currency)
            self.assertEqual(keeper.to_dict(), before)
        for currency in ("GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError):
                keeper.keeper_paid_sats(currency)
        # Second claim with no new roll fee refuses whole.
        keeper.claim_keeper_fees("USD")
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_keeper_fees("USD")
        self.assertEqual(keeper.to_dict(), before)

    def test_round_trip_and_old_journal_loads_unchanged(self):
        keeper, _ = self.rolled_keeper()
        keeper.claim_keeper_fees("USD")
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.balances("USD"),
                         keeper.balances("USD"))
        self.assertEqual(loaded.keeper_claimable_sats("USD"), 0)
        self.assertGreater(loaded.keeper_paid_sats("USD"), 0)
        # A journal with no claim entry (pre-claim shape)
        # loads unchanged; credited/claimable are derived
        # by replay from the roll_carry routing.
        old, rolled = self.rolled_keeper()
        loaded_old = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(old.to_dict()))
        self.assertEqual(loaded_old.to_dict(), old.to_dict())
        share = rolled.entry["roll_fee_keeper_sats"]
        self.assertEqual(
            loaded_old.keeper_claimable_sats("USD"), share)
        self.assertEqual(loaded_old.keeper_paid_sats("USD"), 0)
        self.assertEqual(
            loaded_old.balances("USD")["keeper_credited_sats"],
            share)

    def test_forged_claim_fails_load_even_rechained(self):
        keeper, _ = self.rolled_keeper()
        keeper.claim_keeper_fees("USD")
        index = len(keeper.journal) - 1
        for field, value in (
                ("amount_sats", 1),
                ("amount_sats", 0),
                ("keeper_claimable_balance_after", 1),
                ("keeper_paid_after", 1),
                ("currency", "EUR")):
            data = copy.deepcopy(keeper.to_dict())
            if field == "amount_sats" and value == 1:
                data["journal"][index][field] += 1
            elif field == "keeper_paid_after":
                data["journal"][index][field] += 1
            else:
                data["journal"][index][field] = value
            self.rechain(data["journal"])
            with self.assertRaises(insurance.InsuranceError,
                                   msg=field):
                insurance.InsuranceKeeper.from_dict(data)
        # Internally consistent forgery (amount and paid
        # shifted together, hashes recomputed) still
        # fails: replay recomputes the claimable balance.
        data = copy.deepcopy(keeper.to_dict())
        claim = data["journal"][index]
        claim["amount_sats"] += 1
        claim["keeper_paid_after"] += 1
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)

    def test_stored_zero_claim_fails_load(self):
        # A stored second claim with no new roll fee,
        # balances unchanged and hashes recomputed, is one
        # no live keeper produced and fails replay.
        keeper, _ = self.rolled_keeper()
        keeper.claim_keeper_fees("USD")
        data = copy.deepcopy(keeper.to_dict())
        second = copy.deepcopy(data["journal"][-1])
        second["seq"] = len(data["journal"])
        second["amount_sats"] = 0
        data["journal"].append(second)
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)
        # Same with no charged roll at all.
        data = copy.deepcopy(make_keeper().to_dict())
        data["journal"].append({
            "seq": 0, "prev_hash": insurance.GENESIS_PREV_HASH,
            "kind": "keeper_fee_claim", "currency": "USD",
            "amount_sats": 0,
            "keeper_claimable_balance_after": 0,
            "keeper_paid_after": 0, "entry_hash": "0" * 64})
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)



class HpFeeClaimTest(unittest.TestCase):
    """claim_hp_fees: the hedge-provider remainder of the
    paid stability fee (floor 20% fund / remainder hedge
    provider) moves out of accrual into the collective
    HP-paid ledger (insurance.py header)."""

    @staticmethod
    def rechain(journal):
        prev = insurance.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = insurance._entry_hash(entry)
            prev = entry["entry_hash"]

    @staticmethod
    def settled_keeper():
        keeper, _ = minted_keeper()
        result = keeper.redeem(
            "vault-1", signed_at(NOW + 30 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 30 * DAY)
        assert result.applied, result.failures
        return keeper, result

    def test_claim_moves_exact_remainder_and_conserves(self):
        keeper, redeemed = self.settled_keeper()
        share = redeemed.entry["hp_claimable_sats"]
        paid = redeemed.entry["stability_paid_sats"]
        self.assertGreater(share, 0)
        # The remainder after the floor-20% fund slice.
        self.assertEqual(share, paid - paid // 5)
        self.assertEqual(keeper.hp_claimable_sats("USD"),
                         share)
        self.assertEqual(keeper.hp_paid_sats("USD"), 0)
        balances = keeper.balances("USD")
        self.assertEqual(balances["hp_credited_sats"], share)
        fund_before = keeper.fund_sats("USD")
        unallocated_before = keeper.unallocated_sats("USD")
        entry = keeper.claim_hp_fees("USD")
        self.assertEqual(entry["kind"], "hp_fee_claim")
        self.assertEqual(entry["amount_sats"], share)
        self.assertEqual(
            entry["hp_claimable_balance_after"], 0)
        self.assertEqual(entry["hp_paid_after"], share)
        self.assertEqual(keeper.hp_claimable_sats("USD"), 0)
        self.assertEqual(keeper.hp_paid_sats("USD"), share)
        # Conservation: credited == claimable + paid, and no
        # other balance moves (fund, unallocated, keeper,
        # EUR).
        balances = keeper.balances("USD")
        self.assertEqual(
            balances["hp_credited_sats"],
            keeper.hp_claimable_sats("USD")
            + keeper.hp_paid_sats("USD"))
        self.assertEqual(keeper.fund_sats("USD"), fund_before)
        self.assertEqual(keeper.unallocated_sats("USD"),
                         unallocated_before)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         0)
        self.assertEqual(keeper.hp_claimable_sats("EUR"), 0)
        self.assertEqual(keeper.hp_paid_sats("EUR"), 0)

    def test_claim_after_more_settlements_pays_increment(self):
        keeper = make_keeper()
        open_vault(keeper, "vault-1")
        open_vault(keeper, "vault-2")
        self.assertTrue(mint(keeper, "vault-1").applied)
        self.assertTrue(mint(keeper, "vault-2",
                             twap_end=NOW - 360).applied)
        first_redeem = keeper.redeem(
            "vault-1", signed_at(NOW + 30 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 30 * DAY)
        self.assertTrue(first_redeem.applied,
                        first_redeem.failures)
        first_share = first_redeem.entry["hp_claimable_sats"]
        first = keeper.claim_hp_fees("USD")
        self.assertEqual(first["amount_sats"], first_share)
        # A second vault settling afterwards credits only
        # its own remainder as new claimable.
        second_redeem = keeper.redeem(
            "vault-2", signed_at(NOW + 31 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 31 * DAY)
        self.assertTrue(second_redeem.applied,
                        second_redeem.failures)
        second_share = second_redeem.entry["hp_claimable_sats"]
        self.assertGreater(second_share, 0)
        self.assertEqual(keeper.hp_claimable_sats("USD"),
                         second_share)
        second = keeper.claim_hp_fees("USD")
        self.assertEqual(second["amount_sats"], second_share)
        self.assertEqual(second["hp_paid_after"],
                         first_share + second_share)
        self.assertEqual(keeper.hp_claimable_sats("USD"), 0)
        balances = keeper.balances("USD")
        self.assertEqual(balances["hp_credited_sats"],
                         first_share + second_share)
        # Journal claims sum to the cumulative paid.
        self.assertEqual(
            sum(e["amount_sats"] for e in keeper.journal
                if e["kind"] == "hp_fee_claim"),
            keeper.hp_paid_sats("USD"))

    def test_claim_refusals_mutate_and_journal_nothing(self):
        # No stability settlement: nothing claimable
        # anywhere, and malformed currencies refuse the
        # same way.
        keeper = make_keeper()
        before = keeper.to_dict()
        for currency in ("USD", "EUR", "GBP", "usd", None, 123,
                         True):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.claim_hp_fees(currency)
            self.assertEqual(keeper.to_dict(), before)
        # Minted and accrued but never settled: accrual
        # credits nobody, still zero claimable.
        keeper, _ = minted_keeper()
        keeper.accrue("vault-1", NOW + 30 * DAY)
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_hp_fees("USD")
        self.assertEqual(keeper.to_dict(), before)
        # The other currency's zero claimable and unknown
        # currencies refuse without touching this slice.
        keeper, _ = self.settled_keeper()
        before = keeper.to_dict()
        for currency in ("EUR", "GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.claim_hp_fees(currency)
            self.assertEqual(keeper.to_dict(), before)
        for currency in ("GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError):
                keeper.hp_paid_sats(currency)
        # Second claim with no new settlement refuses whole.
        keeper.claim_hp_fees("USD")
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_hp_fees("USD")
        self.assertEqual(keeper.to_dict(), before)

    def test_round_trip_and_old_journal_loads_unchanged(self):
        keeper, _ = self.settled_keeper()
        keeper.claim_hp_fees("USD")
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.balances("USD"),
                         keeper.balances("USD"))
        self.assertEqual(loaded.hp_claimable_sats("USD"), 0)
        self.assertGreater(loaded.hp_paid_sats("USD"), 0)
        # A journal with no claim entry (pre-claim shape)
        # loads unchanged; credited/claimable are derived
        # by replay from the redeem routing.
        old, redeemed = self.settled_keeper()
        loaded_old = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(old.to_dict()))
        self.assertEqual(loaded_old.to_dict(), old.to_dict())
        share = redeemed.entry["hp_claimable_sats"]
        self.assertEqual(
            loaded_old.hp_claimable_sats("USD"), share)
        self.assertEqual(loaded_old.hp_paid_sats("USD"), 0)
        self.assertEqual(
            loaded_old.balances("USD")["hp_credited_sats"],
            share)

    def test_forged_claim_fails_load_even_rechained(self):
        keeper, _ = self.settled_keeper()
        keeper.claim_hp_fees("USD")
        index = len(keeper.journal) - 1
        for field, value in (
                ("amount_sats", 1),
                ("amount_sats", 0),
                ("hp_claimable_balance_after", 1),
                ("hp_paid_after", 1),
                ("currency", "EUR")):
            data = copy.deepcopy(keeper.to_dict())
            if field == "amount_sats" and value == 1:
                data["journal"][index][field] += 1
            elif field == "hp_paid_after":
                data["journal"][index][field] += 1
            else:
                data["journal"][index][field] = value
            self.rechain(data["journal"])
            with self.assertRaises(insurance.InsuranceError,
                                   msg=field):
                insurance.InsuranceKeeper.from_dict(data)
        # Internally consistent forgery (amount and paid
        # shifted together, hashes recomputed) still
        # fails: replay recomputes the claimable balance.
        data = copy.deepcopy(keeper.to_dict())
        claim = data["journal"][index]
        claim["amount_sats"] += 1
        claim["hp_paid_after"] += 1
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)

    def test_stored_zero_claim_fails_load(self):
        # A stored second claim with no new settlement,
        # balances unchanged and hashes recomputed, is one
        # no live keeper produced and fails replay.
        keeper, _ = self.settled_keeper()
        keeper.claim_hp_fees("USD")
        data = copy.deepcopy(keeper.to_dict())
        second = copy.deepcopy(data["journal"][-1])
        second["seq"] = len(data["journal"])
        second["amount_sats"] = 0
        data["journal"].append(second)
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)
        # Same with no stability settlement at all.
        data = copy.deepcopy(make_keeper().to_dict())
        data["journal"].append({
            "seq": 0, "prev_hash": insurance.GENESIS_PREV_HASH,
            "kind": "hp_fee_claim", "currency": "USD",
            "amount_sats": 0,
            "hp_claimable_balance_after": 0,
            "hp_paid_after": 0, "entry_hash": "0" * 64})
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)


class UnallocatedLpClaimTest(unittest.TestCase):
    """claim_unallocated_lp: the LP slice of the
    unallocated mint/redeem half moves out of accrual
    into the collective LP-paid ledger (insurance.py
    header; DECISIONS.md section 8). No individual LP
    is credited: attribution stays unspecified."""

    @staticmethod
    def rechain(journal):
        prev = insurance.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = insurance._entry_hash(entry)
            prev = entry["entry_hash"]

    def test_claim_moves_exact_slice_and_conserves(self):
        # Default mint + redeem: fee 111 sats each way, so
        # the unallocated half credited is 56 + 56 = 112;
        # split(112) = lp 89 / insurance 23 / protocol 0.
        keeper, _ = minted_keeper()
        redeemed = keeper.redeem(
            "vault-1", signed_at(NOW + 30 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 30 * DAY)
        self.assertTrue(redeemed.applied, redeemed.failures)
        balances = keeper.balances("USD")
        self.assertEqual(balances["unallocated_credited_sats"],
                         112)
        self.assertEqual(balances["unallocated_lp_paid_sats"],
                         0)
        self.assertEqual(keeper.unallocated_sats("USD"), 112)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 89)
        self.assertEqual(keeper.unallocated_lp_paid_sats("USD"),
                         0)
        split = keeper.unallocated_split_sats("USD")
        self.assertEqual(split, {"lp": 89, "insurance": 23,
                                 "protocol": 0})
        self.assertEqual(sum(split.values()),
                         keeper.unallocated_sats("USD"))
        fund_before = keeper.fund_sats("USD")
        total_before = 112 + keeper.unallocated_lp_paid_sats(
            "USD")
        entry = keeper.claim_unallocated_lp("USD")
        self.assertEqual(entry["kind"], "unallocated_lp_claim")
        self.assertEqual(entry["amount_sats"], 89)
        self.assertEqual(entry["lp_allocation_sats"], 89)
        self.assertEqual(entry["unallocated_balance_after"], 23)
        self.assertEqual(entry["lp_paid_after"], 89)
        self.assertEqual(keeper.unallocated_sats("USD"), 23)
        self.assertEqual(keeper.unallocated_lp_paid_sats("USD"),
                         89)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 0)
        # Conservation: unallocated + paid is unchanged, and
        # the fund does not move.
        self.assertEqual(keeper.unallocated_sats("USD")
                         + keeper.unallocated_lp_paid_sats(
                             "USD"),
                         total_before)
        self.assertEqual(keeper.fund_sats("USD"), fund_before)
        # Outstanding split now sums to the reduced balance:
        # the claimed LP slice has left it, insurance stays.
        split = keeper.unallocated_split_sats("USD")
        self.assertEqual(split, {"lp": 0, "insurance": 23,
                                 "protocol": 0})
        self.assertEqual(sum(split.values()),
                         keeper.unallocated_sats("USD"))
        # The other currency is untouched.
        self.assertEqual(keeper.unallocated_sats("EUR"), 0)
        self.assertEqual(keeper.unallocated_lp_paid_sats("EUR"),
                         0)

    def test_claim_after_more_fees_pays_only_increment(self):
        keeper, _ = minted_keeper()
        # One mint: credited 56, split lp 44 / insurance 12.
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 44, "insurance": 12,
                          "protocol": 0})
        first = keeper.claim_unallocated_lp("USD")
        self.assertEqual(first["amount_sats"], 44)
        self.assertEqual(keeper.unallocated_sats("USD"), 12)
        # A second mint credits another 56 (cumulative 112,
        # LP allocation 89): only the 45-sat increment is
        # new claimable.
        open_vault(keeper, "vault-2")
        self.assertTrue(mint(keeper, "vault-2",
                             twap_end=NOW - 360).applied)
        self.assertEqual(keeper.unallocated_sats("USD"), 68)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 45)
        split = keeper.unallocated_split_sats("USD")
        self.assertEqual(split, {"lp": 45, "insurance": 23,
                                 "protocol": 0})
        self.assertEqual(sum(split.values()), 68)
        second = keeper.claim_unallocated_lp("USD")
        self.assertEqual(second["amount_sats"], 45)
        self.assertEqual(second["lp_allocation_sats"], 89)
        self.assertEqual(second["lp_paid_after"], 89)
        self.assertEqual(keeper.unallocated_sats("USD"), 23)
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 0, "insurance": 23,
                          "protocol": 0})
        # Journal claims sum to the cumulative paid.
        self.assertEqual(
            sum(e["amount_sats"] for e in keeper.journal
                if e["kind"] == "unallocated_lp_claim"),
            keeper.unallocated_lp_paid_sats("USD"))

    def test_interleaved_claims_conserve_in_either_order(self):
        # Insurance-then-LP and LP-then-insurance both end
        # with the whole credited half claimed out, the
        # split summing to the balance at every step.
        for order in (("insurance", "lp"), ("lp", "insurance")):
            keeper, _ = minted_keeper()
            redeemed = keeper.redeem(
                "vault-1", signed_at(NOW + 30 * DAY),
                stress_fired=False, breaker_active=False,
                now=NOW + 30 * DAY)
            self.assertTrue(redeemed.applied,
                            redeemed.failures)
            fund_before = keeper.fund_sats("USD")
            claims = {
                "insurance":
                    keeper.claim_unallocated_insurance,
                "lp": keeper.claim_unallocated_lp}
            amounts = {}
            for name in order:
                entry = claims[name]("USD")
                amounts[name] = entry["amount_sats"]
                split = keeper.unallocated_split_sats("USD")
                self.assertEqual(
                    sum(split.values()),
                    keeper.unallocated_sats("USD"),
                    msg=str(order))
            self.assertEqual(amounts, {"insurance": 23,
                                       "lp": 89})
            self.assertEqual(keeper.unallocated_sats("USD"), 0)
            self.assertEqual(
                keeper.unallocated_split_sats("USD"),
                {"lp": 0, "insurance": 0, "protocol": 0})
            self.assertEqual(keeper.fund_sats("USD"),
                             fund_before + 23)
            self.assertEqual(
                keeper.unallocated_lp_paid_sats("USD"), 89)
            # Conservation over the whole half: fund gain +
            # LP paid == credited.
            self.assertEqual(
                keeper.fund_sats("USD") - fund_before
                + keeper.unallocated_lp_paid_sats("USD"), 112)
            loaded = insurance.InsuranceKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
            self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_claim_refusals_mutate_and_journal_nothing(self):
        # Zero fees: nothing claimable anywhere, and
        # malformed currencies refuse the same way.
        keeper = make_keeper()
        before = keeper.to_dict()
        for currency in ("USD", "EUR", "GBP", "usd", None, 123,
                         True):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.claim_unallocated_lp(currency)
            self.assertEqual(keeper.to_dict(), before)
        # Dust mint (100 cents): credited 1, split lp 0 /
        # insurance 1 -- the LP claimable is zero even
        # though the unallocated balance is not.
        keeper, _ = minted_keeper(mint_cents=100)
        self.assertEqual(keeper.unallocated_sats("USD"), 1)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 0)
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_unallocated_lp("USD")
        self.assertEqual(keeper.to_dict(), before)
        # Unknown currency refuses even with fees present,
        # and the other currency's zero claimable refuses
        # without touching this currency's slice.
        keeper, _ = minted_keeper()
        before = keeper.to_dict()
        for currency in ("EUR", "GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(currency)):
                keeper.claim_unallocated_lp(currency)
            self.assertEqual(keeper.to_dict(), before)
        for currency in ("GBP", None, 123):
            with self.assertRaises(insurance.InsuranceError):
                keeper.unallocated_lp_claimable_sats(currency)
            with self.assertRaises(insurance.InsuranceError):
                keeper.unallocated_lp_paid_sats(currency)
        # Second claim with no new fees refuses whole.
        keeper.claim_unallocated_lp("USD")
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_unallocated_lp("USD")
        self.assertEqual(keeper.to_dict(), before)

    def test_round_trip_and_old_journal_loads_unchanged(self):
        keeper, _ = minted_keeper()
        keeper.claim_unallocated_lp("USD")
        open_vault(keeper, "vault-2")
        self.assertTrue(mint(keeper, "vault-2",
                             twap_end=NOW - 360).applied)
        keeper.claim_unallocated_lp("USD")
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.balances("USD"),
                         keeper.balances("USD"))
        self.assertEqual(
            loaded.unallocated_lp_claimable_sats("USD"), 0)
        self.assertEqual(loaded.unallocated_lp_paid_sats("USD"),
                         89)
        # A journal with no LP claim entry (pre-claim shape)
        # loads unchanged, claimable derived by replay.
        old, _ = minted_keeper()
        loaded_old = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(old.to_dict()))
        self.assertEqual(loaded_old.to_dict(), old.to_dict())
        self.assertEqual(
            loaded_old.unallocated_lp_claimable_sats("USD"),
            44)
        self.assertEqual(
            loaded_old.unallocated_lp_paid_sats("USD"), 0)
        self.assertEqual(
            loaded_old.balances("USD")
            ["unallocated_credited_sats"], 56)

    def test_forged_claim_fails_load_even_rechained(self):
        keeper, _ = minted_keeper()
        keeper.claim_unallocated_lp("USD")
        index = len(keeper.journal) - 1
        for field, value in (
                ("amount_sats", 45),
                ("amount_sats", 0),
                ("lp_allocation_sats", 45),
                ("unallocated_balance_after", 11),
                ("lp_paid_after", 45),
                ("currency", "EUR")):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            self.rechain(data["journal"])
            with self.assertRaises(insurance.InsuranceError,
                                   msg=field):
                insurance.InsuranceKeeper.from_dict(data)
        # Internally consistent forgery (amount, allocation
        # and both balances shifted together, hashes
        # recomputed) still fails: replay recomputes the
        # claimable slice.
        data = copy.deepcopy(keeper.to_dict())
        claim = data["journal"][index]
        claim["amount_sats"] += 1
        claim["lp_allocation_sats"] += 1
        claim["unallocated_balance_after"] -= 1
        claim["lp_paid_after"] += 1
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)

    def test_stored_zero_claim_fails_load(self):
        # A stored claim when nothing is claimable -- here
        # a second claim with no new fees, balances
        # unchanged and hashes recomputed -- is one no live
        # keeper produced and fails replay.
        keeper, _ = minted_keeper()
        keeper.claim_unallocated_lp("USD")
        data = copy.deepcopy(keeper.to_dict())
        second = copy.deepcopy(data["journal"][-1])
        second["seq"] = len(data["journal"])
        second["amount_sats"] = 0
        data["journal"].append(second)
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)
        # Same with no fees at all.
        data = copy.deepcopy(make_keeper().to_dict())
        data["journal"].append({
            "seq": 0, "prev_hash": insurance.GENESIS_PREV_HASH,
            "kind": "unallocated_lp_claim",
            "currency": "USD", "amount_sats": 0,
            "lp_allocation_sats": 0,
            "unallocated_balance_after": 0,
            "lp_paid_after": 0, "entry_hash": "0" * 64})
        self.rechain(data["journal"])
        with self.assertRaises(insurance.InsuranceError):
            insurance.InsuranceKeeper.from_dict(data)


class CreditedReportingTest(unittest.TestCase):
    """keeper_credited_sats / hp_credited_sats /
    unallocated_credited_sats /
    unallocated_insurance_claimed_sats: reporting-only
    accessors over the replay-derived cumulative totals
    (insurance.py header), so credited == claimable +
    paid is externally auditable. No transition, claim,
    draw or gate uses them."""

    ACCESSORS = ("keeper_credited_sats", "hp_credited_sats",
                 "unallocated_credited_sats",
                 "unallocated_insurance_claimed_sats")

    def test_zero_initially_and_bad_currency_raises(self):
        keeper = make_keeper()
        for currency in ("USD", "EUR"):
            for name in self.ACCESSORS:
                self.assertEqual(
                    getattr(keeper, name)(currency), 0,
                    msg=name)
        before = keeper.to_dict()
        journal_len = len(keeper.journal)
        for currency in ("GBP", "usd", None, 123, True):
            for name in self.ACCESSORS:
                with self.assertRaises(
                        insurance.InsuranceError,
                        msg=f"{name}({currency!r})"):
                    getattr(keeper, name)(currency)
        # Reporting mutates and journals nothing.
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(len(keeper.journal), journal_len)

    def test_unallocated_credited_and_insurance_claimed(self):
        # One mint credits 56 to the unallocated half
        # (split lp 44 / insurance 12); the redeem at
        # +30 days credits another 56 (cumulative 112,
        # split lp 89 / insurance 23).
        keeper, _ = minted_keeper()
        self.assertEqual(keeper.unallocated_credited_sats(
            "USD"), 56)
        self.assertEqual(
            keeper.unallocated_insurance_claimed_sats("USD"),
            0)
        redeemed = keeper.redeem(
            "vault-1", signed_at(NOW + 30 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 30 * DAY)
        self.assertTrue(redeemed.applied, redeemed.failures)
        self.assertEqual(keeper.unallocated_credited_sats(
            "USD"), 112)
        # Conservation before any claim: credited is the
        # balance, and each cumulative allocation is
        # claimable + already claimed/paid.
        self.assertEqual(
            keeper.unallocated_credited_sats("USD"),
            keeper.unallocated_sats("USD")
            + keeper.unallocated_insurance_claimed_sats(
                "USD")
            + keeper.unallocated_lp_paid_sats("USD"))
        self.assertEqual(
            keeper.unallocated_insurance_claimable_sats(
                "USD")
            + keeper.unallocated_insurance_claimed_sats(
                "USD"), 23)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD")
            + keeper.unallocated_lp_paid_sats("USD"), 89)
        # Claims move slices out; credited does not move.
        keeper.claim_unallocated_insurance("USD")
        self.assertEqual(keeper.unallocated_credited_sats(
            "USD"), 112)
        self.assertEqual(
            keeper.unallocated_insurance_claimed_sats("USD"),
            23)
        self.assertEqual(
            keeper.unallocated_insurance_claimable_sats(
                "USD")
            + keeper.unallocated_insurance_claimed_sats(
                "USD"), 23)
        self.assertEqual(
            keeper.unallocated_credited_sats("USD"),
            keeper.unallocated_sats("USD")
            + keeper.unallocated_insurance_claimed_sats(
                "USD")
            + keeper.unallocated_lp_paid_sats("USD"))
        keeper.claim_unallocated_lp("USD")
        self.assertEqual(keeper.unallocated_credited_sats(
            "USD"), 112)
        self.assertEqual(keeper.unallocated_sats("USD"), 0)
        self.assertEqual(
            keeper.unallocated_credited_sats("USD"),
            keeper.unallocated_sats("USD")
            + keeper.unallocated_insurance_claimed_sats(
                "USD")
            + keeper.unallocated_lp_paid_sats("USD"))
        # The other currency is untouched.
        self.assertEqual(keeper.unallocated_credited_sats(
            "EUR"), 0)
        self.assertEqual(
            keeper.unallocated_insurance_claimed_sats("EUR"),
            0)

    def test_keeper_credited_conserves_across_claims(self):
        keeper, rolled = KeeperFeeClaimTest.rolled_keeper()
        share = rolled.entry["roll_fee_keeper_sats"]
        self.assertGreater(share, 0)
        self.assertEqual(keeper.keeper_credited_sats("USD"),
                         share)
        self.assertEqual(
            keeper.keeper_credited_sats("USD"),
            keeper.keeper_claimable_sats("USD")
            + keeper.keeper_paid_sats("USD"))
        keeper.claim_keeper_fees("USD")
        # The claim does not change credited.
        self.assertEqual(keeper.keeper_credited_sats("USD"),
                         share)
        self.assertEqual(
            keeper.keeper_credited_sats("USD"),
            keeper.keeper_claimable_sats("USD")
            + keeper.keeper_paid_sats("USD"))
        # A second charged roll grows credited by exactly
        # its remainder.
        again_at = MATURITY + 7 * DAY
        second_roll = keeper.roll(
            "vault-2", "vault-3", signed_at(again_at),
            stress_fired=False, breaker_active=False,
            now=again_at)
        self.assertTrue(second_roll.applied,
                        second_roll.failures)
        second_share = second_roll.entry[
            "roll_fee_keeper_sats"]
        self.assertGreater(second_share, 0)
        self.assertEqual(keeper.keeper_credited_sats("USD"),
                         share + second_share)
        self.assertEqual(
            keeper.keeper_credited_sats("USD"),
            keeper.keeper_claimable_sats("USD")
            + keeper.keeper_paid_sats("USD"))
        self.assertEqual(keeper.keeper_credited_sats("EUR"),
                         0)

    def test_hp_credited_conserves_across_claims(self):
        keeper = make_keeper()
        open_vault(keeper, "vault-1")
        open_vault(keeper, "vault-2")
        self.assertTrue(mint(keeper, "vault-1").applied)
        self.assertTrue(mint(keeper, "vault-2",
                             twap_end=NOW - 360).applied)
        # Accrual alone credits nobody: credited grows
        # only when stability is actually paid at redeem.
        self.assertEqual(keeper.hp_credited_sats("USD"), 0)
        first_redeem = keeper.redeem(
            "vault-1", signed_at(NOW + 30 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 30 * DAY)
        self.assertTrue(first_redeem.applied,
                        first_redeem.failures)
        first_share = first_redeem.entry["hp_claimable_sats"]
        self.assertGreater(first_share, 0)
        self.assertEqual(keeper.hp_credited_sats("USD"),
                         first_share)
        self.assertEqual(
            keeper.hp_credited_sats("USD"),
            keeper.hp_claimable_sats("USD")
            + keeper.hp_paid_sats("USD"))
        keeper.claim_hp_fees("USD")
        # The claim does not change credited.
        self.assertEqual(keeper.hp_credited_sats("USD"),
                         first_share)
        self.assertEqual(
            keeper.hp_credited_sats("USD"),
            keeper.hp_claimable_sats("USD")
            + keeper.hp_paid_sats("USD"))
        # A second settlement grows credited by exactly
        # its remainder.
        second_redeem = keeper.redeem(
            "vault-2", signed_at(NOW + 31 * DAY),
            stress_fired=False, breaker_active=False,
            now=NOW + 31 * DAY)
        self.assertTrue(second_redeem.applied,
                        second_redeem.failures)
        second_share = second_redeem.entry[
            "hp_claimable_sats"]
        self.assertGreater(second_share, 0)
        self.assertEqual(keeper.hp_credited_sats("USD"),
                         first_share + second_share)
        self.assertEqual(
            keeper.hp_credited_sats("USD"),
            keeper.hp_claimable_sats("USD")
            + keeper.hp_paid_sats("USD"))
        self.assertEqual(keeper.hp_credited_sats("EUR"), 0)

    def test_round_trip_preserves_credited_values(self):
        # One keeper with every flow: mint (unallocated),
        # charged roll (keeper), redeem of the successor
        # (stability settlement to the HP remainder plus
        # the redeem fee's unallocated half), then every
        # claim.
        keeper, rolled = KeeperFeeClaimTest.rolled_keeper()
        redeemed = keeper.redeem(
            "vault-2", signed_at(MATURITY + 30 * DAY),
            stress_fired=False, breaker_active=False,
            now=MATURITY + 30 * DAY)
        self.assertTrue(redeemed.applied, redeemed.failures)
        keeper.claim_unallocated_insurance("USD")
        keeper.claim_unallocated_lp("USD")
        keeper.claim_keeper_fees("USD")
        keeper.claim_hp_fees("USD")
        values = {name: getattr(keeper, name)("USD")
                  for name in self.ACCESSORS}
        for name, value in values.items():
            self.assertGreater(value, 0, msg=name)
            self.assertEqual(value,
                             keeper.balances("USD")[name],
                             msg=name)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        for name, value in values.items():
            self.assertEqual(getattr(loaded, name)("USD"),
                             value, msg=name)
            self.assertEqual(getattr(loaded, name)("EUR"), 0,
                             msg=name)


class ShortfallHistoryReportingTest(unittest.TestCase):
    """drawn_sats / uncovered_sats / stability_unpaid_sats:
    reporting-only accessors over the cumulative
    shortfall-history totals (insurance.py header), so
    cumulative covered draws, cumulative uncovered
    haircut and cumulative unpaid stability are
    externally auditable without the raw balances dict.
    No transition, claim, draw or gate uses them."""

    ACCESSORS = ("drawn_sats", "uncovered_sats",
                 "stability_unpaid_sats")

    def test_zero_initially_and_bad_currency_raises(self):
        keeper = make_keeper()
        for currency in ("USD", "EUR"):
            for name in self.ACCESSORS:
                self.assertEqual(
                    getattr(keeper, name)(currency), 0,
                    msg=name)
        # A mint alone records no shortfall history.
        keeper, _ = minted_keeper()
        for name in self.ACCESSORS:
            self.assertEqual(getattr(keeper, name)("USD"), 0,
                             msg=name)
        before = keeper.to_dict()
        journal_len = len(keeper.journal)
        for currency in ("BTC", "GBP", "usd", None, 123, True):
            for name in self.ACCESSORS:
                with self.assertRaises(
                        insurance.InsuranceError,
                        msg=f"{name}({currency!r})"):
                    getattr(keeper, name)(currency)
        # Reporting mutates and journals nothing.
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(len(keeper.journal), journal_len)

    def test_drawn_and_uncovered_accumulate_exactly(self):
        # Two vaults, fund 110 (55 + 55). First obligation
        # shortfall 26 (44,770.00 gap, as in
        # test_draw_covered_uncovered_and_count): fully
        # covered, nothing uncovered yet.
        keeper, _ = minted_keeper()
        open_vault(keeper, "vault-2", "USD")
        self.assertTrue(mint(keeper, "vault-2",
                             twap_end=NOW - 360).applied)
        gap1 = gap_settle(keeper, "vault-1",
                          price_cents=44_770 * USD)
        first = keeper.draw(gap1.entry["obligation_ref"])
        self.assertEqual(first["covered_sats"], 26)
        self.assertEqual(keeper.drawn_sats("USD"), 26)
        self.assertEqual(keeper.uncovered_sats("USD"), 0)
        self.assertEqual(
            keeper.drawn_sats("USD")
            + keeper.uncovered_sats("USD"), 26)
        # Second obligation shortfall 54,168 exhausts the
        # fund: the rest is the recorded haircut amount.
        gap2 = gap_settle(keeper, "vault-2", twap_end=NOW - 60)
        second = keeper.draw(gap2.entry["obligation_ref"])
        self.assertEqual(second["covered_sats"], 84)
        self.assertEqual(second["uncovered_sats"], 54_084)
        self.assertEqual(keeper.drawn_sats("USD"), 110)
        self.assertEqual(keeper.uncovered_sats("USD"), 54_084)
        # Drawn + uncovered == sum of all shortfalls.
        self.assertEqual(
            keeper.drawn_sats("USD")
            + keeper.uncovered_sats("USD"),
            26 + 54_168)
        self.assertEqual(keeper.drawn_sats("USD"),
                         keeper.balances("USD")["drawn_sats"])
        self.assertEqual(
            keeper.uncovered_sats("USD"),
            keeper.balances("USD")["uncovered_sats"])
        # Draws record no stability shortfall, and the
        # other currency is untouched.
        self.assertEqual(keeper.stability_unpaid_sats("USD"), 0)
        for name in self.ACCESSORS:
            self.assertEqual(getattr(keeper, name)("EUR"), 0,
                             msg=name)

    def test_stability_unpaid_exact_and_unchanged_by_draw(self):
        # Same scenario as
        # test_redeem_unpaid_shortfall_when_user_net_small:
        # eight years at the 8% ceiling, redeem at the
        # 2.0x CET cap, so payable exceeds user_net.
        keeper, minted = minted_keeper()
        coll = minted.engine_entry["collateral_sats_per_side"]
        later = NOW + 8 * 365 * DAY
        ecb_date = datetime.datetime.fromtimestamp(
            later, datetime.timezone.utc).date().isoformat()
        result = keeper.redeem(
            "vault-1",
            signed(180_000 * USD, twap_end=later, now=later,
                   ecb_date=ecb_date),
            stress_fired=False, breaker_active=False, now=later,
            rate_bps=800)
        self.assertTrue(result.applied, result.failures)
        payable = coll * 800 * (8 * 365 * DAY) \
            // (10_000 * 365 * DAY)
        user_net = result.engine_entry["user_net_sats"]
        self.assertGreater(payable, user_net)
        unpaid = payable - user_net
        self.assertEqual(keeper.stability_unpaid_sats("USD"),
                         unpaid)
        self.assertEqual(
            keeper.stability_unpaid_sats("USD"),
            keeper.balances("USD")["stability_unpaid_sats"])
        # Recording the unpaid shortfall drew nothing and
        # created no obligation: stability_unpaid is not
        # drawable (section 19).
        self.assertEqual(keeper.draw_count("USD"), 0)
        self.assertEqual(keeper.drawn_sats("USD"), 0)
        self.assertEqual(keeper.uncovered_sats("USD"), 0)
        self.assertEqual(keeper.obligations(), {})
        self.assertEqual(keeper.stability_unpaid_sats("EUR"), 0)
        # A later real obligation draw moves
        # drawn/uncovered only; the unpaid total is
        # unchanged by draw(). Minting vault-2 adds 55 to
        # the fund; its 54,168 shortfall is covered by
        # fund + 55 and the rest is uncovered.
        fund = keeper.fund_sats("USD")
        self.assertGreater(fund, 0)
        open_vault(keeper, "vault-2", "USD")
        minted2 = keeper.mint(
            "vault-2", signed_at(later, offset=360),
            stress_fired=False, breaker_active=False, now=later)
        self.assertTrue(minted2.applied, minted2.failures)
        gap = keeper.gap_settle(
            "vault-2",
            signed(36_000 * USD, twap_end=later, now=later,
                   ecb_date=ecb_date),
            stress_fired=False, breaker_active=False, now=later)
        self.assertTrue(gap.applied, gap.failures)
        self.assertEqual(gap.entry["shortfall_sats"], 54_168)
        keeper.draw(gap.entry["obligation_ref"])
        self.assertEqual(keeper.drawn_sats("USD"), fund + 55)
        self.assertEqual(keeper.uncovered_sats("USD"),
                         54_168 - fund - 55)
        self.assertEqual(keeper.stability_unpaid_sats("USD"),
                         unpaid)

    def test_round_trip_preserves_shortfall_history(self):
        # One keeper with every shortfall flow: unpaid
        # stability at redeem, then a draw exhausting the
        # fund with an uncovered remainder.
        keeper, _ = minted_keeper()
        later = NOW + 8 * 365 * DAY
        ecb_date = datetime.datetime.fromtimestamp(
            later, datetime.timezone.utc).date().isoformat()
        result = keeper.redeem(
            "vault-1",
            signed(180_000 * USD, twap_end=later, now=later,
                   ecb_date=ecb_date),
            stress_fired=False, breaker_active=False, now=later,
            rate_bps=800)
        self.assertTrue(result.applied, result.failures)
        fund = keeper.fund_sats("USD")
        open_vault(keeper, "vault-2", "USD")
        minted2 = keeper.mint(
            "vault-2", signed_at(later, offset=360),
            stress_fired=False, breaker_active=False, now=later)
        self.assertTrue(minted2.applied, minted2.failures)
        gap = keeper.gap_settle(
            "vault-2",
            signed(36_000 * USD, twap_end=later, now=later,
                   ecb_date=ecb_date),
            stress_fired=False, breaker_active=False, now=later)
        self.assertTrue(gap.applied, gap.failures)
        keeper.draw(gap.entry["obligation_ref"])
        values = {name: getattr(keeper, name)("USD")
                  for name in self.ACCESSORS}
        for name, value in values.items():
            self.assertGreater(value, 0, msg=name)
            self.assertEqual(value,
                             keeper.balances("USD")[name],
                             msg=name)
        self.assertEqual(
            values["drawn_sats"] + values["uncovered_sats"],
            54_168)
        self.assertEqual(values["drawn_sats"], fund + 55)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        for name, value in values.items():
            self.assertEqual(getattr(loaded, name)("USD"),
                             value, msg=name)
            self.assertEqual(getattr(loaded, name)("EUR"), 0,
                             msg=name)

    def test_reporting_mutates_and_journals_nothing(self):
        keeper, _ = minted_keeper()
        gap = gap_settle(keeper)
        keeper.draw(gap.entry["obligation_ref"])
        self.assertGreater(keeper.drawn_sats("USD"), 0)
        self.assertGreater(keeper.uncovered_sats("USD"), 0)
        before = keeper.to_dict()
        journal_len = len(keeper.journal)
        balances_before = {currency: keeper.balances(currency)
                           for currency in ("USD", "EUR")}
        for currency in ("USD", "EUR"):
            for name in self.ACCESSORS:
                getattr(keeper, name)(currency)
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(len(keeper.journal), journal_len)
        for currency in ("USD", "EUR"):
            self.assertEqual(keeper.balances(currency),
                             balances_before[currency])


if __name__ == "__main__":
    unittest.main()
