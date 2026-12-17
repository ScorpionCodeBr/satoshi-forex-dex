# Offline tests for the SFD Phase 2 keeper composition
# (composed.py): insurance + auto-roll sharing one engine,
# so an auto-roll accrues stability to the roll time and
# carries the payable to the successor through
# InsuranceKeeper.roll instead of stranding it, unwatch
# removes a lineage (open, due, or stranded after a watched
# redeem) so a manual roll is allowed again, and every
# subsystem reloads strictly.
#
# Rounds are built and signed exactly as in test_engine.py /
# test_autoroll.py / test_insurance.py
# (attestation_v2.build_round_v2 + oracle.sign_round under
# the tier keys): no signing shortcut bypasses validation. A
# calm selection attests exactly the price named.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import attestation_v2  # noqa: E402
import autoroll  # noqa: E402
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
TRIGGER = 63_000 * USD  # exactly -30% of BASE
MINT_CENTS = 10_000  # SATUSD 100.00
DAY = 86_400
MATURITY = NOW + lifecycle.MATURITY_SECONDS
RATE = 500  # explicit caller rate, inside [100, 800]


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


def signed_at(epoch, price_cents=BASE, tier="normal", offset=60):
    """A calm signed round fresh at a future epoch."""
    ecb_date = datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()
    return signed(price_cents, tier=tier,
                  twap_end=epoch - offset, now=epoch,
                  ecb_date=ecb_date)


def stability(collateral, rate_bps, elapsed):
    return collateral * rate_bps * elapsed // (10_000 * 365 * DAY)


def make_keeper():
    return composed.ComposedKeeper(engine.Engine())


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


def minted_watched(vault_id="vault-1", currency="USD"):
    keeper = make_keeper()
    open_vault(keeper, vault_id, currency)
    result = mint(keeper, vault_id)
    assert result.applied, result.failures
    keeper.watch(vault_id)
    return keeper, result


def step(keeper, vault_id, rnd, now, **overrides):
    kwargs = dict(stress_fired=False, breaker_active=False, now=now,
                  rate_bps=RATE)
    kwargs.update(overrides)
    return keeper.step(vault_id, rnd, **kwargs)


def flagged_due(keeper, at=NOW + 3 * DAY):
    result = step(keeper, "vault-1", signed_at(at, TRIGGER), at)
    assert result.action == autoroll.ACTION_DUE_FLAGGED, result
    return result


class ComposedTest(unittest.TestCase):
    def test_lifecycle_mint_watch_roll_redeem_exact(self):
        keeper, minted = minted_watched()
        coll = lifecycle.collateral_sats(BASE, MINT_CENTS)
        mint_fee = minted.engine_entry["mint_fee_sats"]
        self.assertEqual(keeper.fund_sats("USD"), mint_fee // 2)
        self.assertEqual(keeper.payable_sats("vault-1"), 0)

        # A check step flags due and accrues nothing: the
        # recorded rate is unused until a roll reaches booking.
        flagged_due(keeper)
        self.assertTrue(keeper.is_due("vault-1"))
        self.assertEqual(keeper.payable_sats("vault-1"), 0)
        self.assertEqual(keeper.stability("vault-1")["checkpoint"],
                         NOW)
        self.assertEqual(
            [e["kind"] for e in keeper.insurance_journal],
            ["mint_fee"])

        # The due step auto-rolls through the insurance keeper:
        # stability accrues mint->roll (4 days at the explicit
        # rate) and the whole payable carries to the successor.
        roll_at = NOW + 4 * DAY
        rolled = step(keeper, "vault-1",
                      signed_at(roll_at, TRIGGER), roll_at)
        self.assertEqual(rolled.action, autoroll.ACTION_ROLLED)
        self.assertEqual(rolled.watched_vault_id, "vault-1#r1")
        self.assertFalse(rolled.due)
        carried = stability(coll, RATE, 4 * DAY)
        self.assertGreater(carried, 0)
        self.assertEqual(keeper.payable_sats("vault-1"), 0)
        self.assertEqual(keeper.payable_sats("vault-1#r1"), carried)
        self.assertEqual(
            keeper.stability("vault-1#r1")["checkpoint"], roll_at)
        # Protocol roll fee (DECISIONS.md section 5) routed
        # through the composed auto-roll: 1 bp of successor
        # collateral, floor-50% fund / remainder keeper;
        # supply is unchanged.
        roll_fee = (lifecycle.collateral_sats(TRIGGER, MINT_CENTS)
                    // 10_000)
        self.assertGreater(roll_fee, 0)
        self.assertEqual(keeper.fund_sats("USD"),
                         mint_fee // 2 + roll_fee // 2)
        self.assertEqual(
            keeper.balances("USD")["keeper_claimable_sats"],
            roll_fee - roll_fee // 2)
        self.assertEqual(keeper.engine.supply_cents("USD"),
                         MINT_CENTS)
        self.assertEqual(
            [e["kind"] for e in keeper.insurance_journal],
            ["mint_fee", "accrual", "roll_carry"])
        self.assertEqual(keeper.journal[-1]["kind"], "step")
        self.assertEqual(
            keeper.journal[-1]["payable_carried_sats"], carried)
        self.assertEqual(keeper.journal[-1]["rate_bps"], RATE)

        # Redeeming the successor accrues on its new collateral
        # for 7 more days and settles carried + new together.
        redeem_at = roll_at + 7 * DAY
        new_coll = lifecycle.collateral_sats(TRIGGER, MINT_CENTS)
        payable = carried + stability(new_coll, RATE, 7 * DAY) + 1  # sub-sat remainder carried
        redeemed = keeper.redeem(
            "vault-1#r1", signed_at(redeem_at, TRIGGER),
            stress_fired=False, breaker_active=False,
            now=redeem_at, rate_bps=RATE)
        self.assertTrue(redeemed.applied, redeemed.failures)
        entry = redeemed.entry
        self.assertEqual(entry["payable_before_sats"], payable)
        self.assertEqual(entry["stability_paid_sats"], payable)
        self.assertEqual(entry["fund_from_stability_sats"],
                         payable // 5)  # floor 20%
        self.assertEqual(entry["hp_claimable_sats"],
                         payable - payable // 5)
        self.assertEqual(entry["stability_unpaid_sats"], 0)
        redeem_fee = redeemed.engine_entry["redeem_fee_sats"]
        self.assertEqual(
            keeper.fund_sats("USD"),
            mint_fee // 2 + roll_fee // 2
            + redeem_fee // 2 + payable // 5)
        self.assertEqual(keeper.hp_claimable_sats("USD"),
                         payable - payable // 5)
        self.assertEqual(keeper.engine.supply_cents("USD"), 0)

        # Every subsystem reloads, on one shared engine.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertIs(loaded.engine, loaded._insurance.engine)
        self.assertIs(loaded.engine, loaded._autoroll.engine)
        self.assertEqual(loaded.fund_sats("USD"),
                         keeper.fund_sats("USD"))

    def test_booking_refusal_accrual_stands_flag_due_retry(self):
        keeper, minted = minted_watched()
        coll = minted.engine_entry["collateral_sats_per_side"]
        flagged_due(keeper)
        refuse_at = NOW + 4 * DAY
        refused = step(keeper, "vault-1",
                       signed_at(refuse_at, TRIGGER), refuse_at,
                       breaker_active=True)
        self.assertEqual(refused.action,
                         autoroll.ACTION_ROLL_REFUSED)
        self.assertTrue(refused.due)
        self.assertTrue(keeper.is_due("vault-1"))
        # The accrual to the refusal stands, nothing carried,
        # no successor exists.
        accrued = stability(coll, RATE, 4 * DAY)
        self.assertEqual(keeper.payable_sats("vault-1"), accrued)
        self.assertEqual(keeper.stability("vault-1")["checkpoint"],
                         refuse_at)
        self.assertIsNone(keeper.stability("vault-1#r1"))
        self.assertIsNone(keeper.engine.vault("vault-1#r1"))
        self.assertIsNone(
            keeper.journal[-1]["payable_carried_sats"])

        # Retry on the stress tier a day later: only the extra
        # day accrues, and the total carries exactly.
        roll_at = refuse_at + DAY
        rolled = step(
            keeper, "vault-1",
            signed_at(roll_at, TRIGGER, tier="stress"), roll_at,
            breaker_active=True)
        self.assertEqual(rolled.action, autoroll.ACTION_ROLLED)
        self.assertEqual(
            keeper.payable_sats("vault-1#r1"),
            stability(coll, RATE, 5 * DAY))
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.payable_sats("vault-1#r1"),
                         keeper.payable_sats("vault-1#r1"))

    def test_prechecks_accrue_book_and_journal_nothing(self):
        keeper, _ = minted_watched()
        flagged_due(keeper)
        journals_before = (keeper.journal, keeper.insurance_journal,
                           keeper.autoroll_journal)
        booking_before = len(keeper.engine.booking_ledger)
        # Bad rate: caller error before anything.
        with self.assertRaises(composed.ComposedError):
            step(keeper, "vault-1",
                 signed_at(NOW + 4 * DAY, TRIGGER), NOW + 4 * DAY,
                 rate_bps=900)
        # Now before the accrual checkpoint: the insurance
        # pre-check raises inside the roll hook, so the
        # auto-roll keeper journals nothing either.
        with self.assertRaises(composed.ComposedError):
            step(keeper, "vault-1",
                 signed(TRIGGER, twap_end=NOW - 60), NOW - 1)
        self.assertEqual(
            (keeper.journal, keeper.insurance_journal,
             keeper.autoroll_journal), journals_before)
        self.assertEqual(len(keeper.engine.booking_ledger),
                         booking_before)
        self.assertTrue(keeper.is_due("vault-1"))
        self.assertEqual(keeper.payable_sats("vault-1"), 0)

        # Out of CET range: recorded as blocked, still due, no
        # accrual and the round is not burned.
        blocked_at = NOW + 4 * DAY
        blocked = step(keeper, "vault-1",
                       signed_at(blocked_at, 40_000 * USD),
                       blocked_at)
        self.assertEqual(blocked.action,
                         autoroll.ACTION_BLOCKED_OUT_OF_RANGE)
        self.assertTrue(blocked.due)
        self.assertEqual(keeper.payable_sats("vault-1"), 0)
        self.assertEqual(keeper.stability("vault-1")["checkpoint"],
                         NOW)
        self.assertEqual(len(keeper.engine.booking_ledger),
                         booking_before)
        # An in-range round then rolls, accruing mint->roll.
        rolled = step(keeper, "vault-1",
                      signed_at(blocked_at, TRIGGER, offset=120),
                      blocked_at)
        self.assertEqual(rolled.action, autoroll.ACTION_ROLLED)
        coll = lifecycle.collateral_sats(BASE, MINT_CENTS)
        self.assertEqual(keeper.payable_sats("vault-1#r1"),
                         stability(coll, RATE, 4 * DAY))

    def test_reload_mid_lifecycle_and_work_continues(self):
        keeper, _ = minted_watched()
        flagged_due(keeper)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertTrue(loaded.is_due("vault-1"))
        roll_at = NOW + 4 * DAY
        rolled = step(loaded, "vault-1",
                      signed_at(roll_at, TRIGGER), roll_at)
        self.assertEqual(rolled.action, autoroll.ACTION_ROLLED)
        coll = lifecycle.collateral_sats(BASE, MINT_CENTS)
        self.assertEqual(loaded.payable_sats("vault-1#r1"),
                         stability(coll, RATE, 4 * DAY))
        redeemed = loaded.redeem(
            "vault-1#r1", signed_at(roll_at + DAY, TRIGGER),
            stress_fired=False, breaker_active=False,
            now=roll_at + DAY, rate_bps=RATE)
        self.assertTrue(redeemed.applied, redeemed.failures)
        reloaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(loaded.to_dict()))
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def exercised(self):
        keeper, _ = minted_watched()
        flagged_due(keeper)
        roll_at = NOW + 4 * DAY
        rolled = step(keeper, "vault-1",
                      signed_at(roll_at, TRIGGER), roll_at)
        assert rolled.action == autoroll.ACTION_ROLLED
        redeemed = keeper.redeem(
            "vault-1#r1", signed_at(roll_at + DAY, TRIGGER),
            stress_fired=False, breaker_active=False,
            now=roll_at + DAY, rate_bps=RATE)
        assert redeemed.applied, redeemed.failures
        return keeper

    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    def test_forgery_fails_load_even_rechained(self):
        keeper = self.exercised()
        # Composed journal: mint, watch, step (flagged),
        # step (rolled), redeem.
        self.assertEqual([e["kind"] for e in keeper.journal],
                         ["mint", "watch", "step", "step",
                          "redeem"])
        for index, field, value in (
                (3, "payable_carried_sats",
                 keeper.journal[3]["payable_carried_sats"] + 1),
                (3, "rate_bps", 800),
                (3, "due_after", True),
                (3, "action", "roll_refused"),
                (4, "stability_paid_sats",
                 keeper.journal[4]["stability_paid_sats"] + 1),
                (0, "applied", False)):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=f"composed {index} {field}"):
                composed.ComposedKeeper.from_dict(data)
        # Insurance journal: mint_fee, accrual, roll_carry,
        # accrual, redeem. A forged carry fails in the
        # insurance loader itself.
        data = copy.deepcopy(keeper.to_dict())
        data["insurance"]["journal"][2]["payable_carried_sats"] += 1
        self.rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # A consistently re-rated accrual (rate, amount,
        # payable and carry all forged to agree with each
        # other) still fails: it disagrees with the composed
        # step's recorded explicit rate.
        data = copy.deepcopy(keeper.to_dict())
        accrual = data["insurance"]["journal"][1]
        coll = accrual["collateral_sats_per_side"]
        forged = stability(coll, 800, accrual["elapsed_seconds"])
        accrual["rate_bps"] = 800
        accrual["amount_sats"] = forged
        accrual["payable_after_sats"] = forged
        data["insurance"]["journal"][2][
            "payable_carried_sats"] = forged
        # Keep the redeem settlement consistent too.
        redeem = data["insurance"]["journal"][4]
        delta = forged - keeper.journal[3]["payable_carried_sats"]
        redeem["payable_before_sats"] += delta
        redeem["stability_paid_sats"] += delta
        redeem["fund_from_stability_sats"] = \
            redeem["stability_paid_sats"] // 5
        redeem["hp_claimable_sats"] = \
            redeem["stability_paid_sats"] \
            - redeem["fund_from_stability_sats"]
        redeem["user_net_after_stability_sats"] -= delta
        redeem["fund_balance_after"] += \
            redeem["fund_from_stability_sats"] \
            - keeper.insurance_journal[4][
                "fund_from_stability_sats"]
        redeem["hp_claimable_balance_after"] += \
            redeem["hp_claimable_sats"] \
            - keeper.insurance_journal[4]["hp_claimable_sats"]
        self.rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Auto-roll journal: watch, step, step. A forged
        # top-up fails in the auto-roll loader.
        data = copy.deepcopy(keeper.to_dict())
        data["autoroll"]["journal"][2]["hp_top_up_sats"] += 1
        self.rechain(data["autoroll"]["journal"], autoroll)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Dropping a composed entry breaks the tiling.
        data = copy.deepcopy(keeper.to_dict())
        del data["journal"][1]
        for seq, entry in enumerate(data["journal"]):
            entry["seq"] = seq
        self.rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_bypass_transitions_fail_load(self):
        # Mint bypassing the composition: fee never routed.
        keeper = make_keeper()
        open_vault(keeper)
        bypassed = keeper.engine.mint(
            "vault-1", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(bypassed.applied)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
        # Roll-check bypassing the composition: its booking is
        # referenced by no composed entry.
        keeper, _ = minted_watched()
        checked = keeper.engine.roll_check(
            "vault-1", signed(twap_end=NOW - 60),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertTrue(checked.applied)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))

    def test_manual_roll_unwatched_and_watched_refused(self):
        keeper = make_keeper()
        open_vault(keeper)
        self.assertTrue(mint(keeper).applied)
        rolled = keeper.roll(
            "vault-1", "vault-2",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"),
            stress_fired=False, breaker_active=False, now=MATURITY)
        self.assertTrue(rolled.applied, rolled.failures)
        self.assertGreater(keeper.payable_sats("vault-2"), 0)
        # Once watched, a manual roll is refused and journals
        # nothing; step is the roll path.
        keeper.watch("vault-2")
        journals_before = (keeper.journal, keeper.insurance_journal)
        with self.assertRaises(composed.ComposedError):
            keeper.roll(
                "vault-2", "vault-3",
                signed(twap_end=MATURITY, now=MATURITY,
                       ecb_date="2026-12-17"),
                stress_fired=False, breaker_active=False,
                now=MATURITY)
        self.assertEqual(
            (keeper.journal, keeper.insurance_journal),
            journals_before)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_construction_and_watch_guards(self):
        # An engine with a prior mint cannot be composed.
        eng = engine.Engine()
        plain = insurance.InsuranceKeeper(eng)
        open_vault(plain)
        self.assertTrue(mint(plain).applied)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper(eng)
        # Watching an unminted (untracked) vault refuses and
        # journals nothing; duplicate watch likewise.
        keeper = make_keeper()
        open_vault(keeper)
        with self.assertRaises(composed.ComposedError):
            keeper.watch("vault-1")
        self.assertEqual(keeper.journal, [])
        self.assertTrue(mint(keeper).applied)
        keeper.watch("vault-1")
        with self.assertRaises(composed.ComposedError):
            keeper.watch("vault-1")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper("not an engine")

    def test_eur_maturity_roll_currency_isolation(self):
        keeper = make_keeper()
        open_vault(keeper, "usd-1", "USD")
        open_vault(keeper, "eur-1", "EUR")
        self.assertTrue(mint(keeper, "usd-1").applied)
        eur_minted = mint(keeper, "eur-1", twap_end=NOW - 360)
        self.assertTrue(eur_minted.applied, eur_minted.failures)
        keeper.watch("eur-1")
        usd_fund = keeper.fund_sats("USD")
        flagged = step(
            keeper, "eur-1",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"), MATURITY)
        self.assertEqual(flagged.action,
                         autoroll.ACTION_DUE_FLAGGED)
        self.assertEqual(flagged.entry["due_reason"], "maturity")
        rolled = step(
            keeper, "eur-1",
            signed(twap_end=MATURITY, now=MATURITY + 60,
                   ecb_date="2026-12-17"), MATURITY + 60)
        self.assertEqual(rolled.action, autoroll.ACTION_ROLLED)
        coll = eur_minted.engine_entry["collateral_sats_per_side"]
        self.assertEqual(
            keeper.payable_sats("eur-1#r1"),
            stability(coll, RATE,
                      lifecycle.MATURITY_SECONDS + 60))
        self.assertEqual(keeper.fund_sats("USD"), usd_fund)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_non_composed_keepers_unchanged(self):
        # Plain auto-roll still rolls through the engine alone
        # and reloads without any roll hook.
        eng = engine.Engine()
        eng.open_vault("vault-1", currency="USD",
                       mint_cents=MINT_CENTS, user_pubkey=USER_KEY,
                       hp_pubkey=HP_KEY,
                       oracle_set_id=ORACLE_SET_ID,
                       tier_pubkeys=TIER_PUBKEYS)
        minted = eng.mint("vault-1", signed(twap_end=NOW - 300),
                          stress_fired=False, breaker_active=False,
                          now=NOW)
        self.assertTrue(minted.applied)
        plain_roll = autoroll.AutoRollKeeper(eng)
        plain_roll.watch("vault-1")
        flagged = plain_roll.step(
            "vault-1", signed(TRIGGER, twap_end=NOW - 60),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertEqual(flagged.action,
                         autoroll.ACTION_DUE_FLAGGED)
        rolled = plain_roll.step(
            "vault-1", signed(TRIGGER, twap_end=NOW - 120),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertEqual(rolled.action, autoroll.ACTION_ROLLED)
        loaded = autoroll.AutoRollKeeper.from_dict(
            copy.deepcopy(plain_roll.to_dict()))
        self.assertEqual(loaded.to_dict(), plain_roll.to_dict())
        # Plain insurance still rolls manually and reloads.
        plain_insurance = insurance.InsuranceKeeper(engine.Engine())
        open_vault(plain_insurance)
        self.assertTrue(mint(plain_insurance).applied)
        manual = plain_insurance.roll(
            "vault-1", "vault-2",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"),
            stress_fired=False, breaker_active=False, now=MATURITY)
        self.assertTrue(manual.applied, manual.failures)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(plain_insurance.to_dict()))
        self.assertEqual(loaded.to_dict(),
                         plain_insurance.to_dict())


class ComposedUnwatchTest(unittest.TestCase):
    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    def test_unwatch_then_manual_roll_allowed(self):
        keeper, _ = minted_watched()
        # While watched, a manual roll is refused and
        # records nothing.
        journals_before = (keeper.journal,
                           keeper.insurance_journal,
                           keeper.autoroll_journal)
        with self.assertRaises(composed.ComposedError):
            keeper.roll(
                "vault-1", "vault-2",
                signed(twap_end=MATURITY, now=MATURITY,
                       ecb_date="2026-12-17"),
                stress_fired=False, breaker_active=False,
                now=MATURITY)
        self.assertEqual(
            (keeper.journal, keeper.insurance_journal,
             keeper.autoroll_journal), journals_before)
        entry = keeper.unwatch("vault-1")
        self.assertEqual(entry["kind"], "unwatch")
        self.assertEqual(entry["vault_status"], "open")
        self.assertFalse(entry["due_before"])
        self.assertEqual(keeper.watched(), {})
        composed_entry = keeper.journal[-1]
        self.assertEqual(composed_entry["kind"], "unwatch")
        self.assertEqual(composed_entry["vault_id"], "vault-1")
        self.assertEqual(composed_entry["root_id"], "vault-1")
        self.assertEqual(composed_entry["generation"], 0)
        self.assertFalse(composed_entry["due_before"])
        self.assertEqual(composed_entry["vault_status"], "open")
        # The unwatch claims exactly one auto-roll entry and
        # no insurance entry.
        self.assertEqual(
            composed_entry["autoroll_len_after"]
            - composed_entry["autoroll_len_before"], 1)
        self.assertEqual(
            composed_entry["insurance_len_after"],
            composed_entry["insurance_len_before"])
        # Now the manual roll is allowed and carries the
        # payable exactly as an unwatched roll does.
        rolled = keeper.roll(
            "vault-1", "vault-2",
            signed(twap_end=MATURITY, now=MATURITY,
                   ecb_date="2026-12-17"),
            stress_fired=False, breaker_active=False, now=MATURITY,
            rate_bps=RATE)
        self.assertTrue(rolled.applied, rolled.failures)
        coll = lifecycle.collateral_sats(BASE, MINT_CENTS)
        self.assertEqual(
            keeper.payable_sats("vault-2"),
            stability(coll, RATE, lifecycle.MATURITY_SECONDS))
        self.assertEqual(keeper.engine.supply_cents("USD"),
                         MINT_CENTS)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.watched(), {})

    def test_unwatch_refusals_record_nothing(self):
        keeper, _ = minted_watched()
        journals_before = (keeper.journal,
                           keeper.insurance_journal,
                           keeper.autoroll_journal)
        for bad in ("no-such-vault", None, 42):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad)):
                keeper.unwatch(bad)
        self.assertEqual(
            (keeper.journal, keeper.insurance_journal,
             keeper.autoroll_journal), journals_before)
        self.assertIn("vault-1", keeper.watched())
        keeper.unwatch("vault-1")
        journals_before = (keeper.journal,
                           keeper.autoroll_journal)
        with self.assertRaises(composed.ComposedError):
            keeper.unwatch("vault-1")  # already unwatched
        self.assertEqual(
            (keeper.journal, keeper.autoroll_journal),
            journals_before)

    def test_redeem_watched_then_unwatch_cleanup(self):
        keeper, _ = minted_watched()
        redeem_at = NOW + DAY
        redeemed = keeper.redeem(
            "vault-1", signed_at(redeem_at),
            stress_fired=False, breaker_active=False,
            now=redeem_at, rate_bps=RATE)
        self.assertTrue(redeemed.applied, redeemed.failures)
        # The stranded watch cannot step; unwatch cleans it
        # up even though the vault is settled and no longer
        # tracked open.
        with self.assertRaises(composed.ComposedError):
            step(keeper, "vault-1", signed_at(redeem_at + DAY),
                 redeem_at + DAY)
        entry = keeper.unwatch("vault-1")
        self.assertEqual(entry["vault_status"], "settled")
        self.assertEqual(keeper.journal[-1]["vault_status"],
                         "settled")
        self.assertEqual(keeper.watched(), {})
        with self.assertRaises(composed.ComposedError):
            keeper.watch("vault-1")  # settled stays unwatched
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.watched(), {})

    def test_unwatch_due_discards_flag_rewatch_fresh(self):
        keeper, _ = minted_watched()
        flagged_due(keeper)
        entry = keeper.unwatch("vault-1")
        self.assertTrue(entry["due_before"])
        self.assertTrue(keeper.journal[-1]["due_before"])
        # No auto-roll happened and no successor exists.
        self.assertEqual(keeper.engine.vault("vault-1")["status"],
                         "open")
        self.assertIsNone(keeper.engine.vault("vault-1#r1"))
        self.assertEqual(keeper.payable_sats("vault-1"), 0)
        # Re-watching starts fresh at generation 0, not due,
        # and stepping flags due again from the check round.
        keeper.watch("vault-1")
        self.assertFalse(keeper.is_due("vault-1"))
        at = NOW + 4 * DAY
        flagged = step(keeper, "vault-1",
                       signed_at(at, TRIGGER), at)
        self.assertEqual(flagged.action,
                         autoroll.ACTION_DUE_FLAGGED)
        self.assertEqual(flagged.generation, 0)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertTrue(loaded.is_due("vault-1"))

    def test_forged_and_bypass_unwatch_fail_load(self):
        keeper, _ = minted_watched()
        flagged_due(keeper)
        keeper.unwatch("vault-1")
        # Composed journal: mint, watch, step, unwatch.
        self.assertEqual([e["kind"] for e in keeper.journal],
                         ["mint", "watch", "step", "unwatch"])
        for field, value in (("vault_id", "vault-9"),
                             ("root_id", "vault-9"),
                             ("generation", 1),
                             ("due_before", False),
                             ("vault_status", "settled")):
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][3][field] = value
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=f"composed {field}"):
                composed.ComposedKeeper.from_dict(data)
        # Forging the auto-roll unwatch entry itself fails
        # in the auto-roll loader, hashes recomputed.
        data = copy.deepcopy(keeper.to_dict())
        self.assertEqual(data["autoroll"]["journal"][-1]["kind"],
                         "unwatch")
        data["autoroll"]["journal"][-1]["due_before"] = False
        self.rechain(data["autoroll"]["journal"], autoroll)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Unwatching through a retained auto-roll reference,
        # bypassing the composition, breaks the tiling.
        keeper, _ = minted_watched()
        keeper._autoroll.unwatch("vault-1")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))


class ComposedUnallocatedInsuranceClaimTest(unittest.TestCase):
    """claim_unallocated_insurance journaled by slice like
    draw/draw_in_kind (composed.py; insurance.py header)."""

    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    @staticmethod
    def minted_keeper():
        keeper = make_keeper()
        open_vault(keeper)
        result = mint(keeper)
        assert result.applied, result.failures
        return keeper

    def test_claim_journaled_by_slice_and_replays(self):
        keeper = self.minted_keeper()
        # One mint: unallocated credited 56, insurance slice
        # 12 claimable, outstanding split sums to the balance.
        self.assertEqual(
            keeper.unallocated_insurance_claimable_sats("USD"),
            12)
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 44, "insurance": 12,
                          "protocol": 0})
        # A journal with no claim entry (the shape before
        # this slice) loads unchanged.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.unallocated_insurance_claimable_sats("USD"),
            12)
        fund_before = keeper.fund_sats("USD")
        entry = keeper.claim_unallocated_insurance("USD")
        self.assertEqual(entry["kind"],
                         "unallocated_insurance_claim")
        self.assertEqual(entry["amount_sats"], 12)
        composed_entry = keeper.journal[-1]
        self.assertEqual(composed_entry["kind"],
                         "claim_unallocated_insurance")
        self.assertEqual(composed_entry["currency"], "USD")
        self.assertEqual(composed_entry["amount_sats"], 12)
        self.assertEqual(
            composed_entry["unallocated_balance_after"], 44)
        self.assertEqual(composed_entry["fund_balance_after"],
                         fund_before + 12)
        self.assertEqual(
            composed_entry["insurance_len_after"]
            - composed_entry["insurance_len_before"], 1)
        self.assertEqual(
            composed_entry["autoroll_len_after"],
            composed_entry["autoroll_len_before"])
        self.assertEqual(keeper.unallocated_sats("USD"), 44)
        self.assertEqual(keeper.fund_sats("USD"),
                         fund_before + 12)
        self.assertEqual(
            keeper.unallocated_insurance_claimable_sats("USD"),
            0)
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 44, "insurance": 0,
                          "protocol": 0})
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.fund_sats("USD"),
                         fund_before + 12)
        # Refusals -- second claim, zero-claimable currency,
        # unknown currency -- mutate and record nothing.
        before = keeper.to_dict()
        for currency in ("USD", "EUR", "GBP", None, 123):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.claim_unallocated_insurance(currency)
            self.assertEqual(keeper.to_dict(), before)
        for currency in ("GBP", None, 123):
            with self.assertRaises(composed.ComposedError):
                keeper.unallocated_insurance_claimable_sats(
                    currency)
            with self.assertRaises(composed.ComposedError):
                keeper.keeper_claimable_sats(currency)

    def test_keeper_claimable_accessor_parity(self):
        # The composed keeper mirrors insurance.py's
        # keeper_claimable_sats (roll-fee remainder), nonzero
        # after a composed auto-roll charges the roll fee.
        keeper, _ = minted_watched()
        self.assertEqual(keeper.keeper_claimable_sats("USD"), 0)
        flagged_due(keeper)
        roll_at = NOW + 4 * DAY
        rolled = step(keeper, "vault-1",
                      signed_at(roll_at, TRIGGER), roll_at)
        self.assertEqual(rolled.action, autoroll.ACTION_ROLLED)
        roll_fee = (lifecycle.collateral_sats(TRIGGER,
                                              MINT_CENTS)
                    // 10_000)
        self.assertGreater(roll_fee, 0)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         roll_fee - roll_fee // 2)
        self.assertEqual(
            keeper.keeper_claimable_sats("USD"),
            keeper.balances("USD")["keeper_claimable_sats"])
        self.assertEqual(keeper.keeper_claimable_sats("EUR"), 0)

    def test_bypass_claim_fails_load(self):
        keeper = self.minted_keeper()
        # Claim directly on the insurance object, bypassing
        # the composed journal slice: the slice tiling no
        # longer accounts for the insurance entry.
        keeper._insurance.claim_unallocated_insurance("USD")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))

    def test_forged_claim_fails_load_even_rechained(self):
        keeper = self.minted_keeper()
        keeper.claim_unallocated_insurance("USD")
        # Forged composed amount/balances, hashes recomputed:
        # they no longer match the insurance slice.
        for field in ("amount_sats",
                      "unallocated_balance_after",
                      "fund_balance_after", "currency"):
            data = copy.deepcopy(keeper.to_dict())
            entry = next(
                e for e in data["journal"]
                if e["kind"] == "claim_unallocated_insurance")
            entry[field] = "EUR" if field == "currency" \
                else entry[field] + 1
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Forged insurance claim amount with consistent
        # balances and hashes recomputed: replay recomputes
        # the claimable slice and refuses it.
        data = copy.deepcopy(keeper.to_dict())
        claim = next(
            e for e in data["insurance"]["journal"]
            if e["kind"] == "unallocated_insurance_claim")
        claim["amount_sats"] += 1
        claim["insurance_allocation_sats"] += 1
        claim["unallocated_balance_after"] -= 1
        claim["fund_balance_after"] += 1
        self.rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)



class ComposedKeeperFeeClaimTest(unittest.TestCase):
    """claim_keeper_fees journaled by slice like
    claim_unallocated_insurance (composed.py; insurance.py
    header)."""

    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    @staticmethod
    def rolled_keeper():
        keeper, _ = minted_watched()
        flagged_due(keeper)
        roll_at = NOW + 4 * DAY
        rolled = step(keeper, "vault-1",
                      signed_at(roll_at, TRIGGER), roll_at)
        assert rolled.action == autoroll.ACTION_ROLLED, rolled
        return keeper

    def test_claim_journaled_by_slice_and_replays(self):
        keeper = self.rolled_keeper()
        roll_fee = (lifecycle.collateral_sats(TRIGGER,
                                              MINT_CENTS)
                    // 10_000)
        share = roll_fee - roll_fee // 2
        self.assertGreater(share, 0)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         share)
        self.assertEqual(keeper.keeper_paid_sats("USD"), 0)
        # A journal with no claim entry (the shape before
        # this slice) loads unchanged.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.keeper_claimable_sats("USD"),
                         share)
        entry = keeper.claim_keeper_fees("USD")
        self.assertEqual(entry["kind"], "keeper_fee_claim")
        self.assertEqual(entry["amount_sats"], share)
        composed_entry = keeper.journal[-1]
        self.assertEqual(composed_entry["kind"],
                         "claim_keeper_fees")
        self.assertEqual(composed_entry["currency"], "USD")
        self.assertEqual(composed_entry["amount_sats"], share)
        self.assertEqual(
            composed_entry["keeper_claimable_balance_after"], 0)
        self.assertEqual(composed_entry["keeper_paid_after"],
                         share)
        self.assertEqual(
            composed_entry["insurance_len_after"]
            - composed_entry["insurance_len_before"], 1)
        self.assertEqual(
            composed_entry["autoroll_len_after"],
            composed_entry["autoroll_len_before"])
        self.assertEqual(keeper.keeper_claimable_sats("USD"), 0)
        self.assertEqual(keeper.keeper_paid_sats("USD"), share)
        self.assertEqual(
            keeper.keeper_paid_sats("USD"),
            keeper.balances("USD")["keeper_paid_sats"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.keeper_paid_sats("USD"), share)
        # Refusals -- second claim, zero-claimable currency,
        # unknown/malformed currency -- mutate and record
        # nothing.
        before = keeper.to_dict()
        for currency in ("USD", "EUR", "GBP", None, 123, True):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.claim_keeper_fees(currency)
            self.assertEqual(keeper.to_dict(), before)
        for currency in ("GBP", None, 123):
            with self.assertRaises(composed.ComposedError):
                keeper.keeper_paid_sats(currency)

    def test_bypass_claim_fails_load(self):
        keeper = self.rolled_keeper()
        # Claim directly on the insurance object, bypassing
        # the composed journal slice: the slice tiling no
        # longer accounts for the insurance entry.
        keeper._insurance.claim_keeper_fees("USD")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))

    def test_forged_claim_fails_load_even_rechained(self):
        keeper = self.rolled_keeper()
        keeper.claim_keeper_fees("USD")
        # Forged composed amount/balances, hashes
        # recomputed: they no longer match the insurance
        # slice.
        for field in ("amount_sats",
                      "keeper_claimable_balance_after",
                      "keeper_paid_after", "currency"):
            data = copy.deepcopy(keeper.to_dict())
            entry = next(
                e for e in data["journal"]
                if e["kind"] == "claim_keeper_fees")
            entry[field] = "EUR" if field == "currency" \
                else entry[field] + 1
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Forged insurance claim amount with consistent
        # paid balance and hashes recomputed: replay
        # recomputes the claimable remainder and refuses.
        data = copy.deepcopy(keeper.to_dict())
        claim = next(
            e for e in data["insurance"]["journal"]
            if e["kind"] == "keeper_fee_claim")
        claim["amount_sats"] += 1
        claim["keeper_paid_after"] += 1
        self.rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)



class ComposedHpFeeClaimTest(unittest.TestCase):
    """claim_hp_fees journaled by slice like
    claim_keeper_fees (composed.py; insurance.py header)."""

    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    @staticmethod
    def settled_keeper():
        keeper, _ = minted_watched()
        redeem_at = NOW + 30 * DAY
        redeemed = keeper.redeem(
            "vault-1", signed_at(redeem_at),
            stress_fired=False, breaker_active=False,
            now=redeem_at)
        assert redeemed.applied, redeemed.failures
        return keeper, redeemed

    def test_claim_journaled_by_slice_and_replays(self):
        keeper, redeemed = self.settled_keeper()
        share = redeemed.entry["hp_claimable_sats"]
        self.assertGreater(share, 0)
        self.assertEqual(keeper.hp_claimable_sats("USD"),
                         share)
        self.assertEqual(keeper.hp_paid_sats("USD"), 0)
        # A journal with no claim entry (the shape before
        # this slice) loads unchanged.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.hp_claimable_sats("USD"),
                         share)
        entry = keeper.claim_hp_fees("USD")
        self.assertEqual(entry["kind"], "hp_fee_claim")
        self.assertEqual(entry["amount_sats"], share)
        composed_entry = keeper.journal[-1]
        self.assertEqual(composed_entry["kind"],
                         "claim_hp_fees")
        self.assertEqual(composed_entry["currency"], "USD")
        self.assertEqual(composed_entry["amount_sats"], share)
        self.assertEqual(
            composed_entry["hp_claimable_balance_after"], 0)
        self.assertEqual(composed_entry["hp_paid_after"],
                         share)
        self.assertEqual(
            composed_entry["insurance_len_after"]
            - composed_entry["insurance_len_before"], 1)
        self.assertEqual(
            composed_entry["autoroll_len_after"],
            composed_entry["autoroll_len_before"])
        self.assertEqual(keeper.hp_claimable_sats("USD"), 0)
        self.assertEqual(keeper.hp_paid_sats("USD"), share)
        self.assertEqual(
            keeper.hp_paid_sats("USD"),
            keeper.balances("USD")["hp_paid_sats"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.hp_paid_sats("USD"), share)
        # Refusals -- second claim, zero-claimable currency,
        # unknown/malformed currency -- mutate and record
        # nothing.
        before = keeper.to_dict()
        for currency in ("USD", "EUR", "GBP", None, 123, True):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.claim_hp_fees(currency)
            self.assertEqual(keeper.to_dict(), before)
        for currency in ("GBP", None, 123):
            with self.assertRaises(composed.ComposedError):
                keeper.hp_paid_sats(currency)

    def test_bypass_claim_fails_load(self):
        keeper, _ = self.settled_keeper()
        # Claim directly on the insurance object, bypassing
        # the composed journal slice: the slice tiling no
        # longer accounts for the insurance entry.
        keeper._insurance.claim_hp_fees("USD")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))

    def test_forged_claim_fails_load_even_rechained(self):
        keeper, _ = self.settled_keeper()
        keeper.claim_hp_fees("USD")
        # Forged composed amount/balances, hashes
        # recomputed: they no longer match the insurance
        # slice.
        for field in ("amount_sats",
                      "hp_claimable_balance_after",
                      "hp_paid_after", "currency"):
            data = copy.deepcopy(keeper.to_dict())
            entry = next(
                e for e in data["journal"]
                if e["kind"] == "claim_hp_fees")
            entry[field] = "EUR" if field == "currency" \
                else entry[field] + 1
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Forged insurance claim amount with consistent
        # paid balance and hashes recomputed: replay
        # recomputes the claimable remainder and refuses.
        data = copy.deepcopy(keeper.to_dict())
        claim = next(
            e for e in data["insurance"]["journal"]
            if e["kind"] == "hp_fee_claim")
        claim["amount_sats"] += 1
        claim["hp_paid_after"] += 1
        self.rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)


class ComposedUnallocatedLpClaimTest(unittest.TestCase):
    """claim_unallocated_lp journaled by slice like
    claim_unallocated_insurance (composed.py; insurance.py
    header)."""

    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    @staticmethod
    def minted_keeper():
        keeper = make_keeper()
        open_vault(keeper)
        result = mint(keeper)
        assert result.applied, result.failures
        return keeper

    def test_claim_journaled_by_slice_and_replays(self):
        keeper = self.minted_keeper()
        # One mint: unallocated credited 56, LP slice 44
        # claimable, outstanding split sums to the balance.
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 44)
        self.assertEqual(keeper.unallocated_lp_paid_sats("USD"),
                         0)
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 44, "insurance": 12,
                          "protocol": 0})
        # A journal with no claim entry (the shape before
        # this slice) loads unchanged.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.unallocated_lp_claimable_sats("USD"), 44)
        entry = keeper.claim_unallocated_lp("USD")
        self.assertEqual(entry["kind"], "unallocated_lp_claim")
        self.assertEqual(entry["amount_sats"], 44)
        composed_entry = keeper.journal[-1]
        self.assertEqual(composed_entry["kind"],
                         "claim_unallocated_lp")
        self.assertEqual(composed_entry["currency"], "USD")
        self.assertEqual(composed_entry["amount_sats"], 44)
        self.assertEqual(
            composed_entry["unallocated_balance_after"], 12)
        self.assertEqual(composed_entry["lp_paid_after"], 44)
        self.assertEqual(
            composed_entry["insurance_len_after"]
            - composed_entry["insurance_len_before"], 1)
        self.assertEqual(
            composed_entry["autoroll_len_after"],
            composed_entry["autoroll_len_before"])
        self.assertEqual(keeper.unallocated_sats("USD"), 12)
        self.assertEqual(
            keeper.unallocated_lp_claimable_sats("USD"), 0)
        self.assertEqual(keeper.unallocated_lp_paid_sats("USD"),
                         44)
        self.assertEqual(
            keeper.unallocated_lp_paid_sats("USD"),
            keeper.balances("USD")["unallocated_lp_paid_sats"])
        self.assertEqual(keeper.unallocated_split_sats("USD"),
                         {"lp": 0, "insurance": 12,
                          "protocol": 0})
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.unallocated_lp_paid_sats("USD"),
                         44)
        # Refusals -- second claim, zero-claimable currency,
        # unknown/malformed currency -- mutate and record
        # nothing.
        before = keeper.to_dict()
        for currency in ("USD", "EUR", "GBP", None, 123, True):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.claim_unallocated_lp(currency)
            self.assertEqual(keeper.to_dict(), before)
        for currency in ("GBP", None, 123):
            with self.assertRaises(composed.ComposedError):
                keeper.unallocated_lp_claimable_sats(currency)
            with self.assertRaises(composed.ComposedError):
                keeper.unallocated_lp_paid_sats(currency)

    def test_bypass_claim_fails_load(self):
        keeper = self.minted_keeper()
        # Claim directly on the insurance object, bypassing
        # the composed journal slice: the slice tiling no
        # longer accounts for the insurance entry.
        keeper._insurance.claim_unallocated_lp("USD")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))

    def test_forged_claim_fails_load_even_rechained(self):
        keeper = self.minted_keeper()
        keeper.claim_unallocated_lp("USD")
        # Forged composed amount/balances, hashes recomputed:
        # they no longer match the insurance slice.
        for field in ("amount_sats",
                      "unallocated_balance_after",
                      "lp_paid_after", "currency"):
            data = copy.deepcopy(keeper.to_dict())
            entry = next(
                e for e in data["journal"]
                if e["kind"] == "claim_unallocated_lp")
            entry[field] = "EUR" if field == "currency" \
                else entry[field] + 1
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Forged insurance claim amount with consistent
        # allocation and balances and hashes recomputed:
        # replay recomputes the claimable slice and refuses.
        data = copy.deepcopy(keeper.to_dict())
        claim = next(
            e for e in data["insurance"]["journal"]
            if e["kind"] == "unallocated_lp_claim")
        claim["amount_sats"] += 1
        claim["lp_allocation_sats"] += 1
        claim["unallocated_balance_after"] -= 1
        claim["lp_paid_after"] += 1
        self.rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)


class ComposedInKindCoverageReportingTest(unittest.TestCase):
    """in_kind_coverage_bps / coverage_bps_including_in_kind
    mirrored via _report (composed.py; insurance.py
    header): hypothetical face-size reporting only,
    gating nothing; section 12 counts in-kind zero."""

    def test_mirror_returns_insurance_values(self):
        keeper = make_keeper()
        # Zero supply: both mirrors report None.
        self.assertIsNone(keeper.in_kind_coverage_bps("USD"))
        self.assertIsNone(
            keeper.coverage_bps_including_in_kind("USD", BASE))
        open_vault(keeper)
        result = mint(keeper)
        self.assertTrue(result.applied, result.failures)
        # Credit through the insurance object directly:
        # composed crediting happens only via the pool
        # insurance claim (test_composed_lp.py), and this
        # test exercises the reporting mirror, not a
        # transition, so no composed load is asserted on
        # this state.
        keeper._insurance.credit_in_kind("USD", 108)
        supply = keeper.engine.supply_cents("USD")
        fund_cents = (keeper.fund_sats("USD") * BASE
                      // lifecycle.SATS_PER_BTC)
        self.assertEqual(keeper.in_kind_coverage_bps("USD"),
                         108 * 10_000 // supply)
        self.assertEqual(
            keeper.in_kind_coverage_bps("USD"),
            keeper._insurance.in_kind_coverage_bps("USD"))
        self.assertEqual(
            keeper.coverage_bps_including_in_kind("USD", BASE),
            (fund_cents + 108) * 10_000 // supply)
        self.assertEqual(
            keeper.coverage_bps_including_in_kind("USD", BASE),
            keeper._insurance.coverage_bps_including_in_kind(
                "USD", BASE))
        # coverage_bps still excludes in-kind.
        self.assertEqual(keeper.coverage_bps("USD", BASE),
                         fund_cents * 10_000 // supply)
        self.assertGreater(
            keeper.coverage_bps_including_in_kind("USD", BASE),
            keeper.coverage_bps("USD", BASE))
        # Reporting mutates and journals nothing.
        before = keeper.to_dict()
        keeper.in_kind_coverage_bps("USD")
        keeper.coverage_bps_including_in_kind("USD", BASE)
        self.assertEqual(keeper.to_dict(), before)

    def test_bad_currency_and_price_raise_composed_error(self):
        keeper = make_keeper()
        open_vault(keeper)
        result = mint(keeper)
        self.assertTrue(result.applied, result.failures)
        before = keeper.to_dict()
        for currency in ("GBP", "usd", None, 123, True):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.in_kind_coverage_bps(currency)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.coverage_bps_including_in_kind(
                    currency, BASE)
        for bad_price in (0, -1, True, 1.5, "9000000", None):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad_price)):
                keeper.coverage_bps_including_in_kind(
                    "USD", bad_price)
        self.assertEqual(keeper.to_dict(), before)


class ComposedDecidedInKindCountingTest(unittest.TestCase):
    """Decided in-kind counting mirrored via _report
    (composed.py; DECISIONS.md section 12): in-kind
    counts zero, no conversion. Same hand-computed
    literals as test_insurance.py: minting 10,000 cents
    at BASE leaves 55 fund sats = 4 cents = 4 bps of
    supply, so 500 in-kind cents (500 bps face, 504 bps
    hypothetical sum) still do not meet the target."""

    def test_mirror_decided_figures(self):
        keeper = make_keeper()
        self.assertEqual(keeper.in_kind_counted_cents(
            "USD"), 0)
        self.assertIsNone(keeper.decided_coverage_bps(
            "USD", BASE))
        self.assertIsNone(keeper.coverage_target_met(
            "USD", BASE))
        self.assertIsNone(keeper.coverage_shortfall_bps(
            "USD", BASE))
        open_vault(keeper)
        result = mint(keeper)
        self.assertTrue(result.applied, result.failures)
        # Credit through the insurance object directly, as
        # in ComposedInKindCoverageReportingTest: this
        # exercises the reporting mirror, not a transition,
        # so no composed load is asserted on this state.
        keeper._insurance.credit_in_kind("USD", 500)
        self.assertEqual(
            keeper.coverage_bps_including_in_kind(
                "USD", BASE), 504)
        self.assertEqual(keeper.in_kind_counted_cents(
            "USD"), 0)
        self.assertEqual(keeper.decided_coverage_bps(
            "USD", BASE), 4)
        self.assertFalse(keeper.coverage_target_met(
            "USD", BASE))
        self.assertEqual(keeper.coverage_shortfall_bps(
            "USD", BASE), 496)
        for name in ("convert_in_kind",
                     "convert_in_kind_to_sats",
                     "redeem_in_kind", "burn_in_kind"):
            self.assertFalse(hasattr(keeper, name), name)
        before = keeper.to_dict()
        keeper.in_kind_counted_cents("USD")
        keeper.decided_coverage_bps("USD", BASE)
        keeper.coverage_target_met("USD", BASE)
        keeper.coverage_shortfall_bps("USD", BASE)
        self.assertEqual(keeper.to_dict(), before)

    def test_bad_currency_and_price_raise_composed_error(
            self):
        keeper = make_keeper()
        open_vault(keeper)
        result = mint(keeper)
        self.assertTrue(result.applied, result.failures)
        before = keeper.to_dict()
        for currency in ("GBP", "usd", None, 123, True):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.in_kind_counted_cents(currency)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.decided_coverage_bps(currency, BASE)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.coverage_target_met(currency, BASE)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(currency)):
                keeper.coverage_shortfall_bps(currency, BASE)
        for bad_price in (0, -1, True, 1.5, "9000000", None):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad_price)):
                keeper.decided_coverage_bps("USD", bad_price)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad_price)):
                keeper.coverage_target_met("USD", bad_price)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad_price)):
                keeper.coverage_shortfall_bps(
                    "USD", bad_price)
        self.assertEqual(keeper.to_dict(), before)


class ComposedCreditedReportingTest(unittest.TestCase):
    """keeper_credited_sats / hp_credited_sats /
    unallocated_credited_sats /
    unallocated_insurance_claimed_sats mirrored via
    _report (composed.py; insurance.py header):
    reporting only, gating nothing."""

    ACCESSORS = ("keeper_credited_sats", "hp_credited_sats",
                 "unallocated_credited_sats",
                 "unallocated_insurance_claimed_sats")

    def assert_mirrors(self, keeper):
        for currency in ("USD", "EUR"):
            for name in self.ACCESSORS:
                self.assertEqual(
                    getattr(keeper, name)(currency),
                    getattr(keeper._insurance, name)(currency),
                    msg=f"{name}({currency})")
                self.assertEqual(
                    getattr(keeper, name)(currency),
                    keeper.balances(currency)[name],
                    msg=f"{name}({currency})")

    def test_mirrors_return_insurance_values(self):
        # Mint + redeem: unallocated half credited by both
        # fees, HP remainder credited at settlement.
        keeper, _ = minted_watched()
        for name in self.ACCESSORS:
            self.assertEqual(getattr(keeper, name)("EUR"), 0,
                             msg=name)
        self.assertEqual(keeper.unallocated_credited_sats(
            "USD"), 56)
        self.assertEqual(keeper.hp_credited_sats("USD"), 0)
        self.assertEqual(keeper.keeper_credited_sats("USD"),
                         0)
        redeem_at = NOW + 30 * DAY
        redeemed = keeper.redeem(
            "vault-1", signed_at(redeem_at),
            stress_fired=False, breaker_active=False,
            now=redeem_at)
        self.assertTrue(redeemed.applied, redeemed.failures)
        self.assertEqual(keeper.unallocated_credited_sats(
            "USD"), 112)
        self.assertGreater(keeper.hp_credited_sats("USD"), 0)
        self.assertEqual(
            keeper.hp_credited_sats("USD"),
            keeper.hp_claimable_sats("USD")
            + keeper.hp_paid_sats("USD"))
        self.assert_mirrors(keeper)
        # Claims do not move credited; the claimed
        # insurance slice is reported cumulatively.
        keeper.claim_unallocated_insurance("USD")
        keeper.claim_unallocated_lp("USD")
        keeper.claim_hp_fees("USD")
        self.assertEqual(keeper.unallocated_credited_sats(
            "USD"), 112)
        self.assertEqual(
            keeper.unallocated_insurance_claimed_sats("USD"),
            23)
        self.assertEqual(
            keeper.unallocated_credited_sats("USD"),
            keeper.unallocated_sats("USD")
            + keeper.unallocated_insurance_claimed_sats(
                "USD")
            + keeper.unallocated_lp_paid_sats("USD"))
        self.assertEqual(
            keeper.hp_credited_sats("USD"),
            keeper.hp_claimable_sats("USD")
            + keeper.hp_paid_sats("USD"))
        self.assert_mirrors(keeper)
        # Journal round-trip preserves the reported values.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        for name in self.ACCESSORS:
            self.assertEqual(getattr(loaded, name)("USD"),
                             getattr(keeper, name)("USD"),
                             msg=name)
        # Keeper remainder: credited by the charged
        # auto-roll, unchanged by its claim.
        rolled = ComposedKeeperFeeClaimTest.rolled_keeper()
        share = rolled.keeper_claimable_sats("USD")
        self.assertGreater(share, 0)
        self.assertEqual(rolled.keeper_credited_sats("USD"),
                         share)
        self.assertEqual(
            rolled.keeper_credited_sats("USD"),
            rolled.keeper_claimable_sats("USD")
            + rolled.keeper_paid_sats("USD"))
        rolled.claim_keeper_fees("USD")
        self.assertEqual(rolled.keeper_credited_sats("USD"),
                         share)
        self.assertEqual(
            rolled.keeper_credited_sats("USD"),
            rolled.keeper_claimable_sats("USD")
            + rolled.keeper_paid_sats("USD"))
        self.assert_mirrors(rolled)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(rolled.to_dict()))
        self.assertEqual(loaded.to_dict(), rolled.to_dict())
        self.assertEqual(loaded.keeper_credited_sats("USD"),
                         share)
        # Reporting mutates and journals nothing.
        before = keeper.to_dict()
        for name in self.ACCESSORS:
            getattr(keeper, name)("USD")
        self.assertEqual(keeper.to_dict(), before)

    def test_bad_currency_raises_composed_error(self):
        keeper, _ = minted_watched()
        before = keeper.to_dict()
        for currency in ("GBP", "usd", None, 123, True):
            for name in self.ACCESSORS:
                with self.assertRaises(
                        composed.ComposedError,
                        msg=f"{name}({currency!r})"):
                    getattr(keeper, name)(currency)
        self.assertEqual(keeper.to_dict(), before)


class ComposedShortfallHistoryReportingTest(unittest.TestCase):
    """drawn_sats / uncovered_sats / stability_unpaid_sats
    mirrored via _report (composed.py; insurance.py
    header): reporting only, gating nothing."""

    ACCESSORS = ("drawn_sats", "uncovered_sats",
                 "stability_unpaid_sats")

    def assert_mirrors(self, keeper):
        for currency in ("USD", "EUR"):
            for name in self.ACCESSORS:
                self.assertEqual(
                    getattr(keeper, name)(currency),
                    getattr(keeper._insurance, name)(currency),
                    msg=f"{name}({currency})")
                self.assertEqual(
                    getattr(keeper, name)(currency),
                    keeper.balances(currency)[name],
                    msg=f"{name}({currency})")

    def test_mirrors_return_insurance_values(self):
        keeper, minted = minted_watched()
        for name in self.ACCESSORS:
            self.assertEqual(getattr(keeper, name)("USD"), 0,
                             msg=name)
            self.assertEqual(getattr(keeper, name)("EUR"), 0,
                             msg=name)
        # Unpaid stability at redeem (eight years at the
        # 8% ceiling, redeem at the 2.0x CET cap, as in
        # test_insurance.py): recorded exactly, and it
        # triggers no draw by itself.
        coll = minted.engine_entry["collateral_sats_per_side"]
        later = NOW + 8 * 365 * DAY
        ecb_date = datetime.datetime.fromtimestamp(
            later, datetime.timezone.utc).date().isoformat()
        redeemed = keeper.redeem(
            "vault-1",
            signed(180_000 * USD, twap_end=later, now=later,
                   ecb_date=ecb_date),
            stress_fired=False, breaker_active=False, now=later,
            rate_bps=800)
        self.assertTrue(redeemed.applied, redeemed.failures)
        payable = coll * 800 * (8 * 365 * DAY) \
            // (10_000 * 365 * DAY)
        user_net = redeemed.engine_entry["user_net_sats"]
        self.assertGreater(payable, user_net)
        unpaid = payable - user_net
        self.assertEqual(keeper.stability_unpaid_sats("USD"),
                         unpaid)
        self.assertEqual(keeper.drawn_sats("USD"), 0)
        self.assertEqual(keeper.uncovered_sats("USD"), 0)
        self.assert_mirrors(keeper)
        # Real obligation draws (section 19): stability
        # unpaid created no obligation. Mint vault-2
        # (fund + 55) and gap-settle it at 0.4x BASE:
        # shortfall 54,168, covered fund + 55. A second
        # vault's obligation then covers only its own
        # 55-sat mint-fee fund share. Drawn + uncovered
        # == total shortfalls, unpaid unchanged by draw().
        self.assertEqual(keeper.obligations(), {})
        fund = keeper.fund_sats("USD")
        self.assertGreater(fund, 10)
        for vault_id, offset in (("vault-2", 360),
                                 ("vault-3", 420)):
            open_vault(keeper, vault_id, "USD")
            minted_n = keeper.mint(
                vault_id, signed_at(later, offset=offset),
                stress_fired=False, breaker_active=False,
                now=later)
            self.assertTrue(minted_n.applied,
                            minted_n.failures)
            gap = keeper.gap_settle(
                vault_id,
                signed(36_000 * USD,
                       twap_end=later - offset + 300,
                       now=later, ecb_date=ecb_date),
                stress_fired=False, breaker_active=False,
                now=later)
            self.assertTrue(gap.applied, gap.failures)
            self.assertEqual(gap.entry["shortfall_sats"],
                             54_168)
            keeper.draw(gap.entry["obligation_ref"])
            if vault_id == "vault-2":
                self.assertEqual(keeper.drawn_sats("USD"),
                                 fund + 55)
                self.assertEqual(
                    keeper.uncovered_sats("USD"),
                    54_168 - fund - 55)
        self.assertEqual(keeper.drawn_sats("USD"), fund + 110)
        self.assertEqual(keeper.uncovered_sats("USD"),
                         2 * 54_168 - fund - 110)
        self.assertEqual(
            keeper.drawn_sats("USD")
            + keeper.uncovered_sats("USD"),
            2 * 54_168)
        self.assertEqual(keeper.stability_unpaid_sats("USD"),
                         unpaid)
        for name in self.ACCESSORS:
            self.assertEqual(getattr(keeper, name)("EUR"), 0,
                             msg=name)
        self.assert_mirrors(keeper)
        # Journal round-trip preserves the reported values.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        for name in self.ACCESSORS:
            self.assertEqual(getattr(loaded, name)("USD"),
                             getattr(keeper, name)("USD"),
                             msg=name)
            self.assertEqual(getattr(loaded, name)("EUR"), 0,
                             msg=name)
        # Reporting mutates and journals nothing.
        before = keeper.to_dict()
        journal_len = len(keeper.journal)
        for name in self.ACCESSORS:
            getattr(keeper, name)("USD")
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(len(keeper.journal), journal_len)

    def test_bad_currency_raises_composed_error(self):
        keeper, _ = minted_watched()
        before = keeper.to_dict()
        for currency in ("BTC", "GBP", "usd", None, 123, True):
            for name in self.ACCESSORS:
                with self.assertRaises(
                        composed.ComposedError,
                        msg=f"{name}({currency!r})"):
                    getattr(keeper, name)(currency)
        self.assertEqual(keeper.to_dict(), before)


if __name__ == "__main__":
    unittest.main()
