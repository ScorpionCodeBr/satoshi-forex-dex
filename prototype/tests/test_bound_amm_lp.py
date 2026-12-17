# Offline tests for LP deposit/withdraw and the LP and
# insurance fee claims exposed through the bound AMM
# (bound_amm.py): genesis holder naming (or locked
# genesis by default), deposit/withdraw/claims delegating
# to the pool and mirroring into the bound journal 1:1,
# atomic refusals booking nothing, fees paid only on
# claim (never on withdraw), the section 10 breaker
# pause on swaps/deposits (test_bound_amm.py),
# forged amounts failing replay even with hashes
# recomputed, and LP transitions and claims between
# routed swaps accounted for by the router's
# journal-prefix replay (the router deliberately exposes
# no deposit/withdraw/claim itself).
#
# Rounds are built and signed exactly as in test_bound_amm.py
# (attestation_v2.build_round_v2 + oracle.sign_round under
# the tier keys): no signing shortcut bypasses
# attestation_v2 validation. Expected share/payout amounts
# are recomputed here from the pre-transition reserves and
# the booked centre with exact Fraction arithmetic, not
# copied from the implementation's outputs.

import copy
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import engine  # noqa: E402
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
EUR_CENTS = 46_296_296   # 500,000 / 1.08 EUR, floored (test_amm.py)
USD_CENTS = 50_000_000   # 500,000 USD
# Keeper carve pinned to 0 in this suite: its subject
# is LP/insurance claim mechanics with hand-computed
# literals from before DECISIONS.md section 14; the
# decided default carve (5% of the LP slice) and the
# keeper bucket/bounty/claim are covered with defaults
# in test_recentre_keeper.py.
TERMS = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
             cl_range_bps=10, ss_base_cents=EUR_CENTS,
             ss_quote_cents=USD_CENTS, ss_amplification=100,
             recentre_keeper_carve_percent=0)
DEPOSIT = (1_000_000, 1_080_100)   # 10,000 EUR + ~equal USD value


def hourly_selection(stress=False, breaker=False):
    if stress and breaker:
        return stress_twap.select_attested_price(
            63_000 * USD, 44_100 * USD, 53_550 * USD, 4_646_250,
            76_500 * USD)
    if stress:
        return stress_twap.select_attested_price(
            BASE, 63_000 * USD, 76_500 * USD, 66_375 * USD, BASE)
    return stress_twap.select_attested_price(
        BASE, 92_000 * USD, 91_000 * USD, None,
        70_000 * USD if breaker else BASE)


def selection(stress=False, breaker=False):
    # amm_rate rounds attest the 5-minute TWAP (whitepaper
    # section 5): same attested price, 300s window. Engine
    # mint/redeem rounds use hourly_selection() unchanged.
    # Same attested price, produced by the real 300s
    # selector over a flat per-minute grid window;
    # selections are spec-shaped and refuse a forged
    # window. Stress/breaker stay the keeper's hourly
    # readings, passed explicitly by callers at booking.
    price = hourly_selection(stress, breaker).attested_price_cents
    end = NOW - (NOW % 60)
    return stress_twap.select_amm_rate(
        [(end - 300 + 60 * i, price) for i in range(6)])


def signed(sel=None, tier="normal", **overrides):
    kwargs = dict(
        selection=sel if sel is not None else selection(),
        twap_end=NOW,
        btc_usd_spot_prices={"coinbase": 90_010.0, "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0, "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                        "bitstamp": 1.0801},
        ecb_date="2026-12-10", threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=NOW)
    kwargs.update(overrides)
    sel = kwargs["selection"]
    if hasattr(sel, "twap_end") \
            and kwargs["twap_end"] != sel.twap_end:
        # A time-shifted amm_rate fixture is a real 300s
        # selector window ending at the requested minute (same
        # flat price); the builder refuses an amm_rate price
        # signed under any window but its own.
        end = kwargs["twap_end"] - (kwargs["twap_end"] % 60)
        sel = stress_twap.select_amm_rate(
            [(end - 300 + 60 * i, sel.attested_price_cents)
             for i in range(6)])
        kwargs.update(selection=sel, twap_end=sel.twap_end)
    rnd, halts = attestation_v2.build_round_v2(**kwargs)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def signed_at_eur_usd_110():
    return signed(
        twap_end=NOW - 60,
        btc_eur_spot_prices={"coinbase": 81_820.0, "kraken": 81_800.0,
                             "bitstamp": 81_810.0},
        eur_usd_prices={"ecb": 1.1055, "kraken": 1.1000,
                        "bitstamp": 1.1001})


def bound(base="EUR", quote="USD"):
    return bound_amm.BoundAmm(
        "pool-eur-usd", base, quote, oracle_set_id=ORACLE_SET_ID,
        tier_pubkeys=TIER_PUBKEYS)


def opened(holder="alice", base="EUR", quote="USD", terms=TERMS):
    pool = bound(base, quote)
    result = pool.open(signed(), stress_fired=False,
                       breaker_active=False, now=NOW,
                       genesis_lp_holder=holder, **terms)
    assert result.applied, result.failures
    return pool


def value_quote_cents(pool, base_cents, quote_cents):
    num, den = pool.oracle_rate
    return Fraction(quote_cents) + Fraction(base_cents * num, den)


def pool_value(pool):
    return value_quote_cents(
        pool,
        pool.cl_reserves[pool.base_currency]
        + pool.ss_reserves[pool.base_currency],
        pool.cl_reserves[pool.quote_currency]
        + pool.ss_reserves[pool.quote_currency])


def expected_minted(pool, base_cents, quote_cents):
    return int(pool.total_shares
               * value_quote_cents(pool, base_cents, quote_cents)
               / pool_value(pool))


def expected_payout(pool, shares):
    total = pool.total_shares
    return tuple(
        pool.cl_reserves[c] * shares // total
        + pool.ss_reserves[c] * shares // total
        for c in (pool.base_currency, pool.quote_currency))


class BoundAmmLpTest(unittest.TestCase):
    # -- genesis holder ------------------------------------------------

    def test_genesis_holder_named_and_shares_recorded(self):
        pool = bound()
        result = pool.open(signed(), stress_fired=False,
                           breaker_active=False, now=NOW,
                           genesis_lp_holder="alice", **TERMS)
        self.assertTrue(result.applied, result.failures)
        expected = int(pool_value(pool))
        self.assertEqual(pool.genesis_lp_holder, "alice")
        self.assertEqual(pool.total_shares, expected)
        self.assertEqual(pool.lp_shares("alice"), expected)
        self.assertEqual(pool.locked_shares, 0)
        self.assertEqual(pool.lp_holders, {"alice": expected})
        self.assertEqual(result.entry["genesis_lp_holder"], "alice")
        self.assertEqual(result.entry["genesis_shares"], expected)

    def test_genesis_locked_by_default(self):
        # Naming no holder keeps the pre-LP-exposure behaviour:
        # genesis shares locked/unowned but counted, so a later
        # deposit is priced against them and no one can
        # withdraw them.
        pool = opened(holder=None)
        self.assertIsNone(pool.genesis_lp_holder)
        self.assertEqual(pool.locked_shares, pool.total_shares)
        self.assertEqual(pool.lp_holders, {})
        self.assertIsNone(pool.journal[0]["genesis_lp_holder"])
        minted = expected_minted(pool, *DEPOSIT)
        result = pool.deposit("bob", *DEPOSIT)
        self.assertEqual(result.shares_minted, minted)
        payout = expected_payout(pool, minted)
        withdrawn = pool.withdraw("bob", minted)
        self.assertEqual(
            (withdrawn.base_payout_cents,
             withdrawn.quote_payout_cents), payout)
        self.assertEqual(pool.lp_holders, {})
        self.assertEqual(pool.locked_shares, pool.total_shares)

    def test_bad_genesis_holder_refused_before_booking(self):
        pool = bound()
        genesis_round = signed()
        for holder in ("", 123, True, 1.5):
            with self.assertRaises(bound_amm.BoundAmmError):
                pool.open(genesis_round, stress_fired=False,
                          breaker_active=False, now=NOW,
                          genesis_lp_holder=holder, **TERMS)
        # Nothing booked, pool unopened, and the same round
        # still books once the terms are well-formed: the
        # pre-check did not burn it.
        self.assertFalse(pool.opened)
        self.assertEqual(len(pool.booking_ledger), 1)  # pin only
        result = pool.open(genesis_round, stress_fired=False,
                           breaker_active=False, now=NOW,
                           genesis_lp_holder="alice", **TERMS)
        self.assertTrue(result.applied, result.failures)

    # -- deposit / withdraw happy paths --------------------------------

    def test_deposit_mirrors_into_bound_journal(self):
        pool = opened()
        bookings_before = len(pool.booking_ledger)
        cl_before = dict(pool.cl_reserves)
        ss_before = dict(pool.ss_reserves)
        minted = expected_minted(pool, *DEPOSIT)
        result = pool.deposit("bob", *DEPOSIT)
        self.assertEqual(result.holder, "bob")
        self.assertEqual(result.shares_minted, minted)
        self.assertEqual(result.holder_shares, minted)
        self.assertEqual(result.total_shares, pool.total_shares)
        self.assertEqual(pool.lp_shares("bob"), minted)
        # Reserves grow by exactly the deposit per currency,
        # split across the sub-pools with legs summing exactly.
        for currency, amount in zip(("EUR", "USD"), DEPOSIT):
            self.assertEqual(
                pool.cl_reserves[currency] - cl_before[currency]
                + pool.ss_reserves[currency] - ss_before[currency],
                amount)
        entry = result.entry
        self.assertEqual(entry["kind"], "deposit")
        self.assertEqual(entry["seq"], result.journal_seq)
        self.assertEqual(entry["pool_journal_seq"], entry["seq"])
        self.assertEqual(entry["cl_base_deposit_cents"]
                         + entry["ss_base_deposit_cents"], DEPOSIT[0])
        self.assertEqual(entry["cl_quote_deposit_cents"]
                         + entry["ss_quote_deposit_cents"],
                         DEPOSIT[1])
        self.assertEqual(pool.journal[-1], entry)
        # No round was presented, so nothing booked.
        self.assertEqual(len(pool.booking_ledger), bookings_before)

    def test_withdraw_pays_exact_slice_and_burns(self):
        pool = opened()
        minted = pool.deposit("bob", *DEPOSIT).shares_minted
        half = minted // 2
        payout = expected_payout(pool, half)
        result = pool.withdraw("bob", half)
        self.assertEqual(
            (result.base_payout_cents, result.quote_payout_cents),
            payout)
        self.assertEqual(result.holder_shares, minted - half)
        self.assertEqual(pool.lp_shares("bob"), minted - half)
        self.assertEqual(result.entry["kind"], "withdraw")
        self.assertEqual(result.entry["pool_journal_seq"],
                         result.entry["seq"])
        # The depositor can exit fully; the genesis holder and
        # her shares are untouched by his exit.
        rest = pool.withdraw("bob", minted - half)
        self.assertEqual(rest.holder_shares, 0)
        self.assertNotIn("bob", pool.lp_holders)
        self.assertEqual(pool.lp_shares("alice"),
                         pool.total_shares)

    def test_genesis_holder_partial_withdraw(self):
        pool = opened()
        shares = pool.total_shares // 10
        payout = expected_payout(pool, shares)
        result = pool.withdraw("alice", shares)
        self.assertEqual(
            (result.base_payout_cents, result.quote_payout_cents),
            payout)
        self.assertEqual(pool.locked_shares, 0)
        self.assertGreater(pool.cl_reserves["EUR"], 0)
        self.assertGreater(pool.ss_reserves["USD"], 0)

    def test_inverse_pair_deposit_withdraw(self):
        terms = dict(TERMS, cl_base_cents=USD_CENTS,
                     cl_quote_cents=EUR_CENTS,
                     ss_base_cents=USD_CENTS,
                     ss_quote_cents=EUR_CENTS)
        pool = opened(base="USD", quote="EUR", terms=terms)
        deposit = (1_080_100, 1_000_000)
        minted = expected_minted(pool, *deposit)
        self.assertEqual(pool.deposit("bob", *deposit).shares_minted,
                         minted)
        payout = expected_payout(pool, minted)
        result = pool.withdraw("bob", minted)
        self.assertEqual(
            (result.base_payout_cents, result.quote_payout_cents),
            payout)

    # -- refusals mutate and book nothing ------------------------------

    def test_unopened_pool_refuses_lp_operations(self):
        pool = bound()
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.deposit("bob", *DEPOSIT)
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.withdraw("bob", 100)
        for read in (lambda: pool.total_shares,
                     lambda: pool.locked_shares,
                     lambda: pool.lp_holders,
                     lambda: pool.genesis_lp_holder,
                     lambda: pool.lp_shares("bob")):
            with self.assertRaises(bound_amm.BoundAmmError):
                read()
        self.assertEqual(len(pool.booking_ledger), 1)  # pin only
        self.assertEqual(pool.journal, [])

    def test_refusals_mutate_and_book_nothing(self):
        pool = opened()
        minted = pool.deposit("bob", *DEPOSIT).shares_minted
        snapshot = copy.deepcopy(pool.to_dict())
        attempts = [
            lambda: pool.deposit("", *DEPOSIT),
            lambda: pool.deposit(123, *DEPOSIT),
            lambda: pool.deposit("bob", True, 100),
            lambda: pool.deposit("bob", 1.5, 100),
            lambda: pool.deposit("bob", -1, 100),
            lambda: pool.deposit("bob", 100, -1),
            lambda: pool.deposit("bob", 0, 0),
            lambda: pool.withdraw("", 100),
            lambda: pool.withdraw("mallory", 100),
            lambda: pool.withdraw("bob", minted + 1),
            lambda: pool.withdraw("bob", True),
            lambda: pool.withdraw("bob", 0),
            lambda: pool.withdraw("bob", -5),
            lambda: pool.withdraw("bob", 1.5),
            # Dust: one share pays zero from every reserve.
            lambda: pool.withdraw("alice", 1),
        ]
        for attempt in attempts:
            with self.assertRaises(bound_amm.BoundAmmError):
                attempt()
            self.assertEqual(pool.to_dict(), snapshot)

    def test_last_lp_full_exit_refused(self):
        # Pool closure / last-LP full exit is not designed:
        # the sole holder withdrawing everything refuses whole.
        pool = opened()
        snapshot = copy.deepcopy(pool.to_dict())
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.withdraw("alice", pool.total_shares)
        self.assertEqual(pool.to_dict(), snapshot)

    # -- interaction with swaps, fees, recentre, breaker ---------------

    def test_fees_never_paid_across_lp_transitions(self):
        pool = opened()
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        fees = pool.fee_balances
        self.assertGreater(fees["USD"], 0)
        minted = pool.deposit("bob", *DEPOSIT).shares_minted
        payout = expected_payout(pool, minted)
        result = pool.withdraw("bob", minted)
        # Payout is exactly the reserve slice: no fee cents in
        # it, and the fee balances did not move.
        self.assertEqual(
            (result.base_payout_cents, result.quote_payout_cents),
            payout)
        self.assertEqual(pool.fee_balances, fees)
        self.assertEqual(result.entry["fee_base_cents"],
                         fees["EUR"])
        self.assertEqual(result.entry["fee_quote_cents"],
                         fees["USD"])

    def test_deposit_after_swap_priced_on_new_reserves(self):
        pool = opened()
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        minted = expected_minted(pool, *DEPOSIT)
        self.assertEqual(pool.deposit("bob", *DEPOSIT).shares_minted,
                         minted)
        # The enlarged pool still swaps, and the swap journals
        # after the deposit in both journals.
        applied = pool.swap(amm.QUOTE_TO_BASE, 1_100_000)
        self.assertEqual(applied.entry["kind"], "swap")
        self.assertEqual(
            [e["kind"] for e in pool.journal],
            ["genesis", "swap", "deposit", "swap"])

    def test_recentre_between_deposit_and_withdraw(self):
        pool = opened()
        minted = pool.deposit("bob", *DEPOSIT).shares_minted
        total_before = pool.total_shares
        result = pool.recentre(signed_at_eur_usd_110(),
                               stress_fired=False,
                               breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        # Re-centring moves reserves, never share counts.
        self.assertEqual(pool.total_shares, total_before)
        self.assertEqual(pool.lp_shares("bob"), minted)
        payout = expected_payout(pool, minted)
        withdrawn = pool.withdraw("bob", minted)
        self.assertEqual(
            (withdrawn.base_payout_cents,
             withdrawn.quote_payout_cents), payout)

    def test_lp_transitions_during_breaker_follow_swap_status_quo(self):
        # Section 10 + audit P0-4: the signed crash round
        # derives the breaker; swaps/deposits pause on the
        # calm centre, withdraw never pauses, and trading
        # resumes once the derived breaker clears.
        pool = opened()
        minted = pool.deposit("bob", *DEPOSIT).shares_minted
        rate_before = pool.oracle_rate
        refused = pool.recentre(
            signed(selection(stress=True, breaker=True)),
            stress_fired=True, breaker_active=True, now=NOW)
        self.assertFalse(refused.applied)
        self.assertEqual(pool.oracle_rate, rate_before)
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.deposit("bob", *DEPOSIT, now=NOW + 60)
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.swap(amm.BASE_TO_QUOTE, 1_000_000, now=NOW + 60)
        payout = expected_payout(pool, minted)
        withdrawn = pool.withdraw("bob", minted)
        self.assertEqual(
            (withdrawn.base_payout_cents,
             withdrawn.quote_payout_cents), payout)
        applied = pool.swap(amm.BASE_TO_QUOTE, 1_000_000,
                            now=NOW + 3601)
        self.assertGreater(applied.net_out_cents, 0)

    # -- journal replay --------------------------------------------------

    def exercised(self):
        pool = opened()
        pool.deposit("bob", *DEPOSIT)
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        pool.withdraw("bob", pool.lp_shares("bob") // 2)
        pool.withdraw("alice", pool.total_shares // 20)
        pool.recentre(signed_at_eur_usd_110(), stress_fired=False,
                      breaker_active=False, now=NOW)
        pool.deposit("carol", 500_000, 550_000)
        return pool

    def test_journals_stay_one_to_one(self):
        pool = self.exercised()
        state = pool.to_dict()
        self.assertEqual(len(state["journal"]),
                         len(state["amm"]["journal"]))
        for entry in state["journal"]:
            self.assertEqual(entry["pool_journal_seq"],
                             entry["seq"])

    def test_round_trip_and_loaded_pool_stays_usable(self):
        pool = self.exercised()
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())
        self.assertEqual(loaded.lp_holders, pool.lp_holders)
        self.assertEqual(loaded.total_shares, pool.total_shares)
        self.assertEqual(loaded.genesis_lp_holder, "alice")
        minted = expected_minted(loaded, *DEPOSIT)
        self.assertEqual(
            loaded.deposit("dave", *DEPOSIT).shares_minted, minted)
        reloaded = bound_amm.BoundAmm.from_dict(loaded.to_dict())
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def rechain(self, data):
        prev = bound_amm.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = bound_amm._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_forged_lp_amounts_fail_load_even_rechained(self):
        forgeries = [
            (1, "shares_minted", 1),
            (1, "cl_base_deposit_cents", 1),
            (1, "holder_shares", 1),
            (3, "base_payout_cents", 1),
            (3, "cl_base_payout_cents", 1),
            (3, "total_shares", -1),
            (0, "genesis_shares", 1),
            (1, "pool_journal_seq", 1),
        ]
        for index, field, delta in forgeries:
            data = copy.deepcopy(self.exercised().to_dict())
            data["journal"][index][field] += delta
            with self.assertRaises(bound_amm.BoundAmmError,
                                   msg=f"{field} forgery loaded"):
                bound_amm.BoundAmm.from_dict(self.rechain(data))

    def test_forged_genesis_holder_fails_load_even_rechained(self):
        # Alice later withdraws genesis shares, so renaming
        # the genesis holder breaks replay of her withdrawal.
        data = copy.deepcopy(self.exercised().to_dict())
        data["journal"][0]["genesis_lp_holder"] = "mallory"
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(self.rechain(data))

    def test_old_genesis_without_holder_field_refused(self):
        # Strict writer shape: a bound journal from before LP
        # exposure, whose genesis entry has no holder/shares
        # fields, does not load.
        for field in ("genesis_lp_holder", "genesis_shares"):
            data = copy.deepcopy(self.exercised().to_dict())
            del data["journal"][0][field]
            with self.assertRaises(bound_amm.BoundAmmError):
                bound_amm.BoundAmm.from_dict(self.rechain(data))

    def test_forged_pool_journal_lp_amount_fails_load(self):
        # Forging inside the stored pool journal alone fails:
        # it no longer equals the replayed pool.
        data = copy.deepcopy(self.exercised().to_dict())
        data["amm"]["journal"][1]["shares_minted"] += 1
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(data)

    # -- router interaction ----------------------------------------------

    def test_lp_transitions_between_routed_swaps_replay(self):
        # The router routes swaps only (no deposit/withdraw/
        # claim on it, by design); LP transitions and fee
        # claims on the bound pool between routed swaps are
        # accounted for by its journal-prefix replay.
        self.assertFalse(hasattr(router.Router, "deposit"))
        self.assertFalse(hasattr(router.Router, "withdraw"))
        self.assertFalse(hasattr(router.Router, "claim_lp_fees"))
        self.assertFalse(
            hasattr(router.Router, "claim_insurance_fees"))
        pool = opened()
        eng = engine.Engine()
        eng.open_vault("in-vault", currency="EUR",
                       mint_cents=1_000_000, user_pubkey=USER_KEY,
                       hp_pubkey=HP_KEY,
                       oracle_set_id=ORACLE_SET_ID,
                       tier_pubkeys=TIER_PUBKEYS)
        minted = eng.mint("in-vault", signed(hourly_selection(),
                                            twap_end=NOW - 300),
                          stress_fired=False, breaker_active=False,
                          now=NOW)
        self.assertTrue(minted.applied, minted.failures)
        eng.open_vault("out-vault", currency="USD",
                       mint_cents=1_070_000, user_pubkey=USER_KEY,
                       hp_pubkey=HP_KEY,
                       oracle_set_id=ORACLE_SET_ID,
                       tier_pubkeys=TIER_PUBKEYS)
        routed = router.Router(pool, eng)

        def swap(twaps):
            return routed.swap(
                amm.BASE_TO_QUOTE, 1_000_000,
                input_vault_id="in-vault",
                output_vault_id="out-vault",
                redeem_round=signed(hourly_selection(),
                                    twap_end=twaps[0]),
                mint_round=signed(hourly_selection(),
                                  twap_end=twaps[1]),
                stress_fired=False, breaker_active=False, now=NOW)

        first = swap((NOW - 60, NOW - 120))
        self.assertTrue(first.applied, first.failures)
        self.assertEqual(first.route, router.ROUTE_AMM)
        # Alice, the genesis holder, claims the LP fees the
        # first routed swap accrued, on the bound pool
        # between the two routed swaps.
        claimable = pool.lp_claimable("alice")
        self.assertGreater(claimable["USD"], 0)
        claim = pool.claim_lp_fees("alice")
        self.assertEqual(
            (claim.base_payout_cents, claim.quote_payout_cents),
            (claimable["EUR"], claimable["USD"]))
        deposit = pool.deposit("bob", *DEPOSIT)
        second = swap((NOW - 180, NOW - 240))
        self.assertTrue(second.applied, second.failures)
        self.assertEqual(second.route, router.ROUTE_AMM)
        # The second swap's recorded bound prefix includes the
        # claim and deposit entries between the two routed
        # swaps, so its quote-time pool state (fee balances
        # after the payout included) rebuilds from the prefix.
        self.assertEqual(second.entry["bound_journal_len"],
                         deposit.journal_seq + 1)
        self.assertEqual(
            [e["kind"] for e in pool.journal],
            ["genesis", "swap", "claim_lp_fees", "deposit",
             "swap"])
        pool.withdraw("bob", deposit.shares_minted // 2)
        loaded = router.Router.from_dict(
            copy.deepcopy(routed.to_dict()))
        self.assertEqual(loaded.to_dict(), routed.to_dict())
        self.assertEqual(loaded.bound_amm.lp_holders,
                         pool.lp_holders)


class BoundAmmClaimsTest(unittest.TestCase):
    # Fixture arithmetic (TERMS pool, alice genesis holder,
    # bob deposits DEPOSIT, then swaps of 1,000,000 base
    # cents and 1,100,000 quote cents): swap fees 540 USD
    # and 509 EUR cents, LP allocation 432 / 407 on the
    # decided 80% split, and pro-rata claimable floored by
    # share fraction -- alice 427 USD / 402 EUR, bob 4 / 4
    # (the missing cents are accumulator dust inside LP
    # outstanding, amm.py).

    def two_holder_pool_with_fees(self):
        pool = opened()
        pool.deposit("bob", *DEPOSIT)
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        pool.swap(amm.QUOTE_TO_BASE, 1_100_000)
        return pool

    def test_claim_pays_claimable_and_mirrors_journal(self):
        pool = self.two_holder_pool_with_fees()
        self.assertEqual(pool.fee_balances,
                         {"EUR": 509, "USD": 540})
        self.assertEqual(pool.lp_claimable("alice"),
                         {"EUR": 402, "USD": 427})
        self.assertEqual(pool.lp_claimable("bob"),
                         {"EUR": 4, "USD": 4})
        bookings_before = len(pool.booking_ledger)
        result = pool.claim_lp_fees("bob")
        self.assertEqual(result.holder, "bob")
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (4, 4))
        self.assertEqual(result.holder_shares,
                         pool.lp_shares("bob"))
        self.assertEqual(result.total_shares, pool.total_shares)
        entry = result.entry
        self.assertEqual(entry["kind"], "claim_lp_fees")
        self.assertEqual(entry["seq"], result.journal_seq)
        self.assertEqual(entry["pool_journal_seq"], entry["seq"])
        self.assertEqual(entry["base_payout_cents"], 4)
        self.assertEqual(entry["quote_payout_cents"], 4)
        self.assertEqual(pool.journal[-1], entry)
        # Fee balances drop by exactly the payout; the
        # insurance slice is untouched, alice's claim is
        # unchanged, and bob's is zeroed.
        self.assertEqual(pool.fee_balances,
                         {"EUR": 505, "USD": 536})
        self.assertEqual(entry["fee_base_cents"], 505)
        self.assertEqual(entry["fee_quote_cents"], 536)
        self.assertEqual(pool.fee_claim_balances, {
            "EUR": {"lp_paid": 4, "lp_outstanding": 403,
                    "insurance_paid": 0,
                    "insurance_outstanding": 102,
                    "protocol_outstanding": 0,
                    "recentre_keeper_allocation": 0,
                    "recentre_keeper_bucket": 0,
                    "recentre_keeper_claimable": 0,
                    "recentre_keeper_paid": 0},
            "USD": {"lp_paid": 4, "lp_outstanding": 428,
                    "insurance_paid": 0,
                    "insurance_outstanding": 108,
                    "protocol_outstanding": 0,
                    "recentre_keeper_allocation": 0,
                    "recentre_keeper_bucket": 0,
                    "recentre_keeper_claimable": 0,
                    "recentre_keeper_paid": 0}})
        self.assertEqual(pool.lp_claimable("bob"),
                         {"EUR": 0, "USD": 0})
        self.assertEqual(pool.lp_claimable("alice"),
                         {"EUR": 402, "USD": 427})
        # No round was presented, so nothing booked.
        self.assertEqual(len(pool.booking_ledger), bookings_before)

    def test_claim_refusals_mutate_and_journal_nothing(self):
        pool = opened()
        pool.deposit("bob", *DEPOSIT)
        # Known holders with no fees yet, a stranger, and
        # malformed holders all refuse; the accessor refuses
        # only the unknown/malformed ones.
        snapshot = copy.deepcopy(pool.to_dict())
        journal_len = len(pool.journal)
        for holder in ("alice", "bob", "mallory", "", 123,
                       True, None):
            with self.assertRaises(bound_amm.BoundAmmError):
                pool.claim_lp_fees(holder)
            self.assertEqual(pool.to_dict(), snapshot)
            self.assertEqual(len(pool.journal), journal_len)
        for holder in ("mallory", "", 123, True, None):
            with self.assertRaises(bound_amm.BoundAmmError):
                pool.lp_claimable(holder)
        self.assertEqual(pool.lp_claimable("alice"),
                         {"EUR": 0, "USD": 0})
        # A second claim after a payout refuses the same way.
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        pool.claim_lp_fees("alice")
        snapshot = copy.deepcopy(pool.to_dict())
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.claim_lp_fees("alice")
        self.assertEqual(pool.to_dict(), snapshot)

    def test_unopened_pool_refuses_claim_and_accessors(self):
        pool = bound()
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.claim_lp_fees("alice")
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.lp_claimable("alice")
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.fee_claim_balances
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.lp_claimable_total
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.lp_unattributed
        self.assertEqual(len(pool.booking_ledger), 1)  # pin only
        self.assertEqual(pool.journal, [])

    def test_claim_after_full_withdraw(self):
        pool = opened()
        minted = pool.deposit("bob", *DEPOSIT).shares_minted
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        claimable = pool.lp_claimable("bob")
        self.assertGreater(claimable["USD"], 0)
        pool.withdraw("bob", minted)
        self.assertEqual(pool.lp_shares("bob"), 0)
        # The accrued claim survives the full exit and pays
        # out with zero shares held.
        self.assertEqual(pool.lp_claimable("bob"), claimable)
        result = pool.claim_lp_fees("bob")
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents),
            (claimable["EUR"], claimable["USD"]))
        self.assertEqual(result.holder_shares, 0)
        self.assertEqual(pool.lp_claimable("bob"),
                         {"EUR": 0, "USD": 0})

    def test_locked_genesis_portion_stays_stranded(self):
        # Genesis locked: bob accrues only his share fraction
        # of the LP allocation; the locked portion stays in
        # LP outstanding after his claim.
        pool = opened(holder=None)
        pool.deposit("bob", *DEPOSIT)
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        claimable = pool.lp_claimable("bob")
        lp_allocation = pool.fee_split_balances["USD"]["lp"]
        self.assertGreater(claimable["USD"], 0)
        self.assertLess(claimable["USD"], lp_allocation)
        result = pool.claim_lp_fees("bob")
        self.assertEqual(result.quote_payout_cents,
                         claimable["USD"])
        claims = pool.fee_claim_balances["USD"]
        self.assertEqual(claims["lp_paid"], claimable["USD"])
        self.assertGreater(claims["lp_outstanding"], 0)

    def test_lp_claimable_total_and_unattributed_mirror(self):
        # Fixture: alice 402/427 + bob 4/4 claimable, LP
        # outstanding 407/432, so 1 cent per currency is
        # accumulator dust unattributed to any holder.
        pool = self.two_holder_pool_with_fees()
        self.assertEqual(pool.lp_claimable_total,
                         {"EUR": 406, "USD": 431})
        self.assertEqual(pool.lp_unattributed,
                         {"EUR": 1, "USD": 1})
        for currency in ("EUR", "USD"):
            self.assertEqual(
                pool.fee_claim_balances[currency]
                ["lp_outstanding"],
                pool.lp_claimable_total[currency]
                + pool.lp_unattributed[currency], currency)
        # Bob exits fully and claims: the total drops by
        # exactly his payout, the dust stays unattributed,
        # and reading the views journals nothing.
        journal_len = len(pool.journal)
        pool.withdraw("bob", pool.lp_shares("bob"))
        self.assertNotIn("bob", pool.lp_holders)
        self.assertEqual(pool.lp_claimable_total,
                         {"EUR": 406, "USD": 431})
        pool.claim_lp_fees("bob")
        self.assertEqual(pool.lp_claimable_total,
                         {"EUR": 402, "USD": 427})
        self.assertEqual(pool.lp_unattributed,
                         {"EUR": 1, "USD": 1})
        self.assertEqual(len(pool.journal), journal_len + 2)
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.lp_claimable_total,
                         pool.lp_claimable_total)
        self.assertEqual(loaded.lp_unattributed,
                         pool.lp_unattributed)

    def test_claim_during_breaker_follows_swap_status_quo(self):
        # Deliberate (bound_amm.py header): no claim gate is
        # invented -- a claim only pays fees already accrued,
        # so refusing it during a breaker would trap earned
        # fees; the swap-pause decision stays the owner's.
        pool = opened()
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        refused = pool.recentre(
            signed(selection(stress=True, breaker=True)),
            stress_fired=True, breaker_active=True, now=NOW)
        self.assertFalse(refused.applied)
        claimable = pool.lp_claimable("alice")
        result = pool.claim_lp_fees("alice")
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents),
            (claimable["EUR"], claimable["USD"]))

    def exercised(self):
        pool = self.two_holder_pool_with_fees()
        pool.claim_lp_fees("bob")
        pool.withdraw("bob", pool.lp_shares("bob"))
        pool.swap(amm.BASE_TO_QUOTE, 500_000)
        return pool

    def test_round_trip_and_loaded_pool_stays_usable(self):
        pool = self.exercised()
        state = pool.to_dict()
        self.assertEqual(len(state["journal"]),
                         len(state["amm"]["journal"]))
        for entry in state["journal"]:
            self.assertEqual(entry["pool_journal_seq"],
                             entry["seq"])
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(state))
        self.assertEqual(loaded.to_dict(), state)
        self.assertEqual(loaded.lp_claimable("alice"),
                         pool.lp_claimable("alice"))
        self.assertEqual(loaded.fee_claim_balances,
                         pool.fee_claim_balances)
        result = loaded.claim_lp_fees("alice")
        self.assertGreater(result.quote_payout_cents, 0)
        reloaded = bound_amm.BoundAmm.from_dict(loaded.to_dict())
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def rechain(self, data):
        prev = bound_amm.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = bound_amm._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_forged_claim_fails_load_even_rechained(self):
        # Journal: genesis, deposit, swap, swap, claim, ...
        forgeries = [
            (4, "base_payout_cents", 1),
            (4, "quote_payout_cents", 1),
            (4, "fee_base_cents", -1),
            (4, "fee_quote_cents", -1),
            (4, "holder_shares", 1),
            (4, "total_shares", -1),
            (4, "pool_journal_seq", 1),
        ]
        for index, field, delta in forgeries:
            data = copy.deepcopy(self.exercised().to_dict())
            self.assertEqual(data["journal"][index]["kind"],
                             "claim_lp_fees")
            data["journal"][index][field] += delta
            with self.assertRaises(bound_amm.BoundAmmError,
                                   msg=f"{field} forgery loaded"):
                bound_amm.BoundAmm.from_dict(self.rechain(data))
        # Forged claimant: alice's claimable differs from
        # bob's payout, so replay recomputes a different
        # entry and the label fails.
        data = copy.deepcopy(self.exercised().to_dict())
        data["journal"][4]["holder"] = "alice"
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(self.rechain(data))
        # Forging inside the stored pool journal alone fails:
        # it no longer equals the replayed pool.
        data = copy.deepcopy(self.exercised().to_dict())
        data["amm"]["journal"][4]["quote_payout_cents"] += 1
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(data)


class BoundAmmInsuranceClaimsTest(unittest.TestCase):
    # Same fixture arithmetic as BoundAmmClaimsTest: fees
    # EUR 509 / USD 540, insurance allocation 102 / 108 on
    # the decided 20% split (remainder to insurance).

    def two_holder_pool_with_fees(self):
        pool = opened()
        pool.deposit("bob", *DEPOSIT)
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        pool.swap(amm.QUOTE_TO_BASE, 1_100_000)
        return pool

    def test_claim_pays_outstanding_and_mirrors_journal(self):
        pool = self.two_holder_pool_with_fees()
        self.assertEqual(pool.insurance_claimable,
                         {"EUR": 102, "USD": 108})
        lp_before = {h: pool.lp_claimable(h)
                     for h in ("alice", "bob")}
        bookings_before = len(pool.booking_ledger)
        result = pool.claim_insurance_fees()
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (102, 108))
        self.assertEqual(
            result.base_insurance_allocation_cents, 102)
        self.assertEqual(
            result.quote_insurance_allocation_cents, 108)
        entry = result.entry
        self.assertEqual(entry["kind"],
                         "claim_insurance_fees")
        self.assertEqual(entry["seq"], result.journal_seq)
        self.assertEqual(entry["pool_journal_seq"],
                         entry["seq"])
        self.assertEqual(pool.journal[-1], entry)
        # Fee balances drop by exactly the payout; LP
        # claims are untouched and nothing booked.
        self.assertEqual(pool.fee_balances,
                         {"EUR": 509 - 102, "USD": 540 - 108})
        self.assertEqual(entry["fee_base_cents"], 407)
        self.assertEqual(entry["fee_quote_cents"], 432)
        self.assertEqual(
            {h: pool.lp_claimable(h) for h in ("alice", "bob")},
            lp_before)
        self.assertEqual(pool.insurance_claimable,
                         {"EUR": 0, "USD": 0})
        claims = pool.fee_claim_balances
        self.assertEqual(claims["EUR"]["insurance_paid"], 102)
        self.assertEqual(
            claims["EUR"]["insurance_outstanding"], 0)
        self.assertEqual(claims["USD"]["insurance_paid"], 108)
        self.assertEqual(
            claims["USD"]["insurance_outstanding"], 0)
        self.assertEqual(len(pool.booking_ledger),
                         bookings_before)

    def test_zero_second_and_unopened_refuse_atomically(self):
        pool = opened()
        snapshot = copy.deepcopy(pool.to_dict())
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.claim_insurance_fees()
        self.assertEqual(pool.to_dict(), snapshot)
        self.assertEqual(pool.insurance_claimable,
                         {"EUR": 0, "USD": 0})
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        pool.claim_insurance_fees()
        snapshot = copy.deepcopy(pool.to_dict())
        journal_len = len(pool.journal)
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.claim_insurance_fees()
        self.assertEqual(pool.to_dict(), snapshot)
        self.assertEqual(len(pool.journal), journal_len)
        unopened = bound()
        with self.assertRaises(bound_amm.BoundAmmError):
            unopened.claim_insurance_fees()
        with self.assertRaises(bound_amm.BoundAmmError):
            unopened.insurance_claimable
        self.assertEqual(len(unopened.booking_ledger), 1)
        self.assertEqual(unopened.journal, [])

    def test_interleaved_with_lp_claim_and_increment(self):
        pool = self.two_holder_pool_with_fees()
        pool.claim_lp_fees("bob")
        self.assertEqual(pool.insurance_claimable,
                         {"EUR": 102, "USD": 108})
        result = pool.claim_insurance_fees()
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (102, 108))
        self.assertEqual(pool.lp_claimable("alice"),
                         {"EUR": 402, "USD": 427})
        # New fees accrue a fresh increment only.
        pool.swap(amm.BASE_TO_QUOTE, 500_000)
        expected = {
            currency: pool.fee_split_balances[currency]
            ["insurance"]
            - pool.fee_claim_balances[currency]
            ["insurance_paid"]
            for currency in ("EUR", "USD")}
        self.assertEqual(expected["EUR"], 0)
        self.assertGreater(expected["USD"], 0)
        result = pool.claim_insurance_fees()
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents),
            (expected["EUR"], expected["USD"]))
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())
        self.assertEqual(loaded.fee_claim_balances,
                         pool.fee_claim_balances)
        self.assertEqual(loaded.insurance_claimable,
                         {"EUR": 0, "USD": 0})

    def exercised(self):
        pool = self.two_holder_pool_with_fees()
        pool.claim_insurance_fees()
        pool.claim_lp_fees("bob")
        pool.swap(amm.BASE_TO_QUOTE, 500_000)
        return pool

    def rechain(self, data):
        prev = bound_amm.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = bound_amm._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_forged_insurance_claim_fails_even_rechained(self):
        # Journal: genesis, deposit, swap, swap, insurance
        # claim, LP claim, swap.
        for field, delta in (
                ("base_payout_cents", 1),
                ("quote_payout_cents", 1),
                ("base_insurance_allocation_cents", 1),
                ("quote_insurance_allocation_cents", -1),
                ("fee_base_cents", -1),
                ("fee_quote_cents", -1),
                ("pool_journal_seq", 1)):
            data = copy.deepcopy(self.exercised().to_dict())
            self.assertEqual(data["journal"][4]["kind"],
                             "claim_insurance_fees")
            data["journal"][4][field] += delta
            with self.assertRaises(
                    bound_amm.BoundAmmError,
                    msg=f"{field} forgery loaded"):
                bound_amm.BoundAmm.from_dict(self.rechain(data))
        # Forging inside the stored pool journal alone
        # fails: it no longer equals the replayed pool.
        data = copy.deepcopy(self.exercised().to_dict())
        data["amm"]["journal"][4]["quote_payout_cents"] += 1
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(data)

    def test_claim_due_judge_advisory_and_no_gate(self):
        # Section 16: insurance_claim_due judges the
        # cadence advisedly (10,000 quote cents of
        # claimable value at the centre rate, or a
        # 30-day-old unclaimed accrual) and gates nothing.
        pool = self.two_holder_pool_with_fees()
        self.assertEqual(pool.insurance_claimable,
                         {"EUR": 102, "USD": 108})
        snapshot = copy.deepcopy(pool.to_dict())
        judgement = pool.insurance_claim_due()
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(judgement.threshold_quote_cents,
                         10_000)
        # Value recomputed from the booked centre rate:
        # 108 USD cents plus 102 EUR cents at that rate,
        # floored -- about 218, far below the threshold.
        num, den = pool.oracle_rate
        expected_value = 108 + 102 * num // den
        self.assertEqual(
            judgement.claimable_value_quote_cents,
            expected_value)
        self.assertGreater(expected_value, 200)
        self.assertLess(expected_value, 300)
        # Age backstop: 30 days is 2,592,000 seconds.
        self.assertEqual(
            pool.insurance_claim_due(
                unclaimed_age_seconds=2_591_999).reason,
            "not_due")
        aged = pool.insurance_claim_due(
            unclaimed_age_seconds=2_592_000)
        self.assertTrue(aged.due)
        self.assertEqual(aged.reason, "max_age")
        # Judging journals and mutates nothing; a malformed
        # age refuses the same way.
        for bad_age in (-1, True, 2_592_000.0):
            with self.assertRaises(bound_amm.BoundAmmError):
                pool.insurance_claim_due(
                    unclaimed_age_seconds=bad_age)
        self.assertEqual(pool.to_dict(), snapshot)
        # No enforcement gate: the below-threshold claim
        # still applies, unpaid, exactly as before.
        result = pool.claim_insurance_fees()
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (102, 108))
        # After the claim, zero is never due, however old.
        judgement = pool.insurance_claim_due(
            unclaimed_age_seconds=10 * 2_592_000)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "zero")
        # An unopened pool refuses to judge.
        with self.assertRaises(bound_amm.BoundAmmError):
            bound().insurance_claim_due()

    def test_old_journal_without_insurance_claim_loads(self):
        pool = self.two_holder_pool_with_fees()
        pool.claim_lp_fees("bob")
        data = pool.to_dict()
        self.assertNotIn(
            "claim_insurance_fees",
            [e["kind"] for e in data["journal"]])
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(data))
        self.assertEqual(loaded.to_dict(), data)
        self.assertEqual(loaded.insurance_claimable,
                         {"EUR": 102, "USD": 108})
        result = loaded.claim_insurance_fees()
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (102, 108))


if __name__ == "__main__":
    unittest.main()
