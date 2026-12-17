# Offline tests for LP deposit/withdraw and the LP and
# insurance fee claims exposed through the composed
# keeper (composed.py): genesis holder pass-through on
# open_pool (locked genesis by default),
# deposit/withdraw/claims delegating to the bound layer
# and journaled by slice, refusals mutating and recording
# nothing, fees paid only on claim (never on withdraw),
# forged amounts failing replay even with hashes
# recomputed, bypass claims failing load, and LP
# transitions and claims interleaved with composed AMM
# swaps accounted for exactly (the router deliberately
# exposes no deposit/withdraw/claim itself).
#
# Rounds are built and signed exactly as in
# test_composed_router.py (attestation_v2.build_round_v2 +
# oracle.sign_round under the tier keys): no signing
# shortcut bypasses validation. Expected share/payout
# amounts are recomputed here from the bound journal's
# recorded reserves and genesis rate with exact Fraction
# arithmetic, not copied from the implementation's outputs.

import copy
import datetime
import sys
import unittest
from fractions import Fraction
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
RATE = 500  # explicit caller rate, inside [100, 800]
EUR_CENTS = 46_296_296   # 500,000 / 1.08 EUR, floored (test_amm.py)
USD_CENTS = 50_000_000   # 500,000 USD
TERMS = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
             cl_range_bps=10, ss_base_cents=EUR_CENTS,
             ss_quote_cents=USD_CENTS, ss_amplification=100)
DEPOSIT = (1_000_000, 1_080_100)   # 10,000 EUR + ~equal USD value
AMOUNT = 1_000_000       # 10,000.00 SATEUR, the input vault size
OUT_MINT = 1_070_000     # 10,700.00 SATUSD output vault size
SWAP_AT = NOW + 30 * DAY


def signed(price_cents=BASE, tier="normal", twap_end=NOW, now=NOW,
           ecb_date="2026-12-10", amm=False):
    """A calm signed round attesting exactly price_cents."""
    selection = stress_twap.select_attested_price(
        price_cents, price_cents, price_cents, None, price_cents)
    if amm:  # amm_rate: 5-minute TWAP (whitepaper s.5)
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


def signed_at(epoch, offset=60):
    ecb_date = datetime.datetime.fromtimestamp(
        epoch, datetime.timezone.utc).date().isoformat()
    return signed(twap_end=epoch - offset, now=epoch,
                  ecb_date=ecb_date)


def make_keeper(holder="alice", open_pool=True, with_pool=True,
                mint_vault=False):
    pool = bound_amm.BoundAmm(
        "pool-eur-usd", "EUR", "USD",
        oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS) \
        if with_pool else None
    keeper = composed.ComposedKeeper(engine.Engine(), pool)
    if open_pool:
        opened = keeper.open_pool(
            signed(amm=True), stress_fired=False, breaker_active=False,
            now=NOW, genesis_lp_holder=holder, **TERMS)
        assert opened.applied, opened.failures
    if mint_vault:
        for vault_id, currency, mint_cents in (
                ("in-vault", "EUR", AMOUNT),
                ("out-vault", "USD", OUT_MINT)):
            keeper.engine.open_vault(
                vault_id, currency=currency,
                mint_cents=mint_cents, user_pubkey=USER_KEY,
                hp_pubkey=HP_KEY, oracle_set_id=ORACLE_SET_ID,
                tier_pubkeys=TIER_PUBKEYS)
        minted = keeper.mint(
            "in-vault", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        assert minted.applied, minted.failures
    return keeper


def swap_kwargs(now=SWAP_AT):
    return dict(
        input_vault_id="in-vault", output_vault_id="out-vault",
        redeem_round=signed_at(now, offset=60),
        mint_round=signed_at(now, offset=120),
        stress_fired=False, breaker_active=False, now=now,
        rate_bps=RATE)


def expected_minted(keeper, base_cents, quote_cents):
    """Shares for a deposit, recomputed from the bound
    journal: genesis rate, last recorded reserves, total
    shares before the deposit."""
    journal = keeper.bound_journal
    num = journal[0]["oracle_rate_num"]
    den = journal[0]["oracle_rate_den"]
    last = journal[-1]
    pool_value = Fraction(
        last["cl_quote_cents"] + last["ss_quote_cents"]) \
        + Fraction((last["cl_base_cents"]
                    + last["ss_base_cents"]) * num, den)
    deposit_value = Fraction(quote_cents) \
        + Fraction(base_cents * num, den)
    return int(keeper.pool_total_shares() * deposit_value
               / pool_value)


def expected_payout(keeper, shares):
    last = keeper.bound_journal[-1]
    total = keeper.pool_total_shares()
    return tuple(
        last[f"cl_{side}_cents"] * shares // total
        + last[f"ss_{side}_cents"] * shares // total
        for side in ("base", "quote"))


class ComposedLpTest(unittest.TestCase):
    def test_genesis_holder_pass_through(self):
        keeper = make_keeper(holder="alice")
        entry = keeper.journal[-1]
        self.assertEqual(entry["kind"], "pool_open")
        self.assertEqual(entry["genesis_lp_holder"], "alice")
        self.assertGreater(entry["genesis_shares"], 0)
        self.assertEqual(keeper.pool_genesis_lp_holder(), "alice")
        self.assertEqual(keeper.pool_lp_shares("alice"),
                         entry["genesis_shares"])
        self.assertEqual(keeper.pool_total_shares(),
                         entry["genesis_shares"])
        self.assertEqual(keeper.pool_locked_shares(), 0)
        self.assertEqual(keeper.pool_lp_holders(),
                         {"alice": entry["genesis_shares"]})
        self.assertEqual(keeper.pool_lp_shares("nobody"), 0)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.pool_genesis_lp_holder(), "alice")

    def test_genesis_locked_by_default_unchanged(self):
        keeper = make_keeper(holder=None)
        entry = keeper.journal[-1]
        self.assertIsNone(entry["genesis_lp_holder"])
        self.assertGreater(entry["genesis_shares"], 0)
        self.assertIsNone(keeper.pool_genesis_lp_holder())
        self.assertEqual(keeper.pool_locked_shares(),
                         keeper.pool_total_shares())
        self.assertEqual(keeper.pool_lp_holders(), {})
        # A later depositor owns only the minted shares; the
        # locked genesis shares stay unowned.
        result = keeper.deposit_pool("bob", *DEPOSIT)
        self.assertEqual(keeper.pool_lp_holders(),
                         {"bob": result.shares_minted})
        self.assertEqual(
            keeper.pool_locked_shares(),
            keeper.pool_total_shares() - result.shares_minted)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_bad_genesis_holder_refused_before_booking(self):
        keeper = make_keeper(open_pool=False)
        for bad in ("", 123, True, ["alice"]):
            with self.assertRaises(composed.ComposedError):
                keeper.open_pool(
                    signed(amm=True), stress_fired=False,
                    breaker_active=False, now=NOW,
                    genesis_lp_holder=bad, **TERMS)
        self.assertEqual(keeper.journal, [])
        self.assertFalse(keeper.pool_opened)
        # The round was not burned: the same round still opens.
        opened = keeper.open_pool(
            signed(amm=True), stress_fired=False, breaker_active=False,
            now=NOW, genesis_lp_holder="alice", **TERMS)
        self.assertTrue(opened.applied, opened.failures)

    def test_deposit_withdraw_happy_path_and_journal_mirror(self):
        keeper = make_keeper(holder="alice")
        minted_expected = expected_minted(keeper, *DEPOSIT)
        result = keeper.deposit_pool("bob", *DEPOSIT)
        self.assertEqual(result.shares_minted, minted_expected)
        self.assertEqual(result.holder_shares, minted_expected)
        self.assertEqual(keeper.pool_lp_shares("bob"),
                         minted_expected)
        entry = keeper.journal[-1]
        bound_entry = keeper.bound_journal[-1]
        self.assertEqual(entry["kind"], "pool_deposit")
        self.assertEqual(entry["bound_journal_seq"],
                         bound_entry["seq"])
        self.assertEqual(entry["bound_len_after"]
                         - entry["bound_len_before"], 1)
        self.assertEqual(entry["router_len_after"],
                         entry["router_len_before"])
        self.assertEqual(entry["insurance_len_after"],
                         entry["insurance_len_before"])
        for field in ("holder", "base_cents", "quote_cents",
                      "shares_minted", "holder_shares",
                      "total_shares"):
            self.assertEqual(entry[field], bound_entry[field])

        shares = minted_expected // 2
        payout_expected = expected_payout(keeper, shares)
        fees_before = keeper.pool_fee_balances()
        withdrawn = keeper.withdraw_pool("bob", shares)
        self.assertEqual(
            (withdrawn.base_payout_cents,
             withdrawn.quote_payout_cents), payout_expected)
        self.assertEqual(keeper.pool_lp_shares("bob"),
                         minted_expected - shares)
        # Fees are never paid on withdraw (the accrued LP
        # fee claim is separate, claimed through
        # claim_pool_lp_fees).
        self.assertEqual(keeper.pool_fee_balances(), fees_before)
        entry = keeper.journal[-1]
        bound_entry = keeper.bound_journal[-1]
        self.assertEqual(entry["kind"], "pool_withdraw")
        self.assertEqual(entry["bound_journal_seq"],
                         bound_entry["seq"])
        for field in ("holder", "shares", "base_payout_cents",
                      "quote_payout_cents", "holder_shares",
                      "total_shares"):
            self.assertEqual(entry[field], bound_entry[field])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        # The loaded keeper stays usable for LP transitions.
        again = loaded.deposit_pool("carol", *DEPOSIT)
        self.assertGreater(again.shares_minted, 0)
        reloaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(loaded.to_dict()))
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def test_refusals_mutate_and_record_nothing(self):
        keeper = make_keeper(holder="alice")
        keeper.deposit_pool("bob", *DEPOSIT)
        before = keeper.to_dict()
        refusals = [
            lambda: keeper.deposit_pool("", *DEPOSIT),
            lambda: keeper.deposit_pool("bob", 0, 0),
            lambda: keeper.deposit_pool("bob", -1, DEPOSIT[1]),
            lambda: keeper.deposit_pool("bob", DEPOSIT[0], 1.5),
            lambda: keeper.withdraw_pool("nobody", 1),
            lambda: keeper.withdraw_pool("bob", 0),
            lambda: keeper.withdraw_pool(
                "bob", keeper.pool_lp_shares("bob") + 1),
            lambda: keeper.withdraw_pool("alice", -5),
        ]
        for refuse in refusals:
            with self.assertRaises(composed.ComposedError):
                refuse()
            self.assertEqual(keeper.to_dict(), before)

    def test_no_pool_and_unopened_pool_refuse_lp(self):
        keeper = make_keeper(with_pool=False, open_pool=False)
        for call in (lambda: keeper.deposit_pool("bob", *DEPOSIT),
                     lambda: keeper.withdraw_pool("bob", 1),
                     lambda: keeper.pool_lp_shares("bob"),
                     lambda: keeper.pool_total_shares(),
                     lambda: keeper.pool_genesis_lp_holder()):
            with self.assertRaises(composed.ComposedError):
                call()
        self.assertEqual(keeper.journal, [])
        keeper = make_keeper(open_pool=False)
        before = keeper.to_dict()
        for call in (lambda: keeper.deposit_pool("bob", *DEPOSIT),
                     lambda: keeper.withdraw_pool("bob", 1),
                     lambda: keeper.pool_lp_holders()):
            with self.assertRaises(composed.ComposedError):
                call()
        self.assertEqual(keeper.to_dict(), before)

    def test_lp_interleaved_with_composed_swaps(self):
        keeper = make_keeper(holder="alice", mint_vault=True)
        keeper.deposit_pool("bob", *DEPOSIT)
        first = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                            **swap_kwargs(SWAP_AT))
        self.assertTrue(first.applied, first.failures)
        self.assertEqual(first.route, router.ROUTE_AMM)
        fees_after_swap = keeper.pool_fee_balances()
        self.assertGreater(fees_after_swap["USD"], 0)
        shares = keeper.pool_lp_shares("bob") // 2
        payout_expected = expected_payout(keeper, shares)
        withdrawn = keeper.withdraw_pool("bob", shares)
        self.assertEqual(
            (withdrawn.base_payout_cents,
             withdrawn.quote_payout_cents), payout_expected)
        # The swap fee stayed in the pool across the
        # withdraw: allocated as claims, paid only on an
        # LP fee claim.
        self.assertEqual(keeper.pool_fee_balances(),
                         fees_after_swap)
        second = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs(SWAP_AT + DAY))
        self.assertTrue(second.applied, second.failures)
        self.assertEqual(second.route, router.ROUTE_AMM)
        self.assertEqual(
            [e["kind"] for e in keeper.journal],
            ["pool_open", "mint", "pool_deposit", "swap",
             "pool_withdraw", "swap"])
        self.assertEqual(
            [e["kind"] for e in keeper.bound_journal],
            ["genesis", "deposit", "swap", "withdraw", "swap"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.pool_lp_shares("bob"),
                         keeper.pool_lp_shares("bob"))

    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    def test_forged_lp_amounts_fail_load_even_rechained(self):
        keeper = make_keeper(holder="alice")
        keeper.deposit_pool("bob", *DEPOSIT)
        keeper.withdraw_pool(
            "bob", keeper.pool_lp_shares("bob") // 2)
        kinds = [e["kind"] for e in keeper.journal]
        for kind, field in (
                ("pool_open", "genesis_shares"),
                ("pool_deposit", "shares_minted"),
                ("pool_deposit", "total_shares"),
                ("pool_withdraw", "base_payout_cents"),
                ("pool_withdraw", "quote_payout_cents"),
                ("pool_withdraw", "holder_shares")):
            data = copy.deepcopy(keeper.to_dict())
            index = kinds.index(kind)
            data["journal"][index][field] += 1
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=f"{kind} {field}"):
                composed.ComposedKeeper.from_dict(data)
        # Forged genesis holder.
        data = copy.deepcopy(keeper.to_dict())
        data["journal"][0]["genesis_lp_holder"] = "mallory"
        self.rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Forged bound-journal deposit amount: the bound
        # loader recomputes it from the pool replay.
        data = copy.deepcopy(keeper.to_dict())
        bound_journal = data["router"]["bound_amm"]["journal"]
        deposit = next(e for e in bound_journal
                       if e["kind"] == "deposit")
        deposit["shares_minted"] += 1
        self.rechain(bound_journal, bound_amm)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_bypass_lp_transition_fails_load(self):
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID, tier_pubkeys=TIER_PUBKEYS)
        keeper = composed.ComposedKeeper(engine.Engine(), pool)
        opened = keeper.open_pool(
            signed(amm=True), stress_fired=False, breaker_active=False,
            now=NOW, genesis_lp_holder="alice", **TERMS)
        assert opened.applied, opened.failures
        # Deposit through the retained pool reference,
        # bypassing the composed journal.
        pool.deposit("bob", *DEPOSIT)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))


class ComposedClaimsTest(unittest.TestCase):
    def keeper_with_fees(self):
        keeper = make_keeper(holder="alice", mint_vault=True)
        keeper.deposit_pool("bob", *DEPOSIT)
        swapped = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                              **swap_kwargs(SWAP_AT))
        assert swapped.applied, swapped.failures
        assert swapped.route == router.ROUTE_AMM
        return keeper

    def test_claim_happy_path_journaled_by_slice(self):
        keeper = self.keeper_with_fees()
        # Pro-rata expectation recomputed from the split
        # allocation and share counts (accumulator dust may
        # leave the claimable a cent below the floored
        # fraction, amm.py).
        lp_allocation = keeper.pool_fee_split_balances()[
            "USD"]["lp"]
        expected_bob = lp_allocation \
            * keeper.pool_lp_shares("bob") \
            // keeper.pool_total_shares()
        claimable = keeper.pool_lp_claimable("bob")
        self.assertIn(claimable["USD"],
                      (expected_bob, expected_bob - 1))
        self.assertGreater(claimable["USD"], 0)
        fees_before = keeper.pool_fee_balances()
        result = keeper.claim_pool_lp_fees("bob")
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents),
            (claimable["EUR"], claimable["USD"]))
        self.assertEqual(result.holder_shares,
                         keeper.pool_lp_shares("bob"))
        self.assertEqual(result.total_shares,
                         keeper.pool_total_shares())
        entry = keeper.journal[-1]
        bound_entry = keeper.bound_journal[-1]
        self.assertEqual(entry["kind"], "pool_claim_lp_fees")
        self.assertEqual(bound_entry["kind"], "claim_lp_fees")
        self.assertEqual(entry["bound_journal_seq"],
                         bound_entry["seq"])
        self.assertEqual(entry["bound_len_after"]
                         - entry["bound_len_before"], 1)
        self.assertEqual(entry["router_len_after"],
                         entry["router_len_before"])
        self.assertEqual(entry["insurance_len_after"],
                         entry["insurance_len_before"])
        for field in ("holder", "base_payout_cents",
                      "quote_payout_cents", "holder_shares",
                      "total_shares"):
            self.assertEqual(entry[field], bound_entry[field])
        # Fee balances drop by exactly the payout, the
        # insurance slice stays outstanding, and bob's
        # claim zeroes while alice's is untouched.
        self.assertEqual(keeper.pool_fee_balances(), {
            "EUR": fees_before["EUR"]
            - result.base_payout_cents,
            "USD": fees_before["USD"]
            - result.quote_payout_cents})
        claims = keeper.pool_fee_claim_balances()["USD"]
        self.assertEqual(claims["lp_paid"],
                         result.quote_payout_cents)
        self.assertEqual(
            claims["insurance_outstanding"],
            keeper.pool_fee_split_balances()["USD"]["insurance"])
        self.assertEqual(keeper.pool_lp_claimable("bob"),
                         {"EUR": 0, "USD": 0})
        self.assertGreater(
            keeper.pool_lp_claimable("alice")["USD"], 0)
        # A claim between composed swaps is accounted for
        # exactly, and the whole state round-trips.
        second = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs(SWAP_AT + DAY))
        self.assertTrue(second.applied, second.failures)
        self.assertEqual(second.route, router.ROUTE_AMM)
        self.assertEqual(
            [e["kind"] for e in keeper.journal],
            ["pool_open", "mint", "pool_deposit", "swap",
             "pool_claim_lp_fees", "swap"])
        self.assertEqual(
            [e["kind"] for e in keeper.bound_journal],
            ["genesis", "deposit", "swap", "claim_lp_fees",
             "swap"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.pool_lp_claimable("alice"),
                         keeper.pool_lp_claimable("alice"))
        self.assertEqual(loaded.pool_fee_claim_balances(),
                         keeper.pool_fee_claim_balances())

    def test_claim_refusals_mutate_and_record_nothing(self):
        keeper = make_keeper(holder="alice")
        keeper.deposit_pool("bob", *DEPOSIT)
        before = keeper.to_dict()
        # Known holders with no fees yet, a stranger, and
        # malformed holders all refuse.
        for holder in ("alice", "bob", "mallory", "", 123,
                       True, None):
            with self.assertRaises(composed.ComposedError):
                keeper.claim_pool_lp_fees(holder)
            self.assertEqual(keeper.to_dict(), before)
        for holder in ("mallory", "", 123, True, None):
            with self.assertRaises(composed.ComposedError):
                keeper.pool_lp_claimable(holder)
        self.assertEqual(keeper.pool_lp_claimable("alice"),
                         {"EUR": 0, "USD": 0})
        # A second claim after a payout refuses the same way.
        keeper = self.keeper_with_fees()
        keeper.claim_pool_lp_fees("alice")
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.claim_pool_lp_fees("alice")
        self.assertEqual(keeper.to_dict(), before)

    def test_no_pool_and_unopened_pool_refuse_claim(self):
        keeper = make_keeper(with_pool=False, open_pool=False)
        for call in (lambda: keeper.claim_pool_lp_fees("bob"),
                     lambda: keeper.pool_lp_claimable("bob"),
                     lambda: keeper.pool_lp_claimable_total(),
                     lambda: keeper.pool_lp_unattributed(),
                     lambda: keeper.pool_fee_claim_balances()):
            with self.assertRaises(composed.ComposedError):
                call()
        self.assertEqual(keeper.journal, [])
        keeper = make_keeper(open_pool=False)
        before = keeper.to_dict()
        for call in (lambda: keeper.claim_pool_lp_fees("bob"),
                     lambda: keeper.pool_lp_claimable("bob"),
                     lambda: keeper.pool_lp_claimable_total(),
                     lambda: keeper.pool_lp_unattributed(),
                     lambda: keeper.pool_fee_claim_balances()):
            with self.assertRaises(composed.ComposedError):
                call()
        self.assertEqual(keeper.to_dict(), before)

    def test_claim_after_full_withdraw_through_keeper(self):
        keeper = self.keeper_with_fees()
        claimable = keeper.pool_lp_claimable("bob")
        self.assertGreater(claimable["USD"], 0)
        keeper.withdraw_pool(
            "bob", keeper.pool_lp_shares("bob"))
        self.assertEqual(keeper.pool_lp_shares("bob"), 0)
        self.assertEqual(keeper.pool_lp_claimable("bob"),
                         claimable)
        result = keeper.claim_pool_lp_fees("bob")
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents),
            (claimable["EUR"], claimable["USD"]))
        self.assertEqual(result.holder_shares, 0)
        self.assertEqual(keeper.journal[-1]["kind"],
                         "pool_claim_lp_fees")
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_lp_claimable_total_and_unattributed_mirror(self):
        keeper = self.keeper_with_fees()
        # The total is exactly the sum over the known
        # holders, and outstanding splits into that total
        # plus the unattributed remainder (accumulator
        # dust here; the genesis holder is named, so no
        # locked portion), per currency.
        expected_total = {
            currency: keeper.pool_lp_claimable("alice")
            [currency]
            + keeper.pool_lp_claimable("bob")[currency]
            for currency in ("EUR", "USD")}
        self.assertEqual(keeper.pool_lp_claimable_total(),
                         expected_total)
        for currency in ("EUR", "USD"):
            self.assertEqual(
                keeper.pool_fee_claim_balances()[currency]
                ["lp_outstanding"],
                keeper.pool_lp_claimable_total()[currency]
                + keeper.pool_lp_unattributed()[currency],
                currency)
            self.assertGreaterEqual(
                keeper.pool_lp_unattributed()[currency], 0,
                currency)
        # Bob exits fully: he leaves pool_lp_holders but
        # his claim stays in the total until claimed, and
        # reading the views records nothing.
        keeper.withdraw_pool(
            "bob", keeper.pool_lp_shares("bob"))
        self.assertNotIn("bob", keeper.pool_lp_holders())
        self.assertEqual(keeper.pool_lp_claimable_total(),
                         expected_total)
        journal_len = len(keeper.journal)
        keeper.pool_lp_claimable_total()
        keeper.pool_lp_unattributed()
        self.assertEqual(len(keeper.journal), journal_len)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.pool_lp_claimable_total(),
                         keeper.pool_lp_claimable_total())
        self.assertEqual(loaded.pool_lp_unattributed(),
                         keeper.pool_lp_unattributed())

    @staticmethod
    def rechain(journal, module):
        prev = module.GENESIS_PREV_HASH
        for entry in journal:
            entry["prev_hash"] = prev
            entry["entry_hash"] = module._entry_hash(entry)
            prev = entry["entry_hash"]

    def test_forged_claim_amounts_fail_load_even_rechained(self):
        keeper = self.keeper_with_fees()
        keeper.claim_pool_lp_fees("bob")
        kinds = [e["kind"] for e in keeper.journal]
        for field in ("base_payout_cents",
                      "quote_payout_cents", "holder_shares",
                      "total_shares"):
            data = copy.deepcopy(keeper.to_dict())
            index = kinds.index("pool_claim_lp_fees")
            data["journal"][index][field] += 1
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Forged claimant in the composed journal.
        data = copy.deepcopy(keeper.to_dict())
        index = kinds.index("pool_claim_lp_fees")
        data["journal"][index]["holder"] = "alice"
        self.rechain(data["journal"], composed)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)
        # Forged bound-journal claim payout: the bound
        # loader recomputes it from the pool replay.
        data = copy.deepcopy(keeper.to_dict())
        bound_journal = data["router"]["bound_amm"]["journal"]
        claim = next(e for e in bound_journal
                     if e["kind"] == "claim_lp_fees")
        claim["quote_payout_cents"] += 1
        claim["fee_quote_cents"] -= 1
        self.rechain(bound_journal, bound_amm)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_bypass_claim_fails_load(self):
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        keeper = composed.ComposedKeeper(engine.Engine(), pool)
        opened = keeper.open_pool(
            signed(amm=True), stress_fired=False,
            breaker_active=False, now=NOW,
            genesis_lp_holder="alice", **TERMS)
        assert opened.applied, opened.failures
        for vault_id, currency, mint_cents in (
                ("in-vault", "EUR", AMOUNT),
                ("out-vault", "USD", OUT_MINT)):
            keeper.engine.open_vault(
                vault_id, currency=currency,
                mint_cents=mint_cents, user_pubkey=USER_KEY,
                hp_pubkey=HP_KEY,
                oracle_set_id=ORACLE_SET_ID,
                tier_pubkeys=TIER_PUBKEYS)
        minted = keeper.mint(
            "in-vault", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        assert minted.applied, minted.failures
        swapped = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                              **swap_kwargs(SWAP_AT))
        assert swapped.applied, swapped.failures
        # Claim through the retained pool reference,
        # bypassing the composed journal.
        pool.claim_lp_fees("alice")
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))


class ComposedInsuranceClaimsTest(unittest.TestCase):
    # keeper_with_fees fixture (ComposedClaimsTest): one
    # composed AMM swap of AMOUNT base cents, fee 540 USD
    # cents, insurance allocation 108 (20% split,
    # remainder to insurance), LP allocation 432.

    def keeper_with_fees(self):
        return ComposedClaimsTest.keeper_with_fees(self)

    @staticmethod
    def rechain(journal, module):
        ComposedClaimsTest.rechain(journal, module)

    def drawn_obligation_ref(self, keeper):
        """Mint a USD vault, gap-settle it at 0.4x BASE
        and draw its obligation in sats (section 19), so
        draw_in_kind may pay its uncovered residual. The
        108 in-kind cents are far below the residual
        obligation in cents, so payment is partial."""
        ecb_date = datetime.datetime.fromtimestamp(
            SWAP_AT, datetime.timezone.utc).date().isoformat()
        keeper.engine.open_vault(
            "gap-vault", currency="USD", mint_cents=10_000,
            user_pubkey=USER_KEY, hp_pubkey=HP_KEY,
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        minted = keeper.mint(
            "gap-vault", signed_at(SWAP_AT, offset=360),
            stress_fired=False, breaker_active=False,
            now=SWAP_AT)
        assert minted.applied, minted.failures
        gap = keeper.gap_settle(
            "gap-vault",
            signed(36_000 * USD, twap_end=SWAP_AT,
                   now=SWAP_AT, ecb_date=ecb_date),
            stress_fired=False, breaker_active=False,
            now=SWAP_AT)
        assert gap.applied, gap.failures
        ref = gap.entry["obligation_ref"]
        keeper.draw(ref)
        return ref

    def test_claim_happy_path_journaled_by_slice(self):
        keeper = self.keeper_with_fees()
        self.assertEqual(keeper.pool_insurance_claimable(),
                         {"EUR": 0, "USD": 108})
        fees_before = keeper.pool_fee_balances()
        lp_before = {h: keeper.pool_lp_claimable(h)
                     for h in ("alice", "bob")}
        result = keeper.claim_pool_insurance_fees()
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (0, 108))
        self.assertEqual(
            result.base_insurance_allocation_cents, 0)
        self.assertEqual(
            result.quote_insurance_allocation_cents, 108)
        entry = keeper.journal[-1]
        bound_entry = keeper.bound_journal[-1]
        self.assertEqual(entry["kind"],
                         "pool_claim_insurance_fees")
        self.assertEqual(bound_entry["kind"],
                         "claim_insurance_fees")
        self.assertEqual(entry["bound_journal_seq"],
                         bound_entry["seq"])
        self.assertEqual(entry["bound_len_after"]
                         - entry["bound_len_before"], 1)
        self.assertEqual(entry["router_len_after"],
                         entry["router_len_before"])
        # The positive USD payout is credited in kind in
        # the same slice (one insurance entry); the zero
        # EUR side credits and journals nothing.
        self.assertEqual(entry["insurance_len_after"]
                         - entry["insurance_len_before"], 1)
        self.assertEqual(entry["base_in_kind_credited_cents"],
                         0)
        self.assertEqual(entry["quote_in_kind_credited_cents"],
                         108)
        self.assertEqual(keeper.in_kind_cents("USD"), 108)
        self.assertEqual(keeper.in_kind_credited_cents("USD"),
                         108)
        self.assertEqual(keeper.in_kind_cents("EUR"), 0)
        for field in ("base_payout_cents",
                      "quote_payout_cents",
                      "base_insurance_allocation_cents",
                      "quote_insurance_allocation_cents"):
            self.assertEqual(entry[field], bound_entry[field])
        # Fee balances drop by exactly the payout; LP
        # claims untouched; the credit is in-kind cents
        # only -- the sats fund does not move.
        self.assertEqual(keeper.pool_fee_balances(), {
            "EUR": fees_before["EUR"],
            "USD": fees_before["USD"] - 108})
        self.assertEqual(
            {h: keeper.pool_lp_claimable(h)
             for h in ("alice", "bob")}, lp_before)
        self.assertEqual(keeper.pool_insurance_claimable(),
                         {"EUR": 0, "USD": 0})
        claims = keeper.pool_fee_claim_balances()["USD"]
        self.assertEqual(claims["insurance_paid"], 108)
        self.assertEqual(claims["insurance_outstanding"], 0)
        # A claim between composed swaps is accounted for
        # exactly, and the whole state round-trips; the
        # second swap accrues a fresh increment.
        second = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                             **swap_kwargs(SWAP_AT + DAY))
        self.assertTrue(second.applied, second.failures)
        self.assertEqual(second.route, router.ROUTE_AMM)
        self.assertEqual(
            [e["kind"] for e in keeper.journal],
            ["pool_open", "mint", "pool_deposit", "swap",
             "pool_claim_insurance_fees", "swap"])
        self.assertEqual(
            [e["kind"] for e in keeper.bound_journal],
            ["genesis", "deposit", "swap",
             "claim_insurance_fees", "swap"])
        self.assertGreater(
            keeper.pool_insurance_claimable()["USD"], 0)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.pool_insurance_claimable(),
                         keeper.pool_insurance_claimable())
        self.assertEqual(loaded.pool_fee_claim_balances(),
                         keeper.pool_fee_claim_balances())

    def test_claim_refusals_mutate_and_record_nothing(self):
        keeper = make_keeper(holder="alice")
        keeper.deposit_pool("bob", *DEPOSIT)
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.claim_pool_insurance_fees()
        self.assertEqual(keeper.to_dict(), before)
        self.assertEqual(keeper.pool_insurance_claimable(),
                         {"EUR": 0, "USD": 0})
        # A second claim after a payout refuses the same
        # way until new swap fees accrue.
        keeper = self.keeper_with_fees()
        keeper.claim_pool_insurance_fees()
        before = keeper.to_dict()
        with self.assertRaises(composed.ComposedError):
            keeper.claim_pool_insurance_fees()
        self.assertEqual(keeper.to_dict(), before)

    def test_no_pool_and_unopened_pool_refuse_claim(self):
        keeper = make_keeper(with_pool=False, open_pool=False)
        for call in (
                lambda: keeper.claim_pool_insurance_fees(),
                lambda: keeper.pool_insurance_claimable()):
            with self.assertRaises(composed.ComposedError):
                call()
        self.assertEqual(keeper.journal, [])
        keeper = make_keeper(open_pool=False)
        before = keeper.to_dict()
        for call in (
                lambda: keeper.claim_pool_insurance_fees(),
                lambda: keeper.pool_insurance_claimable()):
            with self.assertRaises(composed.ComposedError):
                call()
        self.assertEqual(keeper.to_dict(), before)

    def test_claim_due_judge_advisory_and_no_gate(self):
        # Section 16 mirror: pool_insurance_claim_due
        # judges the cadence advisedly and gates nothing.
        # The fixture claimable is USD 108 cents only, so
        # the claimable value is exactly 108 quote cents,
        # below the 10,000 threshold.
        keeper = self.keeper_with_fees()
        self.assertEqual(keeper.pool_insurance_claimable(),
                         {"EUR": 0, "USD": 108})
        before = keeper.to_dict()
        judgement = keeper.pool_insurance_claim_due()
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "not_due")
        self.assertEqual(
            judgement.claimable_value_quote_cents, 108)
        self.assertEqual(judgement.threshold_quote_cents,
                         10_000)
        aged = keeper.pool_insurance_claim_due(
            unclaimed_age_seconds=2_592_000)
        self.assertTrue(aged.due)
        self.assertEqual(aged.reason, "max_age")
        for bad_age in (-1, True, 2_592_000.0):
            with self.assertRaises(composed.ComposedError):
                keeper.pool_insurance_claim_due(
                    unclaimed_age_seconds=bad_age)
        # Judging journals and mutates nothing.
        self.assertEqual(keeper.to_dict(), before)
        # No enforcement gate: the below-threshold claim
        # still applies and credits in kind atomically.
        result = keeper.claim_pool_insurance_fees()
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (0, 108))
        self.assertEqual(keeper.in_kind_cents("USD"), 108)
        judgement = keeper.pool_insurance_claim_due(
            unclaimed_age_seconds=10 * 2_592_000)
        self.assertFalse(judgement.due)
        self.assertEqual(judgement.reason, "zero")
        # No pool / unopened pool refuse to judge.
        keeper = make_keeper(with_pool=False, open_pool=False)
        with self.assertRaises(composed.ComposedError):
            keeper.pool_insurance_claim_due()
        keeper = make_keeper(open_pool=False)
        with self.assertRaises(composed.ComposedError):
            keeper.pool_insurance_claim_due()

    def test_interleaved_with_lp_claim(self):
        keeper = self.keeper_with_fees()
        keeper.claim_pool_lp_fees("bob")
        self.assertEqual(keeper.pool_insurance_claimable(),
                         {"EUR": 0, "USD": 108})
        result = keeper.claim_pool_insurance_fees()
        self.assertEqual(
            (result.base_payout_cents,
             result.quote_payout_cents), (0, 108))
        self.assertGreater(
            keeper.pool_lp_claimable("alice")["USD"], 0)
        claims = keeper.pool_fee_claim_balances()["USD"]
        self.assertEqual(claims["insurance_paid"], 108)
        self.assertGreater(claims["lp_paid"], 0)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())

    def test_forged_claim_amounts_fail_load_even_rechained(self):
        keeper = self.keeper_with_fees()
        keeper.claim_pool_insurance_fees()
        kinds = [e["kind"] for e in keeper.journal]
        for field in ("base_payout_cents",
                      "quote_payout_cents",
                      "base_insurance_allocation_cents",
                      "quote_insurance_allocation_cents",
                      "base_in_kind_credited_cents",
                      "quote_in_kind_credited_cents",
                      "bound_journal_seq"):
            data = copy.deepcopy(keeper.to_dict())
            index = kinds.index("pool_claim_insurance_fees")
            data["journal"][index][field] += 1
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Forged bound-journal claim payout: the bound
        # loader recomputes it from the pool replay.
        data = copy.deepcopy(keeper.to_dict())
        bound_journal = data["router"]["bound_amm"]["journal"]
        claim = next(e for e in bound_journal
                     if e["kind"] == "claim_insurance_fees")
        claim["quote_payout_cents"] += 1
        claim["fee_quote_cents"] -= 1
        self.rechain(bound_journal, bound_amm)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_bypass_claim_fails_load(self):
        pool = bound_amm.BoundAmm(
            "pool-eur-usd", "EUR", "USD",
            oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        keeper = composed.ComposedKeeper(engine.Engine(), pool)
        opened = keeper.open_pool(
            signed(amm=True), stress_fired=False,
            breaker_active=False, now=NOW,
            genesis_lp_holder="alice", **TERMS)
        assert opened.applied, opened.failures
        for vault_id, currency, mint_cents in (
                ("in-vault", "EUR", AMOUNT),
                ("out-vault", "USD", OUT_MINT)):
            keeper.engine.open_vault(
                vault_id, currency=currency,
                mint_cents=mint_cents, user_pubkey=USER_KEY,
                hp_pubkey=HP_KEY,
                oracle_set_id=ORACLE_SET_ID,
                tier_pubkeys=TIER_PUBKEYS)
        minted = keeper.mint(
            "in-vault", signed(twap_end=NOW - 300),
            stress_fired=False, breaker_active=False, now=NOW)
        assert minted.applied, minted.failures
        swapped = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                              **swap_kwargs(SWAP_AT))
        assert swapped.applied, swapped.failures
        # Claim through the retained pool reference,
        # bypassing the composed journal.
        pool.claim_insurance_fees()
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))

    def test_credit_conservation_across_claims(self):
        keeper = self.keeper_with_fees()
        sats_before = {c: keeper.fund_sats(c)
                       for c in ("EUR", "USD")}
        first = keeper.claim_pool_insurance_fees()
        second_swap = keeper.swap(amm.BASE_TO_QUOTE, AMOUNT,
                                  **swap_kwargs(SWAP_AT + DAY))
        assert second_swap.applied, second_swap.failures
        claimable = keeper.pool_insurance_claimable()
        self.assertGreater(claimable["USD"], 0)
        second = keeper.claim_pool_insurance_fees()
        self.assertEqual(second.quote_payout_cents,
                         claimable["USD"])
        # Credited == paid, cumulatively and per claim; the
        # sats fund never moved (no conversion invented).
        paid = keeper.pool_fee_claim_balances()["USD"][
            "insurance_paid"]
        self.assertEqual(paid, first.quote_payout_cents
                         + second.quote_payout_cents)
        self.assertEqual(keeper.in_kind_cents("USD"), paid)
        self.assertEqual(keeper.in_kind_credited_cents("USD"),
                         paid)
        self.assertEqual(keeper.in_kind_cents("EUR"), 0)
        self.assertEqual({c: keeper.fund_sats(c)
                          for c in ("EUR", "USD")}, sats_before)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.in_kind_cents("USD"), paid)

    def test_legacy_pre_crediting_journal_loads_unchanged(self):
        # Rebuild the exact pre-crediting shape: no credited
        # fields, empty insurance slice for the claim.
        keeper = self.keeper_with_fees()
        keeper.claim_pool_insurance_fees()
        data = copy.deepcopy(keeper.to_dict())
        journal = data["insurance"]["journal"]
        credit = next(e for e in journal
                      if e["kind"] == "in_kind_credit")
        journal.remove(credit)
        entry = next(e for e in data["journal"]
                     if e["kind"] == "pool_claim_insurance_fees")
        del entry["base_in_kind_credited_cents"]
        del entry["quote_in_kind_credited_cents"]
        entry["insurance_len_after"] -= 1
        self.rechain(data["journal"], composed)
        loaded = composed.ComposedKeeper.from_dict(data)
        self.assertEqual(loaded.in_kind_cents("USD"), 0)
        self.assertEqual(
            loaded.pool_fee_claim_balances()["USD"]
            ["insurance_paid"], 108)

    def test_forged_credit_fails_load_even_rechained(self):
        keeper = self.keeper_with_fees()
        keeper.claim_pool_insurance_fees()
        # Forged credit amount in the insurance journal,
        # balances and hashes recomputed: it no longer
        # equals the pool payout in the composed slice.
        for field in ("amount_cents", "in_kind_balance_after",
                      "in_kind_credited_after"):
            data = copy.deepcopy(keeper.to_dict())
            credit = next(
                e for e in data["insurance"]["journal"]
                if e["kind"] == "in_kind_credit")
            credit[field] += 1
            if field == "amount_cents":
                credit["in_kind_balance_after"] += 1
                credit["in_kind_credited_after"] += 1
            self.rechain(data["insurance"]["journal"],
                         insurance)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Credit in the wrong currency, rechained.
        data = copy.deepcopy(keeper.to_dict())
        credit = next(e for e in data["insurance"]["journal"]
                      if e["kind"] == "in_kind_credit")
        credit["currency"] = "EUR"
        self.rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)

    def test_draw_in_kind_journaled_by_slice(self):
        keeper = self.keeper_with_fees()
        keeper.claim_pool_insurance_fees()
        self.assertEqual(keeper.in_kind_cents("USD"), 108)
        # A journal with no draw_in_kind entry (the shape
        # before this slice) loads unchanged.
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        ref = self.drawn_obligation_ref(keeper)
        sats_before = {c: keeper.fund_sats(c)
                       for c in ("EUR", "USD")}
        entry = keeper.draw_in_kind(ref)
        self.assertEqual(entry["kind"], "in_kind_draw")
        self.assertEqual(entry["obligation_ref"], ref)
        composed_entry = keeper.journal[-1]
        self.assertEqual(composed_entry["kind"],
                         "draw_in_kind")
        self.assertEqual(composed_entry["currency"], "USD")
        self.assertEqual(composed_entry["obligation_ref"],
                         ref)
        # Partial payment: min(balance 108, residual
        # obligation cents), into the escrow.
        self.assertGreater(entry["obligation_cents"], 108)
        self.assertEqual(composed_entry["amount_cents"], 108)
        self.assertEqual(composed_entry["uncovered_cents"],
                         entry["obligation_cents"] - 108)
        self.assertEqual(
            composed_entry["in_kind_balance_after"], 0)
        self.assertEqual(
            composed_entry["escrow_in_kind_balance_after"],
            108)
        self.assertEqual(
            composed_entry["insurance_len_after"]
            - composed_entry["insurance_len_before"], 1)
        self.assertEqual(
            composed_entry["autoroll_len_after"],
            composed_entry["autoroll_len_before"])
        self.assertEqual(keeper.in_kind_cents("USD"), 0)
        self.assertEqual(keeper.in_kind_credited_cents("USD"),
                         108)
        self.assertEqual(keeper.in_kind_drawn_cents("USD"), 108)
        self.assertEqual(
            keeper.holder_settlement_escrow_cents("USD"), 108)
        self.assertEqual({c: keeper.fund_sats(c)
                          for c in ("EUR", "USD")},
                         sats_before)
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())
        self.assertEqual(loaded.in_kind_cents("USD"), 0)
        self.assertEqual(loaded.in_kind_drawn_cents("USD"), 108)
        # Refusals mutate and record nothing anywhere:
        # single-shot reuse and malformed/unknown refs.
        before = keeper.to_dict()
        for bad in (ref, 0, -1, True, "50", None, 999_999):
            with self.assertRaises(composed.ComposedError,
                                   msg=repr(bad)):
                keeper.draw_in_kind(bad)
            self.assertEqual(keeper.to_dict(), before)

    def test_bypass_draw_in_kind_fails_load(self):
        keeper = self.keeper_with_fees()
        keeper.claim_pool_insurance_fees()
        ref = self.drawn_obligation_ref(keeper)
        # Draw directly on the insurance object, bypassing
        # the composed journal slice.
        keeper._insurance.draw_in_kind(ref)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(
                copy.deepcopy(keeper.to_dict()))

    def test_forged_draw_in_kind_fails_load_even_rechained(self):
        keeper = self.keeper_with_fees()
        keeper.claim_pool_insurance_fees()
        ref = self.drawn_obligation_ref(keeper)
        keeper.draw_in_kind(ref)
        # Forged composed amount/balance, hashes recomputed:
        # it no longer matches the insurance slice.
        for field in ("amount_cents", "in_kind_balance_after",
                      "obligation_cents", "uncovered_cents",
                      "escrow_in_kind_balance_after",
                      "obligation_ref"):
            data = copy.deepcopy(keeper.to_dict())
            entry = next(e for e in data["journal"]
                         if e["kind"] == "draw_in_kind")
            entry[field] += 1
            self.rechain(data["journal"], composed)
            with self.assertRaises(composed.ComposedError,
                                   msg=field):
                composed.ComposedKeeper.from_dict(data)
        # Forged insurance draw amount with consistent
        # balances and hashes recomputed: it no longer
        # equals the composed entry claiming the slice.
        data = copy.deepcopy(keeper.to_dict())
        draw = next(e for e in data["insurance"]["journal"]
                    if e["kind"] == "in_kind_draw")
        draw["amount_cents"] += 1
        draw["in_kind_balance_after"] -= 1
        draw["in_kind_drawn_after"] += 1
        self.rechain(data["insurance"]["journal"], insurance)
        with self.assertRaises(composed.ComposedError):
            composed.ComposedKeeper.from_dict(data)


    def test_deposit_pauses_during_breaker(self):
        # DECISIONS.md section 10 through the composed
        # keeper: deposit_pool refuses during a breaker on
        # a calm-booked centre, recording nothing, and the
        # journaled context round-trips once calm.
        keeper = make_keeper()
        snapshot = copy.deepcopy(keeper.to_dict())
        with self.assertRaises(composed.ComposedError):
            keeper.deposit_pool("bob", *DEPOSIT,
                                breaker_active=True, now=NOW)
        self.assertEqual(keeper.to_dict(), snapshot)
        result = keeper.deposit_pool("bob", *DEPOSIT)
        self.assertGreater(result.shares_minted, 0)
        entry = keeper.journal[-1]
        self.assertEqual(entry["kind"], "pool_deposit")
        self.assertFalse(entry["breaker_active"])
        self.assertIsNone(entry["now"])
        loaded = composed.ComposedKeeper.from_dict(
            copy.deepcopy(keeper.to_dict()))
        self.assertEqual(loaded.to_dict(), keeper.to_dict())


if __name__ == "__main__":
    unittest.main()
