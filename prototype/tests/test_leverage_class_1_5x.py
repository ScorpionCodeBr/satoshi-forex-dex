# B10 1.5x leverage class (DECISIONS.md section 21), Python front:
# the locked CET grid vectors (the Rust front pins the same
# numbers), engine journal with legacy replay, insurance gap,
# wired economics per class, auto-roll / chain plan, and the DLC
# announcement grids. Offline emulation only: test keys, labelled
# fake chain view, no real funds, no mainnet, no token.
#
# Locked specification under test: C = floor(M*1e8/P0) is the user
# side; 2x HP=C total 2C (legacy grid bit for bit); 1.5x HP=2C
# total 3C, price_i = round_half_up(P0*(60+i)/180), i=0..300,
# price_bps = round_half_up((60+i)*500/9), gap strictly below the
# step-0 price, vault id byte 0x15 after the currency tag.

import copy
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import autoroll  # noqa: E402
import dlc  # noqa: E402
import economics_wiring as ew  # noqa: E402
import engine  # noqa: E402
import hp_capacity as hc  # noqa: E402
import insurance  # noqa: E402
import keeper_chain  # noqa: E402
import lifecycle  # noqa: E402
import test_economics_wiring as W  # noqa: E402
import test_lifecycle as LF  # noqa: E402
from prototype.oracle import threshold_dlc as td  # noqa: E402

NOW = W.NOW
DAY = 86_400
MINT = 10_000            # 100.00 face, the vector vault
P0 = 9_000_000


def rhu(n, d):
    """Independent round-half-up, restated for the tests."""
    return (2 * n + d) // (2 * d)


def opened(cls="1.5x", vault_id="v1", currency="USD", mint=MINT):
    eng = engine.Engine()
    eng.open_vault(vault_id, currency=currency, mint_cents=mint,
                   user_pubkey=W.USER_KEY, hp_pubkey=W.HP_KEY,
                   oracle_set_id=W.SET_ID, tier_pubkeys=W.TIER_PUBKEYS,
                   leverage_class=cls)
    return eng


def minted(cls="1.5x", **kw):
    eng = opened(cls, **kw)
    r = eng.mint(kw.get("vault_id", "v1"), W.signed(),
                 stress_fired=False, breaker_active=False, now=NOW)
    assert r.applied, r.failures
    return eng


def rechain(journal):
    """Recompute a journal hash chain the way a tamperer would."""
    prev = engine.GENESIS_PREV_HASH
    for entry in journal:
        entry["prev_hash"] = prev
        entry["entry_hash"] = engine._entry_hash(entry)
        prev = entry["entry_hash"]
    return journal


class TestGridVectors(unittest.TestCase):
    def test_usd_vectors_locked(self):
        self.assertEqual(lifecycle.collateral_sats(P0, MINT), 111_111)
        self.assertEqual(
            lifecycle.total_collateral_sats(111_111, "1.5x"), 333_333)
        rows = {0: (3_333, 3_000_000, 333_333, 0),
                1: (3_389, 3_050_000, 327_869, 5_464),
                60: (6_667, 6_000_000, 166_667, 166_666),
                120: (10_000, 9_000_000, 111_111, 222_222),
                300: (20_000, 18_000_000, 55_556, 277_777)}
        for step, expect in rows.items():
            cet = lifecycle.cet_payout(P0, MINT, 333_333, step, "1.5x")
            self.assertEqual(
                (cet["price_bps"], cet["price_cents"],
                 cet["user_sats"], cet["hp_sats"]), expect, step)

    def test_eur_vectors_locked(self):
        p0 = 8_333_333
        self.assertEqual(lifecycle.collateral_sats(p0, MINT), 120_000)
        rows = {0: (2_777_778, 360_000, 0),
                120: (8_333_333, 120_000, 240_000),
                300: (16_666_666, 60_000, 300_000)}
        for step, expect in rows.items():
            cet = lifecycle.cet_payout(p0, MINT, 360_000, step, "1.5x")
            self.assertEqual(
                (cet["price_cents"], cet["user_sats"], cet["hp_sats"]),
                expect, step)

    def test_2x_grid_unchanged_including_double_rounding(self):
        rows = {0: (5_000, 4_500_000, 222_222, 0),
                100: (10_000, 9_000_000, 111_111, 111_111),
                300: (20_000, 18_000_000, 55_556, 166_666)}
        for step, expect in rows.items():
            cet = lifecycle.cet_payout(P0, MINT, 222_222, step)
            self.assertEqual(
                (cet["price_bps"], cet["price_cents"],
                 cet["user_sats"], cet["hp_sats"]), expect, step)
        # Legacy double rounding witness: exact nearest step is 0,
        # the bps-then-step legacy path lands on 1. It must stay 1.
        self.assertEqual(
            lifecycle.cet_for_price(P0, MINT, 222_222, 4_522_057)["step"],
            1)
        self.assertEqual(lifecycle.cet_range_label("2x"), "[0.5x, 2.0x]")

    def test_conservation_and_shape_all_301_both_classes(self):
        for cls, total, peg in (("2x", 222_222, 100),
                                ("1.5x", 333_333, 120)):
            prev_price, prev_user = 0, total + 1
            for step in range(301):
                cet = lifecycle.cet_payout(P0, MINT, total, step, cls)
                self.assertEqual(cet["user_sats"] + cet["hp_sats"],
                                 total, (cls, step))
                self.assertGreater(cet["price_cents"], prev_price)
                self.assertLessEqual(cet["user_sats"], prev_user)
                self.assertEqual(
                    lifecycle.cet_for_price(
                        P0, MINT, total, cet["price_cents"], cls)["step"],
                    step, (cls, step))
                prev_price, prev_user = cet["price_cents"], \
                    cet["user_sats"]
            self.assertEqual(
                lifecycle.cet_payout(P0, MINT, total, peg,
                                     cls)["price_cents"], P0)
            self.assertEqual(
                lifecycle.cet_payout(P0, MINT, total, 0,
                                     cls)["hp_sats"], 0)

    def test_1_5x_boundaries_and_gap_rule(self):
        cet = lambda p: lifecycle.cet_for_price(P0, MINT, 333_333, p,
                                                "1.5x")  # noqa: E731
        self.assertIsNone(cet(2_999_999))
        self.assertEqual(cet(3_000_000)["step"], 0)
        self.assertEqual(cet(18_000_000)["step"], 300)
        self.assertIsNone(cet(18_000_001))
        # Halfway between steps 0/1 rounds up; a cent below stays.
        self.assertEqual(cet(3_025_000)["step"], 1)
        self.assertEqual(cet(3_024_999)["step"], 0)
        # -60% has a 1.5x CET and no 2x CET.
        self.assertEqual((cet(3_600_000)["step"],
                          cet(3_600_000)["user_sats"],
                          cet(3_600_000)["hp_sats"]),
                         (12, 277_778, 55_555))
        self.assertIsNone(lifecycle.cet_for_price(P0, MINT, 222_222,
                                                  3_600_000))
        # EUR cent-rounding edge: step-0 price 2,777,778 sits above
        # the rational P0/3; gap is judged against the CET price, so
        # no cent is both (or neither) gap- and CET-settleable.
        p0 = 8_333_333
        self.assertTrue(lifecycle.below_cet_floor(p0, 2_777_777, "1.5x"))
        self.assertIsNone(lifecycle.cet_for_price(p0, MINT, 360_000,
                                                  2_777_777, "1.5x"))
        self.assertFalse(lifecycle.below_cet_floor(p0, 2_777_778, "1.5x"))
        # 2x legacy rule, exact.
        self.assertTrue(lifecycle.below_cet_floor(P0, 4_499_999))
        self.assertFalse(lifecycle.below_cet_floor(P0, 4_500_000))
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.cet_payout(P0, MINT, 333_333, 0, "3x")

    def test_vault_id_class_byte(self):
        args = (LF.USER_PK, LF.HP_PK, "USD", P0, MINT, NOW)
        legacy = lifecycle.vault_id_hex(*args)
        self.assertEqual(legacy, lifecycle.vault_id_hex(*args, "2x"))
        h = hashlib.sha256()
        h.update(LF.USER_PK + LF.HP_PK + bytes([0x55, 0x15]))
        for value in (P0, MINT, NOW):
            h.update(value.to_bytes(8, "big"))
        self.assertEqual(lifecycle.vault_id_hex(*args, "1.5x"),
                         h.hexdigest())
        self.assertNotEqual(legacy, h.hexdigest())
        # dlc.py mirror agrees.
        self.assertEqual(
            dlc.vault_id(LF.USER_PK, LF.HP_PK, "USD", P0, MINT, NOW,
                         "1.5x").hex(), h.hexdigest())


class TestLifecycleLedger(unittest.TestCase):
    def _ledger(self, tmp):
        ledger = lifecycle.Ledger(Path(tmp) / "ledger.jsonl")
        ledger.pin_oracle(LF.PUBKEY)
        return ledger

    def test_mint_settle_minus_60_and_roll_minus_30_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self._ledger(tmp)
            vault = lifecycle.mint(
                ledger, currency="USD", p0_cents=P0, mint_cents=MINT,
                user_pubkey=LF.USER_PK, hp_pubkey=LF.HP_PK,
                created_at=NOW - DAY, leverage_class="1.5x")
            self.assertEqual((vault["collateral_sats_per_side"],
                              vault["total_sats"]), (111_111, 333_333))
            entry = lifecycle.settle(
                ledger, vault_id=vault["vault_id"],
                attestation=LF.signed_round(36_000.0),
                oracle_pubkey=LF.PUBKEY, now=NOW)
            s = entry["settlement"]
            self.assertEqual((s["cet_step"], s["user_sats"], s["hp_sats"]),
                             (12, 277_778, 55_555))
            status = lifecycle.Ledger(ledger.path).status()
            self.assertEqual(status["mint_record_mismatch_vaults"], [])
            self.assertEqual(status["close_record_mismatch_vaults"], [])
            self.assertEqual(status["unaudited_field_entries"], [])
        with tempfile.TemporaryDirectory() as tmp:
            ledger = self._ledger(tmp)
            vault = lifecycle.mint(
                ledger, currency="USD", p0_cents=P0, mint_cents=MINT,
                user_pubkey=LF.USER_PK, hp_pubkey=LF.HP_PK,
                created_at=NOW - DAY, leverage_class="1.5x")
            entry = lifecycle.roll(
                ledger, vault_id=vault["vault_id"],
                attestation=LF.signed_round(63_000.0),
                oracle_pubkey=LF.PUBKEY, now=NOW)
            # Independent arithmetic: CET at 6,300,000, C_new, 2C_new.
            user = min(333_333, rhu(MINT * 10 ** 8, 6_300_000))
            c_new = MINT * 10 ** 8 // 6_300_000
            self.assertEqual(entry["hp_top_up_sats"],
                             2 * c_new - (333_333 - user))
            self.assertEqual(entry["hp_top_up_sats"], 142_857)
            new = ledger.vaults()[entry["new_vault_id"]]
            self.assertEqual((new["leverage_class"], new["total_sats"]),
                             ("1.5x", 3 * c_new))
            status = lifecycle.Ledger(ledger.path).status()
            self.assertEqual(status["mint_record_mismatch_vaults"], [])
            self.assertEqual(status["close_record_mismatch_vaults"], [])


class TestEngine(unittest.TestCase):
    def test_open_class_terms_and_refusals(self):
        eng = opened()
        self.assertEqual(eng.journal[0]["leverage_class"], "1.5x")
        with self.assertRaises(engine.EngineError):
            opened(cls="3x")
        with self.assertRaises(engine.EngineError):
            eng.open_vault("v1", currency="USD", mint_cents=MINT,
                           user_pubkey=W.USER_KEY, hp_pubkey=W.HP_KEY,
                           oracle_set_id=W.SET_ID,
                           tier_pubkeys=W.TIER_PUBKEYS,
                           leverage_class="2x")
        # Identical re-open stays idempotent.
        self.assertEqual(eng.open_vault(
            "v1", currency="USD", mint_cents=MINT,
            user_pubkey=W.USER_KEY, hp_pubkey=W.HP_KEY,
            oracle_set_id=W.SET_ID, tier_pubkeys=W.TIER_PUBKEYS,
            leverage_class="1.5x")["seq"], 0)

    def test_mint_and_redeem_minus_60_where_2x_has_no_cet(self):
        eng = minted()
        state = eng.vault("v1")
        self.assertEqual((state["collateral_sats_per_side"],
                          state["total_sats"]), (111_111, 333_333))
        rnd = W.signed(price=3_600_000, spot_usd=36_000.0,
                       epoch=NOW + DAY)
        r = eng.redeem("v1", rnd, stress_fired=False,
                       breaker_active=False, now=NOW + DAY)
        self.assertTrue(r.applied, r.failures)
        self.assertEqual((r.entry["cet_step"], r.entry["user_sats"],
                          r.entry["hp_sats"]), (12, 277_778, 55_555))
        loaded = engine.Engine.from_dict(eng.to_dict())
        self.assertEqual(loaded.journal, eng.journal)
        eng2 = minted("2x")
        with self.assertRaises(engine.EngineError):
            eng2.redeem("v1", rnd, stress_fired=False,
                        breaker_active=False, now=NOW + DAY)

    def test_roll_minus_30_exact_top_ups_and_successor_class(self):
        eng = minted()
        r = eng.roll("v1", "v2",
                     W.signed(price=6_300_000, spot_usd=63_000.0,
                              epoch=NOW + DAY),
                     stress_fired=False, breaker_active=False,
                     now=NOW + DAY)
        self.assertTrue(r.applied, r.failures)
        e = r.entry
        user = min(333_333, rhu(MINT * 10 ** 8, 6_300_000))
        hp = 333_333 - user
        c_new = MINT * 10 ** 8 // 6_300_000
        self.assertEqual((user, hp, c_new), (158_730, 174_603, 158_730))
        self.assertEqual(e["user_top_up_sats"], max(0, c_new - user))
        self.assertEqual(e["user_excess_sats"], max(0, user - c_new))
        self.assertEqual(e["hp_top_up_sats"], 2 * c_new - hp)
        self.assertEqual(e["hp_top_up_sats"], 142_857)
        self.assertEqual(e["hp_excess_sats"], 0)
        self.assertEqual(e["new_total_sats"], 3 * c_new)
        self.assertEqual(
            333_333 + e["user_top_up_sats"] + e["hp_top_up_sats"],
            e["new_total_sats"] + e["user_excess_sats"]
            + e["hp_excess_sats"])
        successor = eng.vault("v2")
        self.assertEqual((successor["leverage_class"],
                          successor["total_sats"]), ("1.5x", 3 * c_new))
        loaded = engine.Engine.from_dict(eng.to_dict())
        self.assertEqual(loaded.vault("v2")["leverage_class"], "1.5x")

    def test_roll_plus_30_hp_excess_against_2c(self):
        eng = minted()
        r = eng.roll("v1", "v2",
                     W.signed(price=11_700_000, spot_usd=117_000.0,
                              epoch=NOW + DAY),
                     stress_fired=False, breaker_active=False,
                     now=NOW + DAY)
        self.assertTrue(r.applied, r.failures)
        user = min(333_333, rhu(MINT * 10 ** 8, 11_700_000))
        c_new = MINT * 10 ** 8 // 11_700_000
        self.assertEqual(r.entry["hp_excess_sats"],
                         (333_333 - user) - 2 * c_new)
        self.assertEqual(r.entry["hp_excess_sats"], 76_923)
        self.assertEqual(r.entry["hp_top_up_sats"], 0)

    def test_gap_minus_70_and_insurance_obligation(self):
        eng = opened()
        keeper = insurance.InsuranceKeeper(eng)
        r = keeper.mint("v1", W.signed(), stress_fired=False,
                        breaker_active=False, now=NOW)
        self.assertTrue(r.applied, r.failures)
        # -60% is NOT a gap at 1.5x: pre-check refuses, round unburned.
        with self.assertRaises(insurance.InsuranceError):
            keeper.gap_settle(
                "v1", W.signed(price=3_600_000, spot_usd=36_000.0,
                               epoch=NOW + DAY),
                stress_fired=False, breaker_active=False, now=NOW + DAY)
        r = keeper.gap_settle(
            "v1", W.signed(price=2_700_000, spot_usd=27_000.0,
                           epoch=NOW + DAY),
            stress_fired=False, breaker_active=False, now=NOW + DAY)
        self.assertTrue(r.applied, r.failures)
        self.assertEqual((r.engine_entry["total_sats"],
                          r.engine_entry["user_sats"],
                          r.engine_entry["hp_sats"]),
                         (333_333, 333_333, 0))
        entry = [e for e in keeper.journal
                 if e["kind"] == "gap_settlement"][0]
        owed = -(-MINT * 10 ** 8 // 2_700_000)
        deductible = owed * 50 // 10_000
        self.assertEqual((owed, deductible), (370_371, 1_851))
        self.assertEqual(entry["owed_sats"], owed)
        self.assertEqual(entry["total_collateral_sats"], 333_333)
        self.assertEqual(entry["shortfall_sats"],
                         owed - 333_333 - deductible)
        self.assertEqual(entry["shortfall_sats"], 35_187)
        insurance.InsuranceKeeper.from_dict(keeper.to_dict())

    def test_legacy_journal_without_class_loads_as_2x(self):
        eng = minted("2x")
        r = eng.redeem("v1", W.signed(price=6_300_000, spot_usd=63_000.0,
                                      epoch=NOW + DAY),
                       stress_fired=False, breaker_active=False,
                       now=NOW + DAY)
        self.assertTrue(r.applied, r.failures)
        data = eng.to_dict()
        del data["journal"][0]["leverage_class"]
        rechain(data["journal"])
        loaded = engine.Engine.from_dict(copy.deepcopy(data))
        self.assertEqual(loaded.vault("v1")["leverage_class"], "2x")
        self.assertEqual(loaded.journal, data["journal"])  # legacy shape
        self.assertEqual(loaded.vault("v1")["total_sats"], 222_222)

    def test_tampered_class_or_total_fails_replay(self):
        eng = minted()
        for mutate in (
                lambda j: j[0].update(leverage_class="2x"),
                lambda j: j[0].update(leverage_class="3x"),
                lambda j: j[1].update(total_sats=222_222)):
            data = eng.to_dict()
            mutate(data["journal"])
            rechain(data["journal"])
            with self.assertRaises(engine.EngineError):
                engine.Engine.from_dict(data)


def wired(cls="1.5x", currency="USD", capacity=W.CAPACITY,
          price=W.BASE, register_cls=None, vault_id="v1"):
    m = ew.WiredMotor(W.FakeChain())
    m.register_capacity(hc.sign_commitment(W.HP_SECRET, {
        "hp_pubkey": W.HP_XONLY, "currency": currency,
        "leverage_class": register_cls or cls,
        "capacity_cents": capacity, "bond_txid": "cd" * 32,
        "bond_vout": 0, "valid_from": NOW - DAY,
        "valid_until": NOW + 10 * 365 * DAY, "sequence": 1,
        "mining_cap_sat_vb": 20}), now=NOW, price_cents_per_btc=price)
    m.open_vault(vault_id, currency=currency, mint_cents=W.MINT,
                 user_pubkey=W.USER_KEY, hp_pubkey=W.HP_KEY,
                 oracle_set_id=W.SET_ID, tier_pubkeys=W.TIER_PUBKEYS,
                 leverage_class=cls)
    return m


class TestWiring(unittest.TestCase):
    def test_default_policy_is_a_default_not_a_gate(self):
        self.assertEqual(ew.default_leverage_class(
            mature=False, fund_coverage_bps=500), "1.5x")
        self.assertEqual(ew.default_leverage_class(
            mature=True, fund_coverage_bps=249), "1.5x")
        self.assertEqual(ew.default_leverage_class(
            mature=True, fund_coverage_bps=None), "1.5x")
        self.assertEqual(ew.default_leverage_class(
            mature=True, fund_coverage_bps=250), "2x")
        with self.assertRaises(ew.WiringError):
            ew.default_leverage_class(mature=True, fund_coverage_bps=-1)

    def test_bond_200_percent_and_cross_class_capacity_refuses(self):
        lock = W.CAPACITY * 200 * 10 ** 8
        self.assertEqual(hc.required_bond_sats(W.CAPACITY, "1.5x",
                                               W.BASE),
                         -(-lock // (100 * W.BASE)))
        for cls, other in (("1.5x", "2x"), ("2x", "1.5x")):
            m = wired(cls=cls, register_cls=other)
            with self.assertRaises(hc.CapacityError, msg=(cls, other)):
                m.mint("v1", W.signed(), stress_fired=False,
                       breaker_active=False, now=NOW)
            self.assertIsNone(m.registry.reservation("v1"))

    def test_funding_on_notional_equal_at_equal_utilisation(self):
        entries = {}
        for cls in ("2x", "1.5x"):
            m = wired(cls=cls)
            r = m.mint("v1", W.signed(), stress_fired=False,
                       breaker_active=False, now=NOW)
            self.assertTrue(r.applied, r.failures)
            entries[cls] = m.accrue_funding("v1", W.MATURITY)
            self.assertEqual(m.engine.vault("v1")["total_sats"],
                             (2 if cls == "2x" else 3) * 11_111_111)
        a, b = entries["2x"], entries["1.5x"]
        self.assertEqual(
            (a["utilisation_bps"], a["rate_bps"], a["amount_sats"],
             a["collateral_sats_per_side"]),
            (b["utilisation_bps"], b["rate_bps"], b["amount_sats"],
             b["collateral_sats_per_side"]))
        self.assertGreater(b["amount_sats"], 0)

    def test_end_to_end_roll_surcharge_m8_and_replay(self):
        m = wired()
        with self.assertRaises(ew.WiringError):
            m.mint("v1", W.signed(), stress_fired=False,
                   breaker_active=False, now=NOW, leverage_class="2x")
        r = m.mint("v1", W.signed(spot_usd=85_500.0), stress_fired=False,
                   breaker_active=False, now=NOW)
        self.assertTrue(r.applied, r.failures)
        m8 = [e for e in m.keeper.journal
              if e["kind"] == "divergence_fee"][0]
        self.assertEqual(m8["base_sats"], 11_111_111)  # C, not 3C
        self.assertEqual(m.registry.reservation("v1")["leverage_class"],
                         "1.5x")
        r = m.roll("v1", "v2",
                   W.signed(price=6_300_000, spot_usd=63_000.0,
                            epoch=NOW + DAY),
                   stress_fired=False, breaker_active=False,
                   now=NOW + DAY, actual_fee_rate_sat_vb=100)
        self.assertTrue(r.applied, r.failures)
        c_new = W.MINT * 10 ** 8 // 6_300_000
        self.assertEqual(r.engine_entry["new_total_sats"], 3 * c_new)
        self.assertGreater(r.engine_entry["hp_top_up_sats"], 0)
        surcharges = [e for e in m.keeper.journal
                      if e["kind"] == "mining_surcharge"]
        self.assertEqual(len(surcharges), 2)
        for e in surcharges:
            self.assertEqual(e["holder_reimburses_hp_sats"],
                             e["vsize_vb"] * 20)
        self.assertEqual(m.registry.reservation("v2")["leverage_class"],
                         "1.5x")
        self.assertEqual(m.engine.vault("v2")["leverage_class"], "1.5x")
        loaded = ew.WiredMotor.from_dict(m.to_dict(), W.FakeChain())
        self.assertEqual(loaded.journal, m.journal)
        self.assertEqual(loaded.engine.vault("v2")["total_sats"],
                         3 * c_new)

    def test_eur_1_5x_mint_and_brl_still_outside(self):
        rnd = W.signed()
        price = rnd["btc_eur_derived_cents"]
        m = wired(currency="EUR", price=price)
        r = m.mint("v1", rnd, stress_fired=False, breaker_active=False,
                   now=NOW)
        self.assertTrue(r.applied, r.failures)
        c = W.MINT * 10 ** 8 // price
        self.assertEqual(m.engine.vault("v1")["total_sats"], 3 * c)
        ew.WiredMotor.from_dict(m.to_dict(), W.FakeChain())
        with self.assertRaises(ew.WiringError):
            m.open_vault("brl", currency="BRL", mint_cents=W.MINT,
                         user_pubkey=W.USER_KEY, hp_pubkey=W.HP_KEY,
                         oracle_set_id=W.SET_ID,
                         tier_pubkeys=W.TIER_PUBKEYS,
                         leverage_class="1.5x")


class TestKeepersAndDlc(unittest.TestCase):
    def test_autoroll_rolls_at_minus_60_in_1_5x(self):
        eng = minted()
        keeper = autoroll.AutoRollKeeper(eng)
        keeper.watch("v1")
        flagged = keeper.step(
            "v1", W.signed(price=3_600_000, spot_usd=36_000.0,
                           epoch=NOW + DAY),
            stress_fired=False, breaker_active=False, now=NOW + DAY)
        self.assertEqual(flagged.action, autoroll.ACTION_DUE_FLAGGED)
        result = keeper.step(
            "v1", W.signed(price=3_600_000, spot_usd=36_000.0,
                           epoch=NOW + 2 * DAY),
            stress_fired=False, breaker_active=False, now=NOW + 2 * DAY)
        self.assertEqual(result.action, autoroll.ACTION_ROLLED)
        successor = eng.vault(result.successor_vault_id)
        self.assertEqual(successor["leverage_class"], "1.5x")
        self.assertEqual(successor["total_sats"],
                         3 * (MINT * 10 ** 8 // 3_600_000))

    def test_chain_plan_class_grid_and_total(self):
        state = {"p0_cents": P0, "mint_cents": MINT,
                 "total_sats": 333_333, "leverage_class": "1.5x"}
        plan = keeper_chain.plan_roll(state, 6_300_000, cet_fee_sats=200,
                                      roll_fee_sats=200)
        self.assertEqual((plan["step"], plan["new_total_sats"],
                          plan["user_sats"], plan["hp_sats"]),
                         (66, 3 * 158_730, 158_730, 174_603))
        # -60% is a rollable 1.5x grid step; at 2x it is tail
        # 301, settlement-only (pre-tail: no plan at all).
        in_grid = keeper_chain.plan_roll(
            state, 3_600_000, cet_fee_sats=200, roll_fee_sats=200)
        self.assertEqual(in_grid["step"], 12)
        tail = keeper_chain.plan_roll(
            {**state, "leverage_class": "2x", "total_sats": 222_222},
            3_600_000, cet_fee_sats=200, roll_fee_sats=200)
        self.assertEqual((tail["step"], tail["shape"]),
                         (301, "settlement_only"))

    def test_dlc_announcement_and_attest_1_5x(self):
        oracle_secret = (3).to_bytes(32, "big")
        nonce_secret = (5).to_bytes(32, "big")
        vid = lifecycle.vault_id_hex(LF.USER_PK, LF.HP_PK, "USD", P0,
                                     MINT, NOW, "1.5x")
        ann = dlc.make_announcement(
            oracle_secret, nonce_secret, event_id="b10-15x",
            vault_id_hex=vid, currency="USD", maturity=NOW + 7 * DAY,
            now=NOW, leverage_class="1.5x")
        self.assertEqual(dlc.verify_announcement(ann), [])
        self.assertEqual(dlc.announcement_leverage_class(ann), "1.5x")
        for step in range(301):
            self.assertEqual(dlc.price_bps_for_step(step, "1.5x"),
                             lifecycle.cet_price_bps(step, "1.5x"))
        with tempfile.TemporaryDirectory() as tmp:
            registry = str(Path(tmp) / "used.json")
            with self.assertRaises(ValueError):  # 2x bps for step 12
                dlc.attest(ann, oracle_secret, nonce_secret, step=12,
                           price_bps=5_600, user_sats=277_778,
                           hp_sats=55_555, registry_path=registry)
            att = dlc.attest(ann, oracle_secret, nonce_secret, step=12,
                             price_bps=4_000, user_sats=277_778,
                             hp_sats=55_555, registry_path=registry)
            self.assertEqual(att["price_bps"], 4_000)
            self.assertEqual(
                dlc.recover_attestation(ann, registry)["step"], 12)

    def test_threshold_grid_1_5x_and_tier_grid_agreement(self):
        vid = hashlib.sha256(b"b10 1.5x threshold").hexdigest()
        event = td.TierEvent("normal", event_id="b10-15x",
                             vault_id_hex=vid, currency="USD",
                             maturity=NOW + 7 * DAY, now=NOW,
                             leverage_class="1.5x")
        ann = event.announcement
        self.assertEqual(td.verify_announcement(ann), [])
        self.assertEqual(td.announcement_leverage_class(ann), "1.5x")
        self.assertEqual(
            td._outcome_message(ann, 12, 277_778, 55_555),
            td.cet_message(bytes.fromhex(vid), 12, 4_000, 277_778,
                           55_555))
        self.assertTrue(td.outcome_adaptor_point(
            ann, step=12, user_sats=277_778, hp_sats=55_555))
        stress = copy.deepcopy(ann)
        stress.update(tier="stress", threshold=6,
                      grid=dict(td.GRIDS["2x"]))
        failures = td.verify_oracle_set({"normal": ann,
                                         "stress": stress})
        self.assertTrue(any("disagree on grid" in f for f in failures),
                        failures)


if __name__ == "__main__":
    unittest.main()
