# Offline tests for the SFD emulated EUR/USD forwards
# (forwards.py): derived fully-collateralized inception at
# the roadmap tenors, cash settlement from booked rounds in
# both directions with the section 4.4 guaranteed amount,
# bounded payout outside the DLC range, early-settlement
# refusal without burning the round, the +-30% check/roll,
# breaker tier discipline, and strict journal replay.
#
# Rounds are built and signed exactly as in test_autoroll.py
# (attestation_v2.build_round_v2 + oracle.sign_round under
# the tier keys): no signing shortcut bypasses validation.
# The EUR/USD leg is exact: all three eur_usd sources quote
# the same rate, so eur_usd_micro is that rate in millionths
# and trigger/cap boundaries are exact.

import copy
import datetime
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import attestation_v2  # noqa: E402
import forwards  # noqa: E402
import oracle  # noqa: E402
import stress_twap  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

NOW = 1_796_990_000
ORACLE_SET_ID = "ab" * 32
TIER_SECRETS = {"normal": (11).to_bytes(32, "big"),
                "stress": (13).to_bytes(32, "big")}
TIER_PUBKEYS = {t: pubkey_from_secret(s)
                for t, s in TIER_SECRETS.items()}

# Section 4.4 shape at EUR/USD scale: EUR 100,000 sold at
# strike 1.08, BTC/USD 90,000 at inception, 30-day tenor.
NOTIONAL_CENTS = 10_000_000        # EUR 100,000
STRIKE_MICRO = 1_080_000           # 1.08 USD/EUR
P0_CENTS = 9_000_000               # BTC/USD 90,000.00
PREMIUM_SATS = 50_000
MATURITY = NOW + 30 * 86_400
# Locked USD 108,000 at BTC 90,000 is 120,000,000 sats; the
# hedger posts 2x (EUR doubling), the HP 1x (EUR halving).
HP_REQUIRED = 120_000_000
HEDGER_REQUIRED = 240_000_000


def signed(btc_cents=P0_CENTS, eur_usd=1.08, tier="normal",
           twap_end=NOW - 60, now=NOW):
    """A calm signed round attesting exactly these legs."""
    selection = stress_twap.select_attested_price(
        btc_cents, btc_cents, btc_cents, None, btc_cents)
    btc_eur = (btc_cents / 100) / eur_usd
    ecb_date = (datetime.datetime.fromtimestamp(
        now, datetime.timezone.utc).date()
        - datetime.timedelta(days=1)).isoformat()
    rnd, halts = attestation_v2.build_round_v2(
        selection=selection, twap_end=twap_end,
        btc_usd_spot_prices={"coinbase": btc_cents / 100 + 10,
                             "kraken": btc_cents / 100 - 10,
                             "bitstamp": btc_cents / 100},
        btc_eur_spot_prices={"coinbase": btc_eur + 5,
                             "kraken": btc_eur - 5,
                             "bitstamp": btc_eur},
        eur_usd_prices={"ecb": eur_usd, "kraken": eur_usd,
                        "bitstamp": eur_usd},
        ecb_date=ecb_date, threshold_tier=tier,
        oracle_set_id=ORACLE_SET_ID, now=now)
    assert not halts, halts
    return oracle.sign_round(rnd, TIER_SECRETS[tier])


def make_book(**overrides):
    book = forwards.ForwardBook()
    kwargs = dict(
        hedger_id="hedger-1", hp_id="hp-1",
        eur_notional_cents=NOTIONAL_CENTS,
        strike_micro=STRIKE_MICRO,
        inception_btc_usd_cents=P0_CENTS,
        premium_sats=PREMIUM_SATS, tenor_days=30,
        inception_at=NOW, oracle_set_id=ORACLE_SET_ID,
        tier_pubkeys=TIER_PUBKEYS)
    kwargs.update(overrides)
    book.open_forward("fwd-1", **kwargs)
    return book


def settle_at_maturity(book, rnd=None, **overrides):
    kwargs = dict(stress_fired=False, breaker_active=False,
                  now=MATURITY)
    kwargs.update(overrides)
    if rnd is None:
        rnd = signed(twap_end=MATURITY - 60, now=MATURITY)
    return book.settle("fwd-1", rnd, **kwargs)


class ForwardTest(unittest.TestCase):
    def test_open_derives_collateral_and_records_terms(self):
        book = forwards.ForwardBook()
        entry = book.open_forward(
            "fwd-1", hedger_id="hedger-1", hp_id="hp-1",
            eur_notional_cents=NOTIONAL_CENTS,
            strike_micro=STRIKE_MICRO,
            inception_btc_usd_cents=P0_CENTS,
            premium_sats=PREMIUM_SATS, tenor_days=30,
            inception_at=NOW, oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        self.assertEqual(entry["hedger_required_sats"],
                         HEDGER_REQUIRED)
        self.assertEqual(entry["hp_required_sats"], HP_REQUIRED)
        self.assertEqual(entry["hedger_collateral_sats"],
                         HEDGER_REQUIRED)
        self.assertEqual(entry["hp_collateral_sats"], HP_REQUIRED)
        self.assertEqual(entry["premium_sats"], PREMIUM_SATS)
        self.assertEqual(entry["maturity"], MATURITY)
        state = book.forward("fwd-1")
        self.assertEqual(state["status"], "open")
        self.assertFalse(book.is_due("fwd-1"))
        # Inception books no round: only the oracle pin exists.
        entries = book.booking_ledger.entries
        self.assertEqual([e["kind"] for e in entries], ["pin"])
        self.assertEqual(entries[0]["currency"], "EUR/USD")
        for tenor in (7, 90):
            other = make_book(tenor_days=tenor)
            self.assertEqual(other.forward("fwd-1")["maturity"],
                             NOW + tenor * 86_400)

    def test_open_validation_refuses_and_records_nothing(self):
        bad = [
            dict(tenor_days=14), dict(tenor_days=0),
            dict(premium_sats=-1), dict(premium_sats=1.5),
            dict(strike_micro=499_999),
            dict(strike_micro=2_000_001),
            dict(eur_notional_cents=0),
            dict(inception_btc_usd_cents=0),
            dict(hedger_id="hp-1"),
            # Explicit collateral below the bounded worst case.
            dict(hedger_collateral_sats=HEDGER_REQUIRED - 1),
            dict(hp_collateral_sats=HP_REQUIRED - 1),
        ]
        for overrides in bad:
            with self.subTest(overrides=overrides):
                book = forwards.ForwardBook()
                kwargs = dict(
                    hedger_id="hedger-1", hp_id="hp-1",
                    eur_notional_cents=NOTIONAL_CENTS,
                    strike_micro=STRIKE_MICRO,
                    inception_btc_usd_cents=P0_CENTS,
                    premium_sats=PREMIUM_SATS, tenor_days=30,
                    inception_at=NOW,
                    oracle_set_id=ORACLE_SET_ID,
                    tier_pubkeys=TIER_PUBKEYS)
                kwargs.update(overrides)
                with self.assertRaises(forwards.ForwardError):
                    book.open_forward("fwd-1", **kwargs)
                self.assertEqual(book.journal, [])
                self.assertEqual(len(book.booking_ledger), 0)
        book = make_book()
        with self.assertRaises(forwards.ForwardError):
            book.open_forward(
                "fwd-1", hedger_id="hedger-1", hp_id="hp-1",
                eur_notional_cents=NOTIONAL_CENTS,
                strike_micro=STRIKE_MICRO,
                inception_btc_usd_cents=P0_CENTS,
                premium_sats=PREMIUM_SATS, tenor_days=30,
                inception_at=NOW, oracle_set_id=ORACLE_SET_ID,
                tier_pubkeys=TIER_PUBKEYS)

    def test_excess_collateral_is_posted_and_paid_back(self):
        book = make_book(
            hedger_collateral_sats=HEDGER_REQUIRED + 7,
            hp_collateral_sats=HP_REQUIRED + 11)
        result = settle_at_maturity(book)
        self.assertTrue(result.applied, result.failures)
        # Spot = strike: no profit either way, excess returned.
        self.assertEqual(result.pnl_sats, 0)
        self.assertEqual(result.hedger_payout_sats,
                         HEDGER_REQUIRED + 7)
        self.assertEqual(result.hp_payout_sats, HP_REQUIRED + 11)

    def test_settle_spot_above_strike_hedger_loses(self):
        book = make_book()
        result = settle_at_maturity(
            book, signed(eur_usd=1.20, twap_end=MATURITY - 60,
                         now=MATURITY))
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.action, forwards.ACTION_SETTLED)
        # (1.08 - 1.20) * EUR 100,000 = USD -12,000, converted
        # at BTC 90,000: floor(-12,000 * 1e8 / 9,000,000 cents)
        # in sats is -13,333,334 (floor, hedger bears <1 sat).
        self.assertEqual(result.pnl_sats, -13_333_334)
        self.assertEqual(result.hedger_payout_sats,
                         HEDGER_REQUIRED - 13_333_334)
        self.assertEqual(result.hp_payout_sats,
                         HP_REQUIRED + 13_333_334)
        entry = result.entry
        # Section 4.4 shape: spot proceeds + forward profit =
        # locked amount, whatever spot did inside the range.
        self.assertEqual(entry["locked_usd_microcents"],
                         NOTIONAL_CENTS * STRIKE_MICRO)
        self.assertEqual(
            entry["spot_proceeds_microcents"]
            + entry["pnl_usd_microcents"],
            entry["locked_usd_microcents"])
        self.assertIsNone(entry["spot_capped"])
        self.assertIsNone(entry["btc_capped"])
        # Conservation exact; premium accounted separately.
        self.assertEqual(result.hedger_payout_sats
                         + result.hp_payout_sats,
                         HEDGER_REQUIRED + HP_REQUIRED)
        self.assertEqual(entry["premium_sats"], PREMIUM_SATS)
        self.assertEqual(book.forward("fwd-1")["status"],
                         "settled")

    def test_settle_spot_below_strike_hedger_gains(self):
        book = make_book()
        result = settle_at_maturity(
            book, signed(eur_usd=0.96, twap_end=MATURITY - 60,
                         now=MATURITY))
        self.assertTrue(result.applied, result.failures)
        # (1.08 - 0.96) * EUR 100,000 = USD +12,000 exactly
        # 13,333,333.33 sats, floored.
        self.assertEqual(result.pnl_sats, 13_333_333)
        self.assertEqual(result.hedger_payout_sats,
                         HEDGER_REQUIRED + 13_333_333)
        self.assertEqual(result.hp_payout_sats,
                         HP_REQUIRED - 13_333_333)
        entry = result.entry
        self.assertEqual(
            entry["spot_proceeds_microcents"]
            + entry["pnl_usd_microcents"],
            entry["locked_usd_microcents"])
        self.assertEqual(result.hedger_payout_sats
                         + result.hp_payout_sats,
                         entry["total_collateral_sats"])

    def test_settle_outside_range_is_bounded_and_flagged(self):
        # Spot 2.00 against strike 0.80 is 2.5x: capped at 2x.
        book = make_book(strike_micro=800_000)
        result = settle_at_maturity(
            book, signed(eur_usd=2.00, twap_end=MATURITY - 60,
                         now=MATURITY))
        self.assertTrue(result.applied, result.failures)
        entry = result.entry
        self.assertEqual(entry["spot_capped"], "high")
        self.assertEqual(entry["spot_clamped_micro"], 1_600_000)
        state = book.forward("fwd-1")
        amounts = forwards.settlement_amounts(
            {**state, "status": "open"}, 2_000_000, P0_CENTS)
        self.assertEqual(result.pnl_sats, amounts["pnl_sats"])
        self.assertGreaterEqual(result.hedger_payout_sats, 0)
        self.assertGreaterEqual(result.hp_payout_sats, 0)
        self.assertEqual(result.hedger_payout_sats
                         + result.hp_payout_sats,
                         entry["total_collateral_sats"])
        # Conversion leg caps too: BTC at 4x P0 clamps to 2x,
        # BTC below 0.5x P0 clamps up; payout stays covered.
        for btc_cents, capped in ((4 * P0_CENTS, "high"),
                                  (P0_CENTS // 4, "low")):
            with self.subTest(btc_cents=btc_cents):
                other = make_book()
                res = settle_at_maturity(
                    other, signed(btc_cents=btc_cents,
                                  eur_usd=0.60,
                                  twap_end=MATURITY - 60,
                                  now=MATURITY))
                self.assertTrue(res.applied, res.failures)
                self.assertEqual(res.entry["btc_capped"], capped)
                self.assertGreaterEqual(res.hedger_payout_sats, 0)
                self.assertGreaterEqual(res.hp_payout_sats, 0)
                self.assertEqual(
                    res.hedger_payout_sats + res.hp_payout_sats,
                    HEDGER_REQUIRED + HP_REQUIRED)

    def test_worst_case_bounds_exactly_cover_collateral(self):
        # Both range corners: hedger worst (spot 2K, BTC 0.5 P0)
        # and HP worst (spot 0.5K, BTC 0.5 P0) pay out >= 0 and
        # drain the losing side to (nearly) zero, never below.
        state = make_book().forward("fwd-1")
        hedger_worst = forwards.settlement_amounts(
            state, 2 * STRIKE_MICRO, P0_CENTS // 2)
        self.assertEqual(hedger_worst["hedger_payout_sats"], 0)
        self.assertEqual(hedger_worst["hp_payout_sats"],
                         HEDGER_REQUIRED + HP_REQUIRED)
        hp_worst = forwards.settlement_amounts(
            state, STRIKE_MICRO // 2, P0_CENTS // 2)
        self.assertEqual(hp_worst["hp_payout_sats"], 0)
        self.assertEqual(hp_worst["hedger_payout_sats"],
                         HEDGER_REQUIRED + HP_REQUIRED)

    def test_early_settlement_refuses_without_burning_round(self):
        book = make_book()
        rnd = signed(eur_usd=1.20)
        with self.assertRaises(forwards.ForwardError):
            book.settle("fwd-1", rnd, stress_fired=False,
                        breaker_active=False, now=NOW)
        # Nothing booked or journaled; the same round still
        # books as a check, proving it was not burned.
        self.assertEqual(len(book.booking_ledger), 1)  # pin only
        self.assertEqual(len(book.journal), 1)         # open only
        result = book.check("fwd-1", rnd, stress_fired=False,
                            breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(book.forward("fwd-1")["status"], "open")

    def test_check_flags_trigger_boundaries_and_lapses(self):
        book = make_book()
        # Exactly +30% of 1.08 is 1.404; exactly -30% is 0.756.
        for eur_usd in (1.404, 0.756):
            with self.subTest(eur_usd=eur_usd):
                other = make_book()
                result = other.check(
                    "fwd-1", signed(eur_usd=eur_usd),
                    stress_fired=False, breaker_active=False,
                    now=NOW)
                self.assertTrue(result.applied, result.failures)
                self.assertEqual(result.action,
                                 forwards.ACTION_CHECKED_DUE)
                self.assertTrue(result.due)
                self.assertEqual(result.entry["due_reason"],
                                 "trigger")
                self.assertTrue(other.is_due("fwd-1"))
        result = book.check("fwd-1", signed(eur_usd=1.404),
                            stress_fired=False,
                            breaker_active=False, now=NOW)
        self.assertTrue(result.due)
        # Price reverts inside the band: flag lapses on check.
        result = book.check(
            "fwd-1", signed(eur_usd=1.10, twap_end=NOW - 30),
            stress_fired=False, breaker_active=False, now=NOW)
        self.assertEqual(result.action,
                         forwards.ACTION_CHECKED_NOT_DUE)
        self.assertFalse(book.is_due("fwd-1"))
        # Maturity alone flags due with its own reason.
        result = book.check(
            "fwd-1", signed(twap_end=MATURITY - 60, now=MATURITY),
            stress_fired=False, breaker_active=False, now=MATURITY)
        self.assertEqual(result.entry["due_reason"], "maturity")
        self.assertTrue(result.due)

    def test_roll_reanchors_exact_and_successor_settles(self):
        book = make_book()
        book.check("fwd-1", signed(eur_usd=1.404),
                   stress_fired=False, breaker_active=False,
                   now=NOW)
        roll_now = NOW + 3600
        result = book.roll(
            "fwd-1",
            signed(eur_usd=1.404, twap_end=roll_now - 60,
                   now=roll_now),
            premium_sats=40_000, stress_fired=False,
            breaker_active=False, now=roll_now)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(result.action, forwards.ACTION_ROLLED)
        self.assertEqual(result.successor_forward_id, "fwd-1#f1")
        entry = result.entry
        successor = book.forward("fwd-1#f1")
        self.assertEqual(successor["status"], "open")
        self.assertEqual(successor["strike_micro"], 1_404_000)
        self.assertEqual(successor["maturity"], MATURITY)
        self.assertIsNone(successor["tenor_days"])
        self.assertEqual(successor["premium_sats"], 40_000)
        self.assertEqual(book.forward("fwd-1")["status"],
                         "rolled")
        # Top-ups/excesses exact against re-derived collateral,
        # and conservation across the roll.
        hedger_required, hp_required = \
            forwards.required_collateral_sats(
                NOTIONAL_CENTS, 1_404_000, P0_CENTS)
        self.assertEqual(entry["successor_hedger_required_sats"],
                         hedger_required)
        self.assertEqual(entry["successor_hp_required_sats"],
                         hp_required)
        self.assertEqual(
            entry["hedger_top_up_sats"] - entry["hedger_excess_sats"],
            hedger_required - result.hedger_payout_sats)
        self.assertEqual(
            entry["hp_top_up_sats"] - entry["hp_excess_sats"],
            hp_required - result.hp_payout_sats)
        self.assertEqual(
            HEDGER_REQUIRED + HP_REQUIRED
            + entry["hedger_top_up_sats"] + entry["hp_top_up_sats"],
            hedger_required + hp_required
            + entry["hedger_excess_sats"] + entry["hp_excess_sats"])
        # Successor settles at the original maturity at its
        # re-anchored strike: no profit at spot = strike.
        settled = book.settle(
            "fwd-1#f1",
            signed(eur_usd=1.404, twap_end=MATURITY - 60,
                   now=MATURITY),
            stress_fired=False, breaker_active=False, now=MATURITY)
        self.assertTrue(settled.applied, settled.failures)
        self.assertEqual(settled.pnl_sats, 0)
        self.assertEqual(settled.hedger_payout_sats,
                         hedger_required)
        self.assertEqual(settled.hp_payout_sats, hp_required)

    def test_roll_refusals_do_not_burn_round(self):
        book = make_book()
        # Inside +-30%: not due.
        rnd = signed(eur_usd=1.20)
        with self.assertRaises(forwards.ForwardError):
            book.roll("fwd-1", rnd, premium_sats=1,
                      stress_fired=False, breaker_active=False,
                      now=NOW)
        result = book.check("fwd-1", rnd, stress_fired=False,
                            breaker_active=False, now=NOW)
        self.assertTrue(result.applied, result.failures)
        # At/after maturity: settle, do not roll.
        matured = signed(eur_usd=1.404, twap_end=MATURITY - 60,
                         now=MATURITY)
        with self.assertRaises(forwards.ForwardError):
            book.roll("fwd-1", matured, premium_sats=1,
                      stress_fired=False, breaker_active=False,
                      now=MATURITY)
        settled = book.settle("fwd-1", matured,
                              stress_fired=False,
                              breaker_active=False, now=MATURITY)
        self.assertTrue(settled.applied, settled.failures)

    def test_breaker_rejects_normal_tier_then_stress_books(self):
        book = make_book()
        normal = signed(twap_end=MATURITY - 60, now=MATURITY)
        result = book.settle("fwd-1", normal, stress_fired=False,
                             breaker_active=True, now=MATURITY)
        self.assertFalse(result.applied)
        self.assertEqual(result.action,
                         forwards.ACTION_SETTLE_REFUSED)
        self.assertTrue(any("stress" in failure
                            for failure in result.failures))
        # State unchanged and retryable; rejection journaled.
        self.assertEqual(book.forward("fwd-1")["status"], "open")
        self.assertEqual(book.journal[-1]["outcome"], "rejected")
        stress = signed(tier="stress", twap_end=MATURITY - 30,
                        now=MATURITY)
        result = book.settle("fwd-1", stress, stress_fired=False,
                             breaker_active=True, now=MATURITY)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(book.forward("fwd-1")["status"],
                         "settled")
        # roll_check under a breaker likewise needs stress tier.
        other = make_book()
        result = other.check("fwd-1", signed(eur_usd=1.404),
                             stress_fired=False,
                             breaker_active=True, now=NOW)
        self.assertFalse(result.applied)
        self.assertEqual(result.action,
                         forwards.ACTION_CHECK_REFUSED)
        self.assertFalse(other.is_due("fwd-1"))

    def test_round_books_once_and_settlement_single_use(self):
        book = make_book()
        book.open_forward(
            "fwd-2", hedger_id="hedger-1", hp_id="hp-1",
            eur_notional_cents=NOTIONAL_CENTS,
            strike_micro=STRIKE_MICRO,
            inception_btc_usd_cents=P0_CENTS,
            premium_sats=PREMIUM_SATS, tenor_days=7,
            inception_at=NOW, oracle_set_id=ORACLE_SET_ID,
            tier_pubkeys=TIER_PUBKEYS)
        rnd = signed(eur_usd=1.404)
        first = book.check("fwd-1", rnd, stress_fired=False,
                           breaker_active=False, now=NOW)
        self.assertTrue(first.applied, first.failures)
        # Same round against another forward: replay refused,
        # recorded, state unchanged.
        replay = book.check("fwd-2", rnd, stress_fired=False,
                            breaker_active=False, now=NOW)
        self.assertFalse(replay.applied)
        self.assertTrue(any("already booked" in failure
                            for failure in replay.failures))
        self.assertFalse(book.is_due("fwd-2"))
        settle_at_maturity(book)
        with self.assertRaises(forwards.ForwardError):
            settle_at_maturity(
                book, signed(twap_end=MATURITY - 30, now=MATURITY))

    def test_roundtrip_load_and_continue(self):
        book = make_book()
        book.check("fwd-1", signed(eur_usd=1.404),
                   stress_fired=False, breaker_active=False,
                   now=NOW)
        book.roll("fwd-1",
                  signed(eur_usd=1.404, twap_end=NOW + 3540,
                         now=NOW + 3600),
                  premium_sats=40_000, stress_fired=False,
                  breaker_active=False, now=NOW + 3600)
        loaded = forwards.ForwardBook.from_dict(
            copy.deepcopy(book.to_dict()))
        self.assertEqual(loaded.to_dict(), book.to_dict())
        self.assertEqual(loaded.forward("fwd-1#f1")["strike_micro"],
                         1_404_000)
        result = loaded.settle(
            "fwd-1#f1",
            signed(eur_usd=1.20, twap_end=MATURITY - 60,
                   now=MATURITY),
            stress_fired=False, breaker_active=False, now=MATURITY)
        self.assertTrue(result.applied, result.failures)
        reloaded = forwards.ForwardBook.from_dict(
            copy.deepcopy(loaded.to_dict()))
        self.assertEqual(reloaded.to_dict(), loaded.to_dict())

    def test_forged_amounts_fail_load_with_hashes_recomputed(self):
        book = make_book()
        settle_at_maturity(
            book, signed(eur_usd=1.20, twap_end=MATURITY - 60,
                         now=MATURITY))
        base = book.to_dict()

        def rehash(data):
            prev = "0" * 64
            for entry in data["journal"]:
                entry["prev_hash"] = prev
                body = {k: v for k, v in entry.items()
                        if k != "entry_hash"}
                entry["entry_hash"] = hashlib.sha256(
                    b"sfd-forwards-v1\n" + json.dumps(
                        body, sort_keys=True,
                        separators=(",", ":")).encode()).hexdigest()
                prev = entry["entry_hash"]
            return data

        forgeries = []
        forged = copy.deepcopy(base)
        forged["journal"][1]["hedger_payout_sats"] += 1
        forgeries.append(forged)
        forged = copy.deepcopy(base)
        forged["journal"][1]["pnl_sats"] = 0
        forgeries.append(forged)
        forged = copy.deepcopy(base)
        forged["journal"][1]["premium_sats"] = 0
        forgeries.append(forged)
        forged = copy.deepcopy(base)
        forged["journal"][0]["hedger_required_sats"] -= 1
        forgeries.append(forged)
        forged = copy.deepcopy(base)
        forged["journal"][0]["maturity"] += 86_400
        forgeries.append(forged)
        forged = copy.deepcopy(base)
        forged["journal"][1]["spot_capped"] = "high"
        forgeries.append(forged)
        for forged in forgeries:
            with self.assertRaises(forwards.ForwardError):
                forwards.ForwardBook.from_dict(rehash(forged))
        # A booking made by bypassing the book does not load:
        # append a valid check booking directly to the ledger.
        bypassed = copy.deepcopy(base)
        ledger_book = make_book()
        ledger_book.check("fwd-1", signed(eur_usd=1.404),
                          stress_fired=False, breaker_active=False,
                          now=NOW)
        bypassed["booking"] = ledger_book.to_dict()["booking"]
        with self.assertRaises(forwards.ForwardError):
            forwards.ForwardBook.from_dict(bypassed)


if __name__ == "__main__":
    unittest.main()
