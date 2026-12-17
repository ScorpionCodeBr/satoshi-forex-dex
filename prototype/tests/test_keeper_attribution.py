# Offline tests for individual keeper attribution of the
# pooled roll-fee accrual (insurance.py + composed.py):
# roll/step record an optional executing-keeper identity,
# the 1 bp roll-fee remainder credits that keeper's bucket
# (None = unattributed, every pre-attribution journal entry
# included), and claim_keeper_fees claims one bucket whole
# -- naming no keeper claims only the unattributed bucket,
# never a collective sweep of attributed accrual.
#
# Concrete amounts, computed here from the decided fee math
# (DECISIONS.md section 5: 1 bp of successor collateral,
# floor 50% to the fund, remainder to the keeper), not from
# the code under test: at BTC $90,000 (BASE cents) a
# SATUSD 100.00 vault's collateral per side is
# 10,000 * 100,000,000 // 9,000,000 = 111,111 sats, so the
# roll fee is 111,111 // 10,000 = 11 sats, the fund takes
# 11 // 2 = 5 and the keeper remainder is 6. SATUSD 200.00
# doubles the collateral (222,222): fee 22, keeper 11.
# SATUSD 300.00: collateral 333,333, fee 33, fund 16,
# keeper 17.
#
# Rounds are built and signed exactly as in
# test_insurance.py / test_composed.py.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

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
TRIGGER = BASE * 13 // 10  # +30%: roll due early
DAY = 86_400
MATURITY = NOW + lifecycle.MATURITY_SECONDS

# Keeper remainders for the three vault sizes above.
SHARE_100 = 6
SHARE_200 = 11
SHARE_300 = 17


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


def signed_at(epoch, price_cents=BASE, offset=0):
    """A calm signed round fresh at a future epoch."""
    ecb_date = datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()
    return signed(price_cents, twap_end=epoch - offset, now=epoch,
                  ecb_date=ecb_date)


def open_vault(keeper, vault_id, mint_cents):
    keeper.engine.open_vault(
        vault_id, currency="USD", mint_cents=mint_cents,
        user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)


def mint(keeper, vault_id, twap_offset):
    result = keeper.mint(
        vault_id, signed(twap_end=NOW - twap_offset),
        stress_fired=False, breaker_active=False, now=NOW)
    assert result.applied, result.failures
    return result


def roll_at_maturity(keeper, vault_id, successor, at,
                     keeper_id=None):
    result = keeper.roll(
        vault_id, successor, signed_at(at),
        stress_fired=False, breaker_active=False, now=at,
        keeper_id=keeper_id)
    assert result.applied, result.failures
    return result


def three_bucket_keeper():
    """Insurance keeper with keeper-a (6), keeper-b (11)
    and unattributed (17) USD claimable."""
    keeper = insurance.InsuranceKeeper(engine.Engine())
    for vault_id, mint_cents, offset in (
            ("vault-a", 10_000, 300), ("vault-b", 20_000, 360),
            ("vault-c", 30_000, 420)):
        open_vault(keeper, vault_id, mint_cents)
        mint(keeper, vault_id, offset)
    roll_at_maturity(keeper, "vault-a", "vault-a2", MATURITY,
                     keeper_id="keeper-a")
    roll_at_maturity(keeper, "vault-b", "vault-b2",
                     MATURITY + DAY, keeper_id="keeper-b")
    roll_at_maturity(keeper, "vault-c", "vault-c2",
                     MATURITY + 2 * DAY)
    return keeper


def rechain(journal, module):
    prev = module.GENESIS_PREV_HASH
    for entry in journal:
        entry["prev_hash"] = prev
        entry["entry_hash"] = module._entry_hash(entry)
        prev = entry["entry_hash"]


class InsuranceAttributionTest(unittest.TestCase):

    def assert_identity(self, keeper, currency="USD"):
        # Buckets plus unattributed == collective, and
        # credited == claimable + paid per bucket.
        for credited, claimable, paid in (
                (keeper.keeper_credited_sats,
                 keeper.keeper_claimable_sats,
                 keeper.keeper_paid_sats),
                (lambda c: sum(
                    keeper.keeper_credited_sats_for(c, k)
                    for k in keeper.keeper_ids(c))
                 + keeper.keeper_credited_sats_for(c),
                 lambda c: sum(
                    keeper.keeper_claimable_sats_for(c, k)
                    for k in keeper.keeper_ids(c))
                 + keeper.keeper_claimable_sats_for(c),
                 lambda c: sum(
                    keeper.keeper_paid_sats_for(c, k)
                    for k in keeper.keeper_ids(c))
                 + keeper.keeper_paid_sats_for(c))):
            self.assertEqual(credited(currency),
                             claimable(currency) + paid(currency))
        self.assertEqual(
            keeper.keeper_credited_sats(currency),
            sum(keeper.keeper_credited_sats_for(currency, k)
                for k in keeper.keeper_ids(currency))
            + keeper.keeper_credited_sats_for(currency))
        self.assertEqual(
            keeper.keeper_claimable_sats(currency),
            sum(keeper.keeper_claimable_sats_for(currency, k)
                for k in keeper.keeper_ids(currency))
            + keeper.keeper_claimable_sats_for(currency))
        self.assertEqual(
            keeper.keeper_paid_sats(currency),
            sum(keeper.keeper_paid_sats_for(currency, k)
                for k in keeper.keeper_ids(currency))
            + keeper.keeper_paid_sats_for(currency))

    def test_two_keepers_and_unattributed_accrue_separately(self):
        keeper = three_bucket_keeper()
        self.assertEqual(keeper.keeper_ids("USD"),
                         ("keeper-a", "keeper-b"))
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD", "keeper-a"),
            SHARE_100)
        self.assertEqual(
            keeper.keeper_credited_sats_for("USD", "keeper-a"),
            SHARE_100)
        self.assertEqual(
            keeper.keeper_paid_sats_for("USD", "keeper-a"), 0)
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD", "keeper-b"),
            SHARE_200)
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD"), SHARE_300)
        total = SHARE_100 + SHARE_200 + SHARE_300
        self.assertEqual(keeper.keeper_credited_sats("USD"),
                         total)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         total)
        self.assertEqual(keeper.keeper_paid_sats("USD"), 0)
        self.assert_identity(keeper)
        # The roll_carry entries record the identity and the
        # bucket balance after.
        carries = [e for e in keeper.journal
                   if e["kind"] == "roll_carry"]
        self.assertEqual([e["keeper_id"] for e in carries],
                         ["keeper-a", "keeper-b", None])
        self.assertEqual(
            [e["keeper_claimable_for_balance_after"]
             for e in carries],
            [SHARE_100, SHARE_200, SHARE_300])
        # Round trip derives the same buckets by replay.
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.keeper_claimable_sats_for("USD", "keeper-b"),
            SHARE_200)
        self.assert_identity(loaded)

    def test_claim_one_keeper_leaves_others_untouched(self):
        keeper = three_bucket_keeper()
        entry = keeper.claim_keeper_fees("USD", "keeper-a")
        self.assertEqual(entry["kind"], "keeper_fee_claim")
        self.assertEqual(entry["keeper_id"], "keeper-a")
        self.assertEqual(entry["amount_sats"], SHARE_100)
        self.assertEqual(entry["keeper_paid_for_after"],
                         SHARE_100)
        self.assertEqual(entry["keeper_paid_after"], SHARE_100)
        self.assertEqual(
            entry["keeper_claimable_balance_after"],
            SHARE_200 + SHARE_300)
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD", "keeper-a"),
            0)
        self.assertEqual(
            keeper.keeper_paid_sats_for("USD", "keeper-a"),
            SHARE_100)
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD", "keeper-b"),
            SHARE_200)
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD"), SHARE_300)
        self.assert_identity(keeper)
        # Second claim for the same keeper refuses whole.
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_keeper_fees("USD", "keeper-a")
        self.assertEqual(keeper.to_dict(), before)
        # Naming no keeper claims only the unattributed
        # bucket -- keeper-b's accrual is not swept.
        entry = keeper.claim_keeper_fees("USD")
        self.assertEqual(entry["keeper_id"], None)
        self.assertEqual(entry["amount_sats"], SHARE_300)
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD", "keeper-b"),
            SHARE_200)
        self.assertEqual(keeper.keeper_claimable_sats("USD"),
                         SHARE_200)
        self.assert_identity(keeper)
        # Unattributed is now empty: a no-id claim refuses
        # even though keeper-b still has claimable.
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_keeper_fees("USD")
        self.assertEqual(keeper.to_dict(), before)
        entry = keeper.claim_keeper_fees("USD", "keeper-b")
        self.assertEqual(entry["amount_sats"], SHARE_200)
        self.assertEqual(keeper.keeper_claimable_sats("USD"), 0)
        self.assertEqual(
            keeper.keeper_paid_sats("USD"),
            SHARE_100 + SHARE_200 + SHARE_300)
        self.assert_identity(keeper)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assert_identity(loaded)

    def test_malformed_keeper_id_refuses_whole(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_vault(keeper, "vault-a", 10_000)
        mint(keeper, "vault-a", 300)
        before = keeper.to_dict()
        for bad in ("", "   ", "\t\n", True, False, 123, 1.5,
                    b"keeper-a", ["keeper-a"]):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.roll(
                    "vault-a", "vault-a2", signed_at(MATURITY),
                    stress_fired=False, breaker_active=False,
                    now=MATURITY, keeper_id=bad)
            # Nothing accrued, booked or journaled.
            self.assertEqual(keeper.to_dict(), before)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.claim_keeper_fees("USD", bad)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.keeper_claimable_sats_for("USD", bad)
            self.assertEqual(keeper.to_dict(), before)
        # The same roll with a real identity still applies:
        # the round was not burned by the refusals.
        result = roll_at_maturity(
            keeper, "vault-a", "vault-a2", MATURITY,
            keeper_id="keeper-a")
        self.assertEqual(result.entry["keeper_id"], "keeper-a")
        # Unknown attributed keeper: accessors refuse rather
        # than read a typo as zero; claiming one refuses as
        # zero-claimable. Neither mutates anything.
        before = keeper.to_dict()
        for accessor in (keeper.keeper_credited_sats_for,
                         keeper.keeper_claimable_sats_for,
                         keeper.keeper_paid_sats_for):
            with self.assertRaises(insurance.InsuranceError):
                accessor("USD", "keeper-typo")
            with self.assertRaises(insurance.InsuranceError):
                accessor("EUR", "keeper-a")
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_keeper_fees("USD", "keeper-typo")
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(keeper.keeper_ids("EUR"), ())

    def test_legacy_journal_loads_unchanged_unattributed(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_vault(keeper, "vault-a", 10_000)
        mint(keeper, "vault-a", 300)
        roll_at_maturity(keeper, "vault-a", "vault-a2", MATURITY)
        keeper.claim_keeper_fees("USD")
        # Strip the attribution fields: the exact
        # pre-attribution shape, hashes recomputed.
        data = copy.deepcopy(keeper.to_dict())
        for entry in data["journal"]:
            entry.pop("keeper_id", None)
            entry.pop("keeper_claimable_for_balance_after",
                      None)
            entry.pop("keeper_paid_for_after", None)
            for f in ("payable_remainder_before_num",
                      "payable_remainder_after_num",
                      "payable_remainder_carried_num",
                      "roll_fee_charge_times_after"):
                entry.pop(f, None)
        rechain(data["journal"], insurance)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(data))
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.keeper_ids("USD"), ())
        self.assertEqual(
            loaded.keeper_credited_sats_for("USD"), SHARE_100)
        self.assertEqual(
            loaded.keeper_claimable_sats_for("USD"), 0)
        self.assertEqual(
            loaded.keeper_paid_sats_for("USD"), SHARE_100)
        self.assert_identity(loaded)

    def test_forged_keeper_identity_fails_replay(self):
        keeper = three_bucket_keeper()
        keeper.claim_keeper_fees("USD", "keeper-a")
        claim_index = len(keeper.journal) - 1
        carry_index = next(
            i for i, e in enumerate(keeper.journal)
            if e["kind"] == "roll_carry")
        forgeries = (
            # Claim re-attributed to keeper-b: amount 6 is
            # not keeper-b's claimable 11 at that point.
            (claim_index, "keeper_id", "keeper-b"),
            (claim_index, "keeper_id", None),
            (claim_index, "keeper_id", ""),
            (claim_index, "keeper_id", 123),
            (claim_index, "keeper_paid_for_after",
             SHARE_100 + 1),
            # First carry re-attributed to keeper-b: the
            # second carry's bucket balance no longer
            # recomputes (17 stored as 11).
            (carry_index, "keeper_id", "keeper-b"),
            (carry_index, "keeper_id", "  "),
            (carry_index, "keeper_claimable_for_balance_after",
             SHARE_100 + 1),
        )
        for index, field, value in forgeries:
            data = copy.deepcopy(keeper.to_dict())
            data["journal"][index][field] = value
            rechain(data["journal"], insurance)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=f"{field}={value!r}"):
                insurance.InsuranceKeeper.from_dict(data)


class ComposedAttributionTest(unittest.TestCase):

    def make_keeper(self):
        return composed.ComposedKeeper(engine.Engine())

    def minted(self, keeper, vault_id, mint_cents, offset):
        open_vault(keeper, vault_id, mint_cents)
        mint(keeper, vault_id, offset)

    def two_bucket_keeper(self):
        keeper = self.make_keeper()
        self.minted(keeper, "vault-a", 10_000, 300)
        self.minted(keeper, "vault-b", 20_000, 360)
        roll_at_maturity(keeper, "vault-a", "vault-a2", MATURITY,
                         keeper_id="keeper-a")
        roll_at_maturity(keeper, "vault-b", "vault-b2",
                         MATURITY + DAY, keeper_id="keeper-b")
        return keeper

    def test_composed_mirror_and_claim(self):
        keeper = self.two_bucket_keeper()
        self.assertEqual(keeper.keeper_ids("USD"),
                         ("keeper-a", "keeper-b"))
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD", "keeper-a"),
            SHARE_100)
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD", "keeper-b"),
            SHARE_200)
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD"), 0)
        self.assertEqual(
            keeper.journal[-1]["keeper_id"], "keeper-b")
        entry = keeper.claim_keeper_fees("USD", "keeper-a")
        self.assertEqual(entry["keeper_id"], "keeper-a")
        self.assertEqual(entry["amount_sats"], SHARE_100)
        self.assertEqual(
            keeper.keeper_paid_sats_for("USD", "keeper-a"),
            SHARE_100)
        self.assertEqual(
            keeper.keeper_claimable_sats_for("USD", "keeper-b"),
            SHARE_200)
        self.assertEqual(keeper.journal[-1]["kind"],
                         "claim_keeper_fees")
        self.assertEqual(keeper.journal[-1]["keeper_id"],
                         "keeper-a")
        self.assertEqual(
            keeper.journal[-1]["keeper_paid_for_after"],
            SHARE_100)
        # No unattributed accrual: a no-id claim refuses and
        # does not sweep keeper-b.
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.claim_keeper_fees("USD")
        with self.assertRaises(composed.ComposedError):
            keeper.keeper_claimable_sats_for("USD", "keeper-x")
        self.assertEqual(keeper.to_dict(), before)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.keeper_claimable_sats_for("USD", "keeper-b"),
            SHARE_200)

    def test_step_auto_roll_attributes_to_keeper(self):
        keeper = self.make_keeper()
        self.minted(keeper, "vault-a", 10_000, 300)
        keeper.watch("vault-a")
        flagged_at = NOW + 3 * DAY
        keeper.step(
            "vault-a", signed_at(flagged_at, TRIGGER),
            stress_fired=False, breaker_active=False,
            now=flagged_at, keeper_id="keeper-step")
        self.assertTrue(keeper.is_due("vault-a"))
        # The check step recorded the identity and credited
        # nobody: no roll has executed yet.
        self.assertEqual(keeper.journal[-1]["keeper_id"],
                         "keeper-step")
        self.assertEqual(keeper.keeper_ids("USD"), ())
        roll_at = flagged_at + DAY
        result = keeper.step(
            "vault-a", signed_at(roll_at, TRIGGER),
            stress_fired=False, breaker_active=False,
            now=roll_at, keeper_id="keeper-step")
        self.assertEqual(result.action, "rolled")
        carry = keeper.insurance_journal[-1]
        self.assertEqual(carry["kind"], "roll_carry")
        self.assertEqual(carry["keeper_id"], "keeper-step")
        # Successor collateral at the +30% price is smaller;
        # the bucket equals the carry's keeper remainder and
        # the collective, and nothing is unattributed.
        self.assertGreater(carry["roll_fee_keeper_sats"], 0)
        self.assertEqual(
            keeper.keeper_claimable_sats_for(
                "USD", "keeper-step"),
            carry["roll_fee_keeper_sats"])
        self.assertEqual(keeper.keeper_claimable_sats_for("USD"),
                         0)
        self.assertEqual(
            keeper.keeper_claimable_sats("USD"),
            carry["roll_fee_keeper_sats"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_composed_malformed_keeper_id_refuses_whole(self):
        keeper = self.make_keeper()
        self.minted(keeper, "vault-a", 10_000, 300)
        keeper.watch("vault-a")
        before = keeper.to_dict()
        for bad in ("", "   ", True, 123):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad)):
                keeper.step(
                    "vault-a", signed_at(NOW + DAY),
                    stress_fired=False, breaker_active=False,
                    now=NOW + DAY, keeper_id=bad)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad)):
                keeper.claim_keeper_fees("USD", bad)
            self.assertEqual(keeper.to_dict(), before)
        keeper.unwatch("vault-a")
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.roll(
                "vault-a", "vault-a2", signed_at(MATURITY),
                stress_fired=False, breaker_active=False,
                now=MATURITY, keeper_id="")
        self.assertEqual(keeper.to_dict(), before)

    def test_bypass_and_forgery_fail_composed_load(self):
        # A per-keeper claim made by bypassing the composed
        # keeper on the insurance object fails composed load.
        keeper = self.two_bucket_keeper()
        keeper._insurance.claim_keeper_fees("USD", "keeper-a")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
        # Forging the composed entry's keeper alone, hashes
        # recomputed, fails against the insurance slice.
        keeper = self.two_bucket_keeper()
        keeper.claim_keeper_fees("USD", "keeper-a")
        data = copy.deepcopy(keeper.to_dict())
        claim = next(e for e in data["journal"]
                     if e["kind"] == "claim_keeper_fees")
        claim["keeper_id"] = "keeper-b"
        rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Forging the insurance slice's keeper alone fails
        # the same cross-check (and its own replay).
        data = copy.deepcopy(keeper.to_dict())
        sub = next(e for e in data["insurance"]["journal"]
                   if e["kind"] == "keeper_fee_claim")
        sub["keeper_id"] = "keeper-b"
        rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Forging a roll's keeper on the composed side alone.
        data = copy.deepcopy(keeper.to_dict())
        roll = next(e for e in data["journal"]
                    if e["kind"] == "roll")
        roll["keeper_id"] = "keeper-b"
        rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_composed_legacy_journal_loads_unchanged(self):
        keeper = self.make_keeper()
        self.minted(keeper, "vault-a", 10_000, 300)
        roll_at_maturity(keeper, "vault-a", "vault-a2", MATURITY)
        keeper.claim_keeper_fees("USD")
        data = copy.deepcopy(keeper.to_dict())
        for entry in data["journal"]:
            entry.pop("keeper_id", None)
            entry.pop("keeper_paid_for_after", None)
        for entry in data["insurance"]["journal"]:
            entry.pop("keeper_id", None)
            entry.pop("keeper_claimable_for_balance_after",
                      None)
            entry.pop("keeper_paid_for_after", None)
            for f in ("payable_remainder_before_num",
                      "payable_remainder_after_num",
                      "payable_remainder_carried_num",
                      "roll_fee_charge_times_after"):
                entry.pop(f, None)
        rechain(data["journal"], composed)
        rechain(data["insurance"]["journal"], insurance)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(data))
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.keeper_ids("USD"), ())
        self.assertEqual(
            loaded.keeper_paid_sats_for("USD"), SHARE_100)
        self.assertEqual(loaded.keeper_paid_sats("USD"),
                         SHARE_100)


if __name__ == "__main__":
    unittest.main()
