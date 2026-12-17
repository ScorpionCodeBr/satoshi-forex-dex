# Offline tests for the SFD Phase 2 bound AMM (bound_amm.py):
# genesis and every re-centring rate come from a booked
# amm_rate attestation round, never from the caller; rejected
# bookings leave the pool unchanged and stay recorded; the
# journal re-derives on load and every booked entry must be
# consumed exactly once.
#
# Rounds are built and signed exactly as in test_engine.py /
# test_booking.py (attestation_v2.build_round_v2 +
# oracle.sign_round under the tier keys): no signing shortcut
# bypasses attestation_v2 validation.

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import amm  # noqa: E402
import attestation_v2  # noqa: E402
import bound_amm  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}

USD = 100
BASE = 90_000 * USD
EUR_CENTS = 46_296_296   # 500,000 / 1.08 EUR, floored (test_amm.py)
USD_CENTS = 50_000_000   # 500,000 USD
TERMS = dict(cl_base_cents=EUR_CENTS, cl_quote_cents=USD_CENTS,
             cl_range_bps=10, ss_base_cents=EUR_CENTS,
             ss_quote_cents=USD_CENTS, ss_amplification=100)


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


# EUR/USD median 1.1001 against the 1.0801 genesis centre:
# about +185 bps, past the hard threshold at any test
# half-width, so partial cadence enforcement (DECISIONS.md
# section 15) never refuses these rounds before the
# booking judge sees them.
MOVED_TO_110 = dict(
    btc_eur_spot_prices={"coinbase": 81_820.0,
                         "kraken": 81_800.0,
                         "bitstamp": 81_810.0},
    eur_usd_prices={"ecb": 1.1055, "kraken": 1.1000,
                    "bitstamp": 1.1001})


def signed_at_eur_usd_110():
    # A distinct calm round whose EUR/USD median is 1.1001, so
    # the derived cross (and therefore the pool rate) moves.
    return signed(twap_end=NOW - 60, **MOVED_TO_110)


def bound(base="EUR", quote="USD"):
    return bound_amm.BoundAmm(
        "pool-eur-usd", base, quote, oracle_set_id=ORACLE_SET_ID,
        tier_pubkeys=TIER_PUBKEYS)


def opened():
    pool = bound()
    result = pool.open(signed(), stress_fired=False,
                       breaker_active=False, now=NOW, **TERMS)
    assert result.applied, result.failures
    return pool


def pool_snapshot(pool):
    # Everything except the booking ledger: a rejected attempt
    # must leave exactly this unchanged.
    state = pool.to_dict()
    return {k: state[k] for k in ("journal", "amm")}


class BoundAmmTest(unittest.TestCase):
    def test_genesis_rate_from_booked_round(self):
        pool = bound()
        rnd = signed()
        result = pool.open(rnd, stress_fired=False,
                           breaker_active=False, now=NOW, **TERMS)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(
            pool.oracle_rate,
            (rnd["btc_usd_twap_cents"],
             rnd["btc_eur_derived_cents"]))
        self.assertAlmostEqual(
            pool.oracle_rate[0] / pool.oracle_rate[1], 1.0801,
            delta=0.0001)
        entry = result.entry
        self.assertEqual(entry["kind"], "genesis")
        self.assertEqual(entry["oracle_rate_num"],
                         rnd["btc_usd_twap_cents"])
        bookings = [e for e in pool.booking_ledger.entries
                    if e["kind"] == "booking"]
        self.assertEqual(len(bookings), 1)
        self.assertEqual(bookings[0]["purpose"], "amm_rate")
        self.assertEqual(bookings[0]["outcome"], "booked")
        self.assertEqual(entry["booking_seq"], bookings[0]["seq"])
        self.assertEqual(entry["round_hash"],
                         bookings[0]["round_hash"])

    def test_inverse_pair_rate_swapped(self):
        pool = bound("USD", "EUR")
        rnd = signed()
        terms = dict(TERMS, cl_base_cents=USD_CENTS,
                     cl_quote_cents=EUR_CENTS,
                     ss_base_cents=USD_CENTS,
                     ss_quote_cents=EUR_CENTS)
        result = pool.open(rnd, stress_fired=False,
                           breaker_active=False, now=NOW, **terms)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(
            pool.oracle_rate,
            (rnd["btc_eur_derived_cents"],
             rnd["btc_usd_twap_cents"]))

    def test_recentre_to_new_booked_rate_repeatedly(self):
        pool = opened()
        rnd = signed_at_eur_usd_110()
        result = pool.recentre(rnd, stress_fired=False,
                               breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(
            pool.oracle_rate,
            (rnd["btc_usd_twap_cents"],
             rnd["btc_eur_derived_cents"]))
        self.assertAlmostEqual(
            pool.oracle_rate[0] / pool.oracle_rate[1], 1.1001,
            delta=0.0001)
        # amm_rate is not single-use: a second distinct round
        # re-centres again.
        back = signed(twap_end=NOW - 120)
        result = pool.recentre(back, stress_fired=False,
                               breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(
            pool.oracle_rate,
            (back["btc_usd_twap_cents"],
             back["btc_eur_derived_cents"]))

    def test_hourly_window_amm_rate_refused_recorded_unchanged(self):
        # Whitepaper section 5: the centre attests the
        # 5-minute TWAP. A 3600s (calm) or 900s (stress)
        # settlement-window round presented as amm_rate is
        # rejected, recorded, and leaves the pool unchanged.
        pool = opened()
        snapshot = pool_snapshot(pool)
        rate_before = pool.oracle_rate
        for sel, stress in ((hourly_selection(), False),
                            (hourly_selection(stress=True), True)):
            refused = pool.recentre(
                signed(sel, twap_end=NOW - 60, **MOVED_TO_110),
                stress_fired=stress, breaker_active=None, now=NOW)
            self.assertFalse(refused.applied, sel.window_seconds)
            self.assertTrue(any("5-minute" in f and "300" in f
                                for f in refused.failures),
                            refused.failures)
            self.assertEqual(pool_snapshot(pool), snapshot)
            self.assertEqual(pool.oracle_rate, rate_before)
        bookings = [e for e in pool.booking_ledger.entries
                    if e["kind"] == "booking"]
        self.assertEqual([b["outcome"] for b in bookings],
                         ["booked", "rejected", "rejected"])
        self.assertTrue(all(b["purpose"] == "amm_rate"
                            for b in bookings))

    def test_genesis_round_attests_5min_window(self):
        pool = bound()
        rnd = signed()
        self.assertEqual(rnd["twap_window_seconds"], 300)
        result = pool.open(rnd, stress_fired=False,
                           breaker_active=False, now=NOW, **TERMS)
        self.assertTrue(result.applied, result.failures)
        bookings = [e for e in pool.booking_ledger.entries
                    if e["kind"] == "booking"]
        self.assertEqual(bookings[0]["window_seconds"], 300)

    def test_breaker_normal_refused_stress_accepted(self):
        pool = opened()
        snapshot = pool_snapshot(pool)
        rate_before = pool.oracle_rate
        # Hard-deviation median, so the retry after the
        # breaker clears is not refused by partial cadence
        # enforcement (section 15) inside the interval.
        normal = signed(selection(stress=True, breaker=True),
                        **MOVED_TO_110)
        refused = pool.recentre(normal, stress_fired=True,
                                breaker_active=True, now=NOW)
        self.assertFalse(refused.applied)
        self.assertTrue(any("amm_rate" in f and "6-of-7" in f
                            for f in refused.failures),
                        refused.failures)
        self.assertEqual(pool_snapshot(pool), snapshot)
        self.assertEqual(pool.oracle_rate, rate_before)
        # The breaker is derived (audit P0-4): claiming it
        # cleared while the signed crash round is in the
        # ledger contradicts the ledger and refuses whole.
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.recentre(normal, stress_fired=True,
                          breaker_active=False, now=NOW)
        # During a breaker the stress tier re-centres.
        stress = signed(selection(stress=True, breaker=True),
                        tier="stress", twap_end=NOW - 60)
        accepted = pool.recentre(stress, stress_fired=True,
                                 breaker_active=True, now=NOW)
        self.assertTrue(accepted.applied, accepted.failures)
        self.assertEqual(
            pool.oracle_rate,
            (stress["btc_usd_twap_cents"],
             stress["btc_eur_derived_cents"]))

    def test_replayed_round_refused(self):
        pool = bound()
        genesis_round = signed()
        pool.open(genesis_round, stress_fired=False,
                  breaker_active=False, now=NOW, **TERMS)
        snapshot = pool_snapshot(pool)
        # The genesis round cannot centre the pool a second
        # time. Presented past the 30-minute minimum
        # interval, so partial cadence enforcement (section
        # 15) does not refuse it before the booking judge
        # records the replay (and staleness) rejection.
        replay = pool.recentre(genesis_round, stress_fired=False,
                               breaker_active=False, now=NOW + 1800)
        self.assertFalse(replay.applied)
        self.assertTrue(any("already booked" in f
                            for f in replay.failures))
        self.assertEqual(pool_snapshot(pool), snapshot)

    def test_wrong_oracle_set_refused_then_genesis_books(self):
        pool = bound()
        foreign = signed(oracle_set_id="cd" * 32)
        refused = pool.open(foreign, stress_fired=False,
                            breaker_active=False, now=NOW, **TERMS)
        self.assertFalse(refused.applied)
        self.assertTrue(any("oracle_set_id" in f
                            for f in refused.failures))
        self.assertFalse(pool.opened)
        # Recorded as evidence, and the pool still opens on a
        # round from its pinned set.
        outcomes = [e["outcome"] for e in pool.booking_ledger.entries
                    if e["kind"] == "booking"]
        self.assertEqual(outcomes, ["rejected"])
        result = pool.open(signed(), stress_fired=False,
                           breaker_active=False, now=NOW, **TERMS)
        self.assertTrue(result.applied, result.failures)

    def test_unsupported_pair_refused(self):
        for base, quote in (("EUR", "BRL"), ("BRL", "USD"),
                            ("USD", "USD"), ("EUR", "EUR")):
            with self.assertRaises(bound_amm.BoundAmmError):
                bound(base, quote)

    def test_decided_parameters_default_reserves_do_not(self):
        # A = 25 / 50 bp range are council-decided genesis
        # defaults (DECISIONS.md section 8): omitting them
        # opens at the decided values; reserves still have
        # no default and omitting one is a TypeError that
        # books nothing.
        pool = bound()
        for missing in ("cl_base_cents", "ss_quote_cents"):
            terms = {k: v for k, v in TERMS.items() if k != missing}
            with self.assertRaises(TypeError):
                pool.open(signed(), stress_fired=False,
                          breaker_active=False, now=NOW, **terms)
        self.assertEqual(len(pool.booking_ledger), 1)  # pin only
        terms = {k: v for k, v in TERMS.items()
                 if k not in ("cl_range_bps", "ss_amplification")}
        result = pool.open(signed(), stress_fired=False,
                           breaker_active=False, now=NOW, **terms)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(pool.ss_amplification, 25)
        self.assertEqual(pool.cl_range_bps, 50)

    def test_rejected_attempts_mutate_nothing(self):
        pool = opened()
        snapshot = pool_snapshot(pool)
        bad_sig = signed(twap_end=NOW - 60, **MOVED_TO_110)
        first = bad_sig["signature"][0]
        bad_sig["signature"] = ("0" if first != "0" else "1") \
            + bad_sig["signature"][1:]
        stale = signed(twap_end=NOW - 3600, **MOVED_TO_110)
        for rnd, fragment in ((bad_sig, "signature"),
                              (stale, "freshness")):
            refused = pool.recentre(rnd, stress_fired=False,
                                    breaker_active=False, now=NOW)
            self.assertFalse(refused.applied)
            self.assertTrue(any(fragment in f
                                for f in refused.failures),
                            refused.failures)
            self.assertEqual(pool_snapshot(pool), snapshot)
        rejected = [e for e in pool.booking_ledger.entries
                    if e["kind"] == "booking"
                    and e["outcome"] == "rejected"]
        self.assertEqual(len(rejected), 2)

    def test_swap_delegates_and_refusal_is_atomic(self):
        pool = opened()
        quoted = pool.quote(amm.BASE_TO_QUOTE, 1_000_000)
        snapshot = pool_snapshot(pool)
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.swap(amm.BASE_TO_QUOTE, 1_000_000,
                      min_amount_out_cents=2_000_000)
        self.assertEqual(pool_snapshot(pool), snapshot)
        applied = pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        self.assertEqual(applied.gross_out_cents,
                         quoted.gross_out_cents)
        self.assertEqual(applied.net_out_cents,
                         quoted.net_out_cents)
        self.assertEqual(applied.fee_cents,
                         applied.gross_out_cents * 5 // 10_000)
        self.assertEqual(pool.fee_balances["USD"], applied.fee_cents)
        self.assertEqual(applied.entry["kind"], "swap")
        self.assertEqual(applied.journal_seq, applied.entry["seq"])

    def test_unopened_and_double_open_raise_book_nothing(self):
        pool = bound()
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.recentre(signed(), stress_fired=False,
                          breaker_active=False, now=NOW)
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.swap(amm.BASE_TO_QUOTE, 1_000)
        self.assertEqual(len(pool.booking_ledger), 1)  # pin only
        pool = opened()
        before = len(pool.booking_ledger)
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.open(signed(twap_end=NOW - 60), stress_fired=False,
                      breaker_active=False, now=NOW, **TERMS)
        self.assertEqual(len(pool.booking_ledger), before)

    def exercised(self):
        pool = opened()
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        # A recorded rejection rides along in the ledger
        # (hard-deviation median: section 15 does not
        # refuse it before the booking judge).
        pool.recentre(signed(oracle_set_id="cd" * 32,
                             **MOVED_TO_110),
                      stress_fired=False, breaker_active=False,
                      now=NOW)
        pool.recentre(signed_at_eur_usd_110(), stress_fired=False,
                      breaker_active=False, now=NOW)
        pool.swap(amm.QUOTE_TO_BASE, 1_100_000)
        return pool

    def test_round_trip(self):
        pool = self.exercised()
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())
        self.assertEqual(loaded.oracle_rate, pool.oracle_rate)
        self.assertEqual(loaded.cl_reserves, pool.cl_reserves)
        self.assertEqual(loaded.fee_balances, pool.fee_balances)
        # Unopened (pin + a rejection) round-trips too.
        fresh = bound()
        fresh.open(signed(oracle_set_id="cd" * 32),
                   stress_fired=False, breaker_active=False,
                   now=NOW, **TERMS)
        loaded = bound_amm.BoundAmm.from_dict(fresh.to_dict())
        self.assertFalse(loaded.opened)
        self.assertEqual(loaded.to_dict(), fresh.to_dict())

    def rechain(self, data):
        prev = bound_amm.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = bound_amm._entry_hash(entry)
            prev = entry["entry_hash"]
        return data

    def test_forged_rate_fails_load_even_rechained(self):
        for index, field in ((0, "oracle_rate_num"),
                             (2, "new_rate_num")):
            data = copy.deepcopy(self.exercised().to_dict())
            data["journal"][index][field] += 1
            with self.assertRaises(bound_amm.BoundAmmError):
                bound_amm.BoundAmm.from_dict(self.rechain(data))

    def test_forged_amount_fails_load_even_rechained(self):
        data = copy.deepcopy(self.exercised().to_dict())
        data["journal"][1]["gross_out_cents"] += 1
        data["journal"][1]["net_out_cents"] += 1
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(self.rechain(data))
        # Forging inside the stored pool journal alone also
        # fails: it no longer equals the replayed pool.
        data = copy.deepcopy(self.exercised().to_dict())
        data["amm"]["journal"][1]["fee_cents"] = 0
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(data)

    def test_booked_but_unconsumed_entry_fails_load(self):
        pool = opened()
        # Book an amm_rate round directly on the ledger,
        # bypassing the bound layer: booked, never consumed.
        result = pool.booking_ledger.book(
            signed(twap_end=NOW - 60), vault_id="pool-eur-usd",
            purpose="amm_rate", stress_fired=False,
            breaker_active=False, now=NOW)
        self.assertTrue(result.booked, result.failures)
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(pool.to_dict())



class BreakerPauseTest(unittest.TestCase):
    """DECISIONS.md section 10: swaps/deposits pause during
    a breaker until a stress-tier re-centring booked
    during a breaker within the hour; withdraw/claims
    never pause."""

    def stress_recentre(self, pool, now=NOW):
        stress = signed(selection(stress=True, breaker=True),
                        tier="stress", twap_end=NOW - 60)
        result = pool.recentre(stress, stress_fired=True,
                               breaker_active=True, now=now)
        assert result.applied, result.failures
        return result

    def test_pause_until_stress_recentre(self):
        pool = opened()
        # Signed crash round (normal tier, rejected) puts
        # the derived breaker in the ledger (audit P0-4).
        refused = pool.recentre(
            signed(selection(stress=True, breaker=True)),
            stress_fired=True, breaker_active=None, now=NOW)
        self.assertFalse(refused.applied)
        snapshot = pool_snapshot(pool)
        self.assertFalse(pool.centre_trusted(
            breaker_active=True, now=NOW))
        for attempt in (
                lambda: pool.quote(amm.BASE_TO_QUOTE, 1_000_000,
                                   breaker_active=True, now=NOW),
                lambda: pool.swap(amm.BASE_TO_QUOTE, 1_000_000,
                                  breaker_active=True, now=NOW),
                lambda: pool.deposit("bob", 1_000_000, 1_080_100,
                                     breaker_active=True,
                                     now=NOW)):
            with self.assertRaises(bound_amm.BoundAmmError):
                attempt()
        self.assertEqual(pool_snapshot(pool), snapshot)
        self.stress_recentre(pool)
        self.assertTrue(pool.centre_trusted(
            breaker_active=True, now=NOW + 60))
        priced = pool.swap(amm.BASE_TO_QUOTE, 1_000_000,
                           breaker_active=True, now=NOW + 60)
        self.assertTrue(priced.entry["breaker_active"])
        self.assertEqual(priced.entry["now"], NOW + 60)
        deposited = pool.deposit("bob", 1_000_000, 1_080_100,
                                 breaker_active=True,
                                 now=NOW + 60)
        self.assertTrue(deposited.entry["breaker_active"])
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())

    def test_breaker_centre_expires_after_the_hour(self):
        pool = opened()
        self.stress_recentre(pool)
        # Derived breaker covers [trigger, trigger+3600);
        # the stress centre is trusted inside it. The trigger
        # is the later signed TWAP end -- the genesis amm_rate
        # window's own grid end, NOW floored to the minute,
        # not the booking time NOW.
        edge = (NOW - NOW % 60
                + bound_amm.BREAKER_CENTRE_MAX_AGE_SECONDS)
        self.assertTrue(pool.centre_trusted(
            breaker_active=True, now=edge - 1))
        # Claiming the breaker still on at/after its end
        # contradicts the ledger.
        with self.assertRaises(bound_amm.BoundAmmError):
            pool.swap(amm.BASE_TO_QUOTE, 1_000_000,
                      breaker_active=True, now=edge)
        # Once the breaker clears, trading resumes on the
        # same centre with the mint backstop.
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000,
                  breaker_active=False, now=edge)

    def test_malformed_context_refuses(self):
        pool = opened()
        for kwargs in ({"breaker_active": True},
                       {"breaker_active": "yes", "now": NOW},
                       {"breaker_active": True, "now": True},
                       {"breaker_active": False, "now": -1}):
            with self.assertRaises(bound_amm.BoundAmmError):
                pool.swap(amm.BASE_TO_QUOTE, 1_000_000, **kwargs)

    def test_withdraw_and_claims_never_pause(self):
        pool = opened()
        minted = pool.deposit("bob", 1_000_000,
                              1_080_100).shares_minted
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        # Centre was booked calm, so swaps/deposits pause
        # under the derived breaker; exit and accrued fees
        # do not.
        refused = pool.recentre(
            signed(selection(stress=True, breaker=True)),
            stress_fired=True, breaker_active=None, now=NOW)
        self.assertFalse(refused.applied)
        self.assertFalse(pool.centre_trusted(
            breaker_active=True, now=NOW))
        withdrawn = pool.withdraw("bob", minted // 2)
        self.assertGreater(withdrawn.base_payout_cents, 0)
        self.assertGreater(
            pool.claim_lp_fees("bob").quote_payout_cents, 0)
        self.assertGreater(
            pool.claim_insurance_fees().quote_payout_cents, 0)
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())

    def test_legacy_entries_load_forged_breaker_swap_fails(self):
        pool = opened()
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        pool.deposit("bob", 1_000_000, 1_080_100)
        data = copy.deepcopy(pool.to_dict())
        # Pre-decision shape: no breaker context fields.
        for entry in data["journal"]:
            entry.pop("breaker_active", None)
            entry.pop("now", None)
        prev = bound_amm.GENESIS_PREV_HASH
        for entry in data["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = bound_amm._entry_hash(entry)
            prev = entry["entry_hash"]
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(data))
        self.assertEqual(len(loaded.journal), 3)
        # Forging the recorded context to claim the swap ran
        # during a breaker on a calm-booked centre fails
        # replay even with hashes recomputed.
        forged = copy.deepcopy(pool.to_dict())
        forged["journal"][1]["breaker_active"] = True
        forged["journal"][1]["now"] = NOW
        prev = bound_amm.GENESIS_PREV_HASH
        for entry in forged["journal"]:
            entry["prev_hash"] = prev
            entry["entry_hash"] = bound_amm._entry_hash(entry)
            prev = entry["entry_hash"]
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(forged)

    def test_quote_and_lp_shares_refuse_as_bound_amm_error(self):
        # Regression (Phase 3 preparation, ninth part):
        # quote() and lp_shares() delegated without wrapping,
        # leaking amm.AmmError where every other bound-layer
        # refusal is BoundAmmError.
        pool = opened()
        snapshot = pool_snapshot(pool)
        for call in (
                lambda: pool.quote("sideways", 1_000),
                lambda: pool.quote(amm.BASE_TO_QUOTE, 0),
                lambda: pool.quote(amm.BASE_TO_QUOTE, 1_000,
                                   min_amount_out_cents=-1),
                lambda: pool.lp_shares(None),
                lambda: pool.lp_shares(["alice"]),
                lambda: pool.lp_shares(5)):
            with self.assertRaises(bound_amm.BoundAmmError):
                call()
        self.assertEqual(pool_snapshot(pool), snapshot)
        self.assertEqual(pool.lp_shares("nobody"), 0)

    def test_from_dict_refuses_float_version_and_float_amm_label(self):
        # Regression (ninth part): version=1.0 loaded (1.0 == 1)
        # and a float inside the stored pool label equalled the
        # replayed int label; neither is a writer shape.
        pool = opened()
        pool.swap(amm.BASE_TO_QUOTE, 1_000_000)
        data = copy.deepcopy(pool.to_dict())
        data["version"] = 1.0
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(data)
        data = copy.deepcopy(pool.to_dict())
        data["amm"]["journal"][0]["genesis_shares"] = float(
            data["amm"]["journal"][0]["genesis_shares"])
        with self.assertRaises(bound_amm.BoundAmmError):
            bound_amm.BoundAmm.from_dict(data)
        loaded = bound_amm.BoundAmm.from_dict(
            copy.deepcopy(pool.to_dict()))
        self.assertEqual(loaded.to_dict(), pool.to_dict())


if __name__ == "__main__":
    unittest.main()
