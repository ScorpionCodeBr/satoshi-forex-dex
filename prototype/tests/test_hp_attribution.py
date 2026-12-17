# Offline tests for individual hedge-provider attribution
# of the pooled stability-fee accrual (insurance.py +
# composed.py): redeem (and a backstop swap leg) records
# an optional hedge-provider identity, the remainder of
# the paid stability fee credits that hedge provider's
# bucket (None = unattributed, every pre-attribution
# journal entry included), and claim_hp_fees claims one
# bucket whole -- naming no hedge provider claims only
# the unattributed bucket, never a collective sweep of
# attributed accrual.
#
# Concrete amounts, computed here from the decided fee
# math (whitepaper sections 7/8: stability at the 3%
# default on the user-side collateral, floor 20% to the
# fund, remainder to the hedge provider), not from the
# code under test: at BTC $90,000 (BASE cents) a
# SATUSD 100.00 vault's collateral per side is
# 10,000 * 100,000,000 // 9,000,000 = 111,111 sats, so
# 30 days at 300 bps accrues
# 111,111 * 300 * 30 // (10,000 * 365) = 273 sats, the
# fund takes 273 // 5 = 54 and the hedge-provider
# remainder is 219. SATUSD 200.00 doubles the collateral
# (222,222): payable 547, remainder 438. SATUSD 300.00:
# collateral 333,333, payable 821, remainder 657.
#
# Rounds are built and signed exactly as in
# test_insurance.py / test_composed.py /
# test_composed_router.py.

import copy
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import composed  # noqa: E402
import engine  # noqa: E402
import insurance  # noqa: E402
import oracle  # noqa: E402
import router  # noqa: E402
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
DAY = 86_400
REDEEM_AT = NOW + 30 * DAY

# Hedge-provider remainders for the three vault sizes
# above, redeemed 30 days after minting at the default
# rate.
SHARE_100 = 219
SHARE_200 = 438
SHARE_300 = 657


def signed(price_cents=BASE, tier="normal", twap_end=NOW, now=NOW,
           ecb_date="2026-12-10", amm_rate=False):
    """A calm signed round attesting exactly price_cents."""
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None, price_cents)
    if amm_rate:  # amm_rate: 5-minute TWAP (whitepaper s.5)
        # Real 300s selector over a flat per-minute grid window
        # at the hourly attested price; selections are
        # spec-shaped and refuse a forged window (see
        # oracle/tests/test_attestation_v2.py amm_selection).
        price = selection.attested_price_cents
        end = twap_end - (twap_end % 60)
        selection = stress_twap.select_amm_rate(
            [(end - 300 + 60 * i, price) for i in range(6)])
        # Sign the selection's own window: the builder refuses
        # an amm_rate price under any other twap_end.
        twap_end = selection.twap_end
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


def open_vault(keeper, vault_id, mint_cents, currency="USD"):
    keeper.engine.open_vault(
        vault_id, currency=currency, mint_cents=mint_cents,
        user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)


def mint(keeper, vault_id, twap_offset):
    result = keeper.mint(
        vault_id, signed(twap_end=NOW - twap_offset),
        stress_fired=False, breaker_active=False, now=NOW)
    assert result.applied, result.failures
    return result


def redeem_at(keeper, vault_id, at, offset, hp_id=None):
    result = keeper.redeem(
        vault_id, signed_at(at, offset=offset),
        stress_fired=False, breaker_active=False, now=at,
        hp_id=hp_id)
    assert result.applied, result.failures
    return result


def three_bucket_keeper():
    """Insurance keeper with hp-a (219), hp-b (438) and
    unattributed (657) USD claimable."""
    keeper = insurance.InsuranceKeeper(engine.Engine())
    for vault_id, mint_cents, offset in (
            ("vault-a", 10_000, 300), ("vault-b", 20_000, 360),
            ("vault-c", 30_000, 420)):
        open_vault(keeper, vault_id, mint_cents)
        mint(keeper, vault_id, offset)
    redeem_at(keeper, "vault-a", REDEEM_AT, 60, hp_id="hp-a")
    redeem_at(keeper, "vault-b", REDEEM_AT, 120, hp_id="hp-b")
    redeem_at(keeper, "vault-c", REDEEM_AT, 180)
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
        self.assertEqual(
            keeper.hp_credited_sats(currency),
            keeper.hp_claimable_sats(currency)
            + keeper.hp_paid_sats(currency))
        for collective, per_hp in (
                (keeper.hp_credited_sats,
                 keeper.hp_credited_sats_for),
                (keeper.hp_claimable_sats,
                 keeper.hp_claimable_sats_for),
                (keeper.hp_paid_sats,
                 keeper.hp_paid_sats_for)):
            self.assertEqual(
                collective(currency),
                sum(per_hp(currency, h)
                    for h in keeper.hp_ids(currency))
                + per_hp(currency))
        for hp_id in (*keeper.hp_ids(currency), None):
            self.assertEqual(
                keeper.hp_credited_sats_for(currency, hp_id),
                keeper.hp_claimable_sats_for(currency, hp_id)
                + keeper.hp_paid_sats_for(currency, hp_id))

    def test_two_hps_and_unattributed_accrue_separately(self):
        keeper = three_bucket_keeper()
        self.assertEqual(keeper.hp_ids("USD"), ("hp-a", "hp-b"))
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD", "hp-a"),
            SHARE_100)
        self.assertEqual(
            keeper.hp_credited_sats_for("USD", "hp-a"),
            SHARE_100)
        self.assertEqual(
            keeper.hp_paid_sats_for("USD", "hp-a"), 0)
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD", "hp-b"),
            SHARE_200)
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD"), SHARE_300)
        total = SHARE_100 + SHARE_200 + SHARE_300
        self.assertEqual(keeper.hp_credited_sats("USD"), total)
        self.assertEqual(keeper.hp_claimable_sats("USD"), total)
        self.assertEqual(keeper.hp_paid_sats("USD"), 0)
        self.assert_identity(keeper)
        # The redeem entries record the identity and the
        # bucket balance after, and the decided split:
        # remainder + floor-20% fund slice == paid.
        redeems = [e for e in keeper.journal
                   if e["kind"] == "redeem"]
        self.assertEqual([e["hp_id"] for e in redeems],
                         ["hp-a", "hp-b", None])
        self.assertEqual(
            [e["hp_claimable_for_balance_after"]
             for e in redeems],
            [SHARE_100, SHARE_200, SHARE_300])
        self.assertEqual(
            [e["hp_claimable_sats"] for e in redeems],
            [SHARE_100, SHARE_200, SHARE_300])
        for entry in redeems:
            self.assertEqual(
                entry["fund_from_stability_sats"],
                entry["stability_paid_sats"] // 5)
            self.assertEqual(
                entry["hp_claimable_sats"]
                + entry["fund_from_stability_sats"],
                entry["stability_paid_sats"])
        # Round trip derives the same buckets by replay.
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.hp_claimable_sats_for("USD", "hp-b"),
            SHARE_200)
        self.assert_identity(loaded)

    def test_claim_one_hp_leaves_others_untouched(self):
        keeper = three_bucket_keeper()
        entry = keeper.claim_hp_fees("USD", "hp-a")
        self.assertEqual(entry["kind"], "hp_fee_claim")
        self.assertEqual(entry["hp_id"], "hp-a")
        self.assertEqual(entry["amount_sats"], SHARE_100)
        self.assertEqual(entry["hp_paid_for_after"], SHARE_100)
        self.assertEqual(entry["hp_paid_after"], SHARE_100)
        self.assertEqual(
            entry["hp_claimable_balance_after"],
            SHARE_200 + SHARE_300)
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD", "hp-a"), 0)
        self.assertEqual(
            keeper.hp_paid_sats_for("USD", "hp-a"), SHARE_100)
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD", "hp-b"),
            SHARE_200)
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD"), SHARE_300)
        self.assert_identity(keeper)
        # Second claim for the same hedge provider refuses
        # whole.
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_hp_fees("USD", "hp-a")
        self.assertEqual(keeper.to_dict(), before)
        # Naming no hedge provider claims only the
        # unattributed bucket -- hp-b's accrual is not
        # swept.
        entry = keeper.claim_hp_fees("USD")
        self.assertEqual(entry["hp_id"], None)
        self.assertEqual(entry["amount_sats"], SHARE_300)
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD", "hp-b"),
            SHARE_200)
        self.assertEqual(keeper.hp_claimable_sats("USD"),
                         SHARE_200)
        self.assert_identity(keeper)
        # Unattributed is now empty: a no-id claim refuses
        # even though hp-b still has claimable.
        before = keeper.to_dict()
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_hp_fees("USD")
        self.assertEqual(keeper.to_dict(), before)
        entry = keeper.claim_hp_fees("USD", "hp-b")
        self.assertEqual(entry["amount_sats"], SHARE_200)
        self.assertEqual(keeper.hp_claimable_sats("USD"), 0)
        self.assertEqual(
            keeper.hp_paid_sats("USD"),
            SHARE_100 + SHARE_200 + SHARE_300)
        self.assert_identity(keeper)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assert_identity(loaded)

    def test_malformed_hp_id_refuses_whole(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_vault(keeper, "vault-a", 10_000)
        mint(keeper, "vault-a", 300)
        before = keeper.to_dict()
        for bad in ("", "   ", "\t\n", True, False, 123, 1.5,
                    b"hp-a", ["hp-a"]):
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.redeem(
                    "vault-a", signed_at(REDEEM_AT, offset=60),
                    stress_fired=False, breaker_active=False,
                    now=REDEEM_AT, hp_id=bad)
            # Nothing accrued, booked or journaled.
            self.assertEqual(keeper.to_dict(), before)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.claim_hp_fees("USD", bad)
            with self.assertRaises(insurance.InsuranceError,
                                   msg=repr(bad)):
                keeper.hp_claimable_sats_for("USD", bad)
            self.assertEqual(keeper.to_dict(), before)
        # The same redeem with a real identity still
        # applies: the round was not burned by the
        # refusals, and no accrual was left standing.
        result = redeem_at(keeper, "vault-a", REDEEM_AT, 60,
                           hp_id="hp-a")
        self.assertEqual(result.entry["hp_id"], "hp-a")
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD", "hp-a"),
            SHARE_100)
        # Unknown attributed hedge provider: accessors
        # refuse rather than read a typo as zero; claiming
        # one refuses as zero-claimable. Neither mutates
        # anything.
        before = keeper.to_dict()
        for accessor in (keeper.hp_credited_sats_for,
                         keeper.hp_claimable_sats_for,
                         keeper.hp_paid_sats_for):
            with self.assertRaises(insurance.InsuranceError):
                accessor("USD", "hp-typo")
            with self.assertRaises(insurance.InsuranceError):
                accessor("EUR", "hp-a")
            with self.assertRaises(insurance.InsuranceError):
                accessor("XXX", "hp-a")
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_hp_fees("USD", "hp-typo")
        with self.assertRaises(insurance.InsuranceError):
            keeper.claim_hp_fees("XXX", "hp-a")
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(keeper.hp_ids("EUR"), ())

    def test_legacy_journal_loads_unchanged_unattributed(self):
        keeper = insurance.InsuranceKeeper(engine.Engine())
        open_vault(keeper, "vault-a", 10_000)
        mint(keeper, "vault-a", 300)
        redeem_at(keeper, "vault-a", REDEEM_AT, 60)
        keeper.claim_hp_fees("USD")
        # Strip the attribution fields: the exact
        # pre-attribution shape, hashes recomputed.
        data = copy.deepcopy(keeper.to_dict())
        for entry in data["journal"]:
            entry.pop("hp_id", None)
            entry.pop("hp_claimable_for_balance_after", None)
            entry.pop("hp_paid_for_after", None)
        rechain(data["journal"], insurance)
        loaded = insurance.InsuranceKeeper.from_dict(
            copy.deepcopy(data))
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.hp_ids("USD"), ())
        self.assertEqual(
            loaded.hp_credited_sats_for("USD"), SHARE_100)
        self.assertEqual(
            loaded.hp_claimable_sats_for("USD"), 0)
        self.assertEqual(
            loaded.hp_paid_sats_for("USD"), SHARE_100)
        self.assert_identity(loaded)

    def test_forged_hp_identity_fails_replay(self):
        keeper = three_bucket_keeper()
        keeper.claim_hp_fees("USD", "hp-a")
        claim_index = len(keeper.journal) - 1
        redeem_index = next(
            i for i, e in enumerate(keeper.journal)
            if e["kind"] == "redeem")
        forgeries = (
            # Claim re-attributed to hp-b: amount 219 is
            # not hp-b's claimable 438 at that point.
            (claim_index, "hp_id", "hp-b"),
            (claim_index, "hp_id", None),
            (claim_index, "hp_id", ""),
            (claim_index, "hp_id", 123),
            (claim_index, "hp_paid_for_after", SHARE_100 + 1),
            (claim_index, "amount_sats", SHARE_100 + 1),
            # First redeem re-attributed to hp-b: the
            # second redeem's bucket balance no longer
            # recomputes (657 stored as 438).
            (redeem_index, "hp_id", "hp-b"),
            (redeem_index, "hp_id", "  "),
            (redeem_index, "hp_claimable_for_balance_after",
             SHARE_100 + 1),
            (redeem_index, "hp_claimable_sats", SHARE_100 + 1),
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
        redeem_at(keeper, "vault-a", REDEEM_AT, 60, hp_id="hp-a")
        redeem_at(keeper, "vault-b", REDEEM_AT, 120,
                  hp_id="hp-b")
        return keeper

    def test_composed_mirror_and_claim(self):
        keeper = self.two_bucket_keeper()
        self.assertEqual(keeper.hp_ids("USD"), ("hp-a", "hp-b"))
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD", "hp-a"),
            SHARE_100)
        self.assertEqual(
            keeper.hp_credited_sats_for("USD", "hp-a"),
            SHARE_100)
        self.assertEqual(
            keeper.hp_paid_sats_for("USD", "hp-a"), 0)
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD", "hp-b"),
            SHARE_200)
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD"), 0)
        self.assertEqual(keeper.journal[-1]["hp_id"], "hp-b")
        entry = keeper.claim_hp_fees("USD", "hp-a")
        self.assertEqual(entry["hp_id"], "hp-a")
        self.assertEqual(entry["amount_sats"], SHARE_100)
        self.assertEqual(
            keeper.hp_paid_sats_for("USD", "hp-a"), SHARE_100)
        self.assertEqual(
            keeper.hp_claimable_sats_for("USD", "hp-b"),
            SHARE_200)
        self.assertEqual(keeper.journal[-1]["kind"],
                         "claim_hp_fees")
        self.assertEqual(keeper.journal[-1]["hp_id"], "hp-a")
        self.assertEqual(
            keeper.journal[-1]["hp_paid_for_after"], SHARE_100)
        # No unattributed accrual: a no-id claim refuses and
        # does not sweep hp-b; a second hp-a claim refuses.
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.claim_hp_fees("USD")
        with self.assertRaises(composed.ComposedError):
            keeper.claim_hp_fees("USD", "hp-a")
        with self.assertRaises(composed.ComposedError):
            keeper.hp_claimable_sats_for("USD", "hp-x")
        with self.assertRaises(composed.ComposedError):
            keeper.hp_ids("XXX")
        self.assertEqual(keeper.to_dict(), before)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.hp_claimable_sats_for("USD", "hp-b"),
            SHARE_200)

    def test_composed_malformed_hp_id_refuses_whole(self):
        keeper = self.make_keeper()
        self.minted(keeper, "vault-a", 10_000, 300)
        before = keeper.to_dict()
        for bad in ("", "   ", True, 123):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad)):
                keeper.redeem(
                    "vault-a", signed_at(REDEEM_AT, offset=60),
                    stress_fired=False, breaker_active=False,
                    now=REDEEM_AT, hp_id=bad)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad)):
                keeper.claim_hp_fees("USD", bad)
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad)):
                keeper.swap(
                    amm.BASE_TO_QUOTE, 1_000,
                    input_vault_id="vault-a",
                    output_vault_id="vault-b",
                    redeem_round=signed_at(REDEEM_AT, offset=60),
                    mint_round=signed_at(REDEEM_AT, offset=120),
                    stress_fired=False, breaker_active=False,
                    now=REDEEM_AT, hp_id=bad)
            self.assertEqual(keeper.to_dict(), before)

    def test_bypass_and_forgery_fail_composed_load(self):
        # A per-hedge-provider claim made by bypassing the
        # composed keeper on the insurance object fails
        # composed load.
        keeper = self.two_bucket_keeper()
        keeper._insurance.claim_hp_fees("USD", "hp-a")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))
        # Forging the composed claim's hedge provider
        # alone, hashes recomputed, fails against the
        # insurance slice.
        keeper = self.two_bucket_keeper()
        keeper.claim_hp_fees("USD", "hp-a")
        data = copy.deepcopy(keeper.to_dict())
        claim = next(e for e in data["journal"]
                     if e["kind"] == "claim_hp_fees")
        claim["hp_id"] = "hp-b"
        rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Forging the insurance slice's hedge provider
        # alone fails the same cross-check (and its own
        # replay).
        data = copy.deepcopy(keeper.to_dict())
        sub = next(e for e in data["insurance"]["journal"]
                   if e["kind"] == "hp_fee_claim")
        sub["hp_id"] = "hp-b"
        rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Forging a redeem's hedge provider on the
        # composed side alone.
        data = copy.deepcopy(keeper.to_dict())
        redeem = next(e for e in data["journal"]
                      if e["kind"] == "redeem")
        redeem["hp_id"] = "hp-b"
        rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # One-sided shape forgery: a current composed
        # redeem against a legacy-shaped insurance slice.
        data = copy.deepcopy(keeper.to_dict())
        sub = next(e for e in data["insurance"]["journal"]
                   if e["kind"] == "redeem")
        sub.pop("hp_id")
        sub.pop("hp_claimable_for_balance_after")
        rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_composed_legacy_journal_loads_unchanged(self):
        keeper = self.make_keeper()
        self.minted(keeper, "vault-a", 10_000, 300)
        redeem_at(keeper, "vault-a", REDEEM_AT, 60)
        keeper.claim_hp_fees("USD")
        data = copy.deepcopy(keeper.to_dict())
        for entry in data["journal"]:
            entry.pop("hp_id", None)
            entry.pop("hp_paid_for_after", None)
        for entry in data["insurance"]["journal"]:
            entry.pop("hp_id", None)
            entry.pop("hp_claimable_for_balance_after", None)
            entry.pop("hp_paid_for_after", None)
        rechain(data["journal"], composed)
        rechain(data["insurance"]["journal"], insurance)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(data))
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.hp_ids("USD"), ())
        self.assertEqual(
            loaded.hp_paid_sats_for("USD"), SHARE_100)
        self.assertEqual(loaded.hp_paid_sats("USD"), SHARE_100)

    def test_backstop_swap_attributes_to_hp(self):
        # The backstop redeem leg settles stability, so a
        # swap's hp_id credits that bucket in the input
        # currency (test_composed_router.py setup: small
        # pool, AMM refuses, backstop executes).
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        keeper = composed.ComposedKeeper(engine.Engine(), pool)
        opened = keeper.open_pool(
            signed(amm_rate=True), stress_fired=False,
            breaker_active=False, now=NOW,
            cl_base_cents=925, cl_quote_cents=1_000,
            cl_range_bps=10, ss_base_cents=925,
            ss_quote_cents=1_000, ss_amplification=100)
        self.assertTrue(opened.applied, opened.failures)
        open_vault(keeper, "in-vault", 1_000_000, currency="EUR")
        mint(keeper, "in-vault", 300)
        open_vault(keeper, "out-vault", 1_070_000)
        result = keeper.swap(
            amm.BASE_TO_QUOTE, 1_000_000,
            input_vault_id="in-vault",
            output_vault_id="out-vault",
            redeem_round=signed_at(REDEEM_AT, offset=60),
            mint_round=signed_at(REDEEM_AT, offset=120),
            stress_fired=False, breaker_active=False,
            now=REDEEM_AT, rate_bps=500, hp_id="hp-swap")
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.route, router.ROUTE_BACKSTOP)
        redeem_entry = next(
            e for e in keeper.insurance_journal
            if e["kind"] == "redeem")
        self.assertEqual(redeem_entry["hp_id"], "hp-swap")
        share = redeem_entry["hp_claimable_sats"]
        self.assertGreater(share, 0)
        # The decided split, from the entry's own fields:
        # remainder + floor-20% fund slice == paid.
        self.assertEqual(
            redeem_entry["fund_from_stability_sats"],
            redeem_entry["stability_paid_sats"] // 5)
        self.assertEqual(
            share + redeem_entry["fund_from_stability_sats"],
            redeem_entry["stability_paid_sats"])
        self.assertEqual(keeper.hp_ids("EUR"), ("hp-swap",))
        self.assertEqual(
            keeper.hp_claimable_sats_for("EUR", "hp-swap"),
            share)
        self.assertEqual(
            keeper.hp_claimable_sats_for("EUR"), 0)
        self.assertEqual(keeper.hp_claimable_sats("EUR"), share)
        self.assertEqual(keeper.journal[-1]["kind"], "swap")
        self.assertEqual(keeper.journal[-1]["hp_id"], "hp-swap")
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(
            loaded.hp_claimable_sats_for("EUR", "hp-swap"),
            share)
        # Forging the composed swap's hedge provider alone
        # fails against the insurance redeem slice.
        data = copy.deepcopy(keeper.to_dict())
        swap = next(e for e in data["journal"]
                    if e["kind"] == "swap")
        swap["hp_id"] = "hp-other"
        rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # The exact legacy shape (no hp_id on either side)
        # loads unchanged, the share unattributed.
        data = copy.deepcopy(keeper.to_dict())
        for entry in data["journal"]:
            if entry["kind"] == "swap":
                entry.pop("hp_id")
        for entry in data["insurance"]["journal"]:
            if entry["kind"] == "redeem":
                entry.pop("hp_id")
                entry.pop("hp_claimable_for_balance_after")
        rechain(data["journal"], composed)
        rechain(data["insurance"]["journal"], insurance)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(data))
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.hp_ids("EUR"), ())
        self.assertEqual(
            loaded.hp_claimable_sats_for("EUR"), share)


if __name__ == "__main__":
    unittest.main()
