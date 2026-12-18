# Geometric grid v2, wired (DECISIONS.md section 39, C8
# remainder 4): the per-vault constant-ratio grid in lifecycle,
# the ledger, the single-oracle and threshold announcements, the
# engine and the WP5 record rules. The Rust rows, ids and
# descriptor bytes are pinned to the same vectors in
# sfd-vault/src/cet.rs and oracle_set.rs.
#
# Measured here, wired code, every US$ 1 (P0 90,000, face 10,000,
# the council scenario): worst in-band holder deviation 23.2 bp
# of face at 2x and 30.0 bp at 1.5x, inside the council's K2
# (50 bp, both classes), against the legacy linear grid's
# -50.4/+83.0 bp. Signed means +0.02/+0.04 bp; mean absolute
# deviation honestly unchanged (11.55/14.93 bp) -- a geometric
# grid spends its steps on the worst case, not the average. The
# deviation stays a bilateral holder/provider transfer the fund
# never sees; the 50 bp deductible is gap first loss only.
# Offline emulation only: test keys, no real funds, no mainnet.

import copy
import hashlib
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import dlc  # noqa: E402
import engine  # noqa: E402
import grid_v2  # noqa: E402
import lifecycle  # noqa: E402
import test_engine as E  # noqa: E402
import test_lifecycle as LF  # noqa: E402
import wp5  # noqa: E402
from prototype.oracle import threshold_dlc as td  # noqa: E402

P0 = 9_000_000
FACE = 1_000_000          # council scenario: face 10,000.00
TOTALS = {"2x": 22_222_222, "1.5x": 33_333_333}
# All 303 rows of the $100 prototype vault, hashed as
# "step:bps:cents:user:hp" comma-joined -- the cross-language
# vector cet.rs asserts byte for byte.
ROWS_SHA256 = {
    ("2x", 9_000_000, 1):
        "2e42a767f25e315497375a0a6ddfd3139dbe033fa7d5a94ce74beadf2a260637",
    ("1.5x", 9_000_000, 1):
        "a666588e1f3612dfa20510135ab3754b3974b131eaaec599ed1c399dbb30dec7",
    ("2x", 9_000_000, 2):
        "1d3d57359829b83b3df0ceb2201884c26af37fa7d52815410750273a5ccdfc5e",
    ("1.5x", 9_000_000, 2):
        "fbca3213fe1819da542321e38596daea139a9d12bae90616ddb4b5ddc1b6c0c7",
    ("2x", 8_333_333, 2):
        "24a392b94b3157bfc4850649c97b3e637657efa837bbf9da287a628839007b5b",
    ("1.5x", 8_333_333, 2):
        "96a5de5444232d28c78aad657689c47d25c8b09cbf62337af0d1237c1817ffb8",
}


def rows_hash(rows):
    return hashlib.sha256(",".join(
        f"{r['step']}:{r['price_bps']}:{r['price_cents']}:"
        f"{r['user_sats']}:{r['hp_sats']}" for r in rows).encode()
    ).hexdigest()


def prototype_rows(cls, p0, version):
    total = lifecycle.total_collateral_sats(
        lifecycle.collateral_sats(p0, 10_000), cls)
    return [lifecycle.cet_payout(p0, 10_000, total, s, cls, version)
            for s in range(lifecycle.OUTCOME_COUNT)]


class PinnedTable(unittest.TestCase):
    def test_table_hashes_labels_peg_and_endpoints(self):
        for cls in ("2x", "1.5x"):
            self.assertEqual(grid_v2.table_sha256(cls),
                             grid_v2.GRID_V2_TABLE_SHA256[cls])
            table = grid_v2.GRID_V2_PPM[cls]
            self.assertEqual(len(table), 301)
            self.assertTrue(all(a < b for a, b in
                                zip(table, table[1:])))
            self.assertEqual(table[grid_v2.GRID_V2_PEG_STEP[cls]],
                             1_000_000)
            labels = [grid_v2.price_bps_label(s, cls)
                      for s in range(301)]
            self.assertEqual(len(set(labels)), 301)
            for p0 in (9_000_000, 8_333_333, 51_300_000, 9_000_001):
                # Boundary cents are the v1 cents, peg is P0 exact.
                self.assertEqual(
                    lifecycle.cet_floor_price_cents(p0, cls, 2),
                    lifecycle.cet_floor_price_cents(p0, cls, 1))
                self.assertEqual(
                    lifecycle.cet_cap_price_cents(p0, cls, 2), 2 * p0)
                self.assertEqual(lifecycle.cet_step_price_cents(
                    p0, grid_v2.GRID_V2_PEG_STEP[cls], cls, 2), p0)

    def test_cents_non_decreasing_at_small_and_odd_prices(self):
        for cls in ("2x", "1.5x"):
            for p0 in list(range(1, 2_000)) + [8_333_333, 9_999_999]:
                prices = [lifecycle.cet_step_price_cents(p0, s, cls, 2)
                          for s in range(301)]
                self.assertTrue(all(a <= b for a, b in
                                    zip(prices, prices[1:])), (cls, p0))

    def test_cross_language_row_vectors_and_legacy_intact(self):
        for (cls, p0, version), want in ROWS_SHA256.items():
            self.assertEqual(rows_hash(prototype_rows(cls, p0,
                                                      version)), want)
        # The legacy selector, double rounding included: the
        # council's wired worst prices still land where they did.
        self.assertEqual(lifecycle.cet_for_price(
            P0, FACE, TOTALS["2x"], 4_522_100, "2x", 1)["step"], 1)
        self.assertEqual(lifecycle.cet_for_price(
            P0, FACE, TOTALS["1.5x"], 3_024_900, "1.5x", 1)["step"], 0)

    def test_unknown_versions_fail_closed(self):
        for bad in (0, 3, True, "2", 2.0, None):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.cet_payout(P0, FACE, TOTALS["2x"], 1,
                                     "2x", bad)
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.below_cet_floor(P0, 1, "2x", bad)


class SelectorAndSweep(unittest.TestCase):
    def test_every_usd1_worst_within_k2_and_conserves(self):
        want = {"2x": (23.2, 0.02, 11.55), "1.5x": (30.0, 0.04, 14.93)}
        for cls in ("2x", "1.5x"):
            devs = []
            p = lifecycle.cet_floor_price_cents(P0, cls, 2)
            while p <= 2 * P0:
                cet = lifecycle.cet_for_price(P0, FACE, TOTALS[cls],
                                              p, cls, 2)
                self.assertIsNotNone(cet)
                self.assertEqual(cet["user_sats"] + cet["hp_sats"],
                                 TOTALS[cls])
                devs.append((cet["user_sats"] * p / 100_000_000
                             - FACE) * 10_000 / FACE)
                p += 100
            worst, mean, mean_abs = want[cls]
            self.assertLessEqual(max(map(abs, devs)), 50.0, cls)  # K2
            self.assertAlmostEqual(max(map(abs, devs)), worst,
                                   places=1)
            self.assertAlmostEqual(sum(devs) / len(devs), mean,
                                   places=2)
            self.assertAlmostEqual(sum(map(abs, devs)) / len(devs),
                                   mean_abs, places=2)
            # Exact interval worst (Fraction, at the midpoints):
            # the sweep cannot hide a worse cent between dollars.
            rows = prototype_rows(cls, P0, 2)[:301]
            total = lifecycle.total_collateral_sats(
                lifecycle.collateral_sats(P0, 10_000), cls)
            exact = Fraction(0)
            for a, b in zip(rows, rows[1:]):
                mid = Fraction(a["price_cents"] + b["price_cents"], 2)
                for r in (a, b):
                    dev = (Fraction(r["user_sats"]) * mid / 100_000_000
                           - 10_000) * 10_000 / 10_000
                    exact = max(exact, abs(dev))
            self.assertLessEqual(float(exact), 50.0)
            self.assertEqual(total, rows[0]["user_sats"]
                             + rows[0]["hp_sats"])

    def test_exact_midpoint_takes_the_lower_step(self):
        # 2x steps 0/1: (4,500,000 + 4,520,844) / 2 = 4,510,422.
        for cls, mid, step in (("2x", 4_510_422, 0),
                               ("1.5x", 3_008_985, 0)):
            self.assertEqual(lifecycle.cet_for_price(
                P0, FACE, TOTALS[cls], mid, cls, 2)["step"], step)
            self.assertEqual(lifecycle.cet_for_price(
                P0, FACE, TOTALS[cls], mid + 1, cls, 2)["step"],
                step + 1)

    def test_tails_unchanged_and_boundaries_exact(self):
        for cls in ("2x", "1.5x"):
            floor = lifecycle.cet_floor_price_cents(P0, cls, 2)
            for price, step in ((floor - 1, 301), (floor, 0),
                                (2 * P0, 300), (2 * P0 + 1, 302)):
                cet = lifecycle.outcome_for_price(
                    P0, FACE, TOTALS[cls], price, cls, 2)
                self.assertEqual(cet["step"], step, (cls, price))
                self.assertEqual(cet["user_sats"] + cet["hp_sats"],
                                 TOTALS[cls])
            tail = lifecycle.cet_payout(P0, FACE, TOTALS[cls], 301,
                                        cls, 2)
            self.assertEqual((tail["price_bps"], tail["user_sats"],
                              tail["hp_sats"]),
                             (0, TOTALS[cls], 0))
            cap = lifecycle.cet_payout(P0, FACE, TOTALS[cls], 300,
                                       cls, 2)
            above = lifecycle.cet_payout(P0, FACE, TOTALS[cls], 302,
                                         cls, 2)
            self.assertEqual(above["price_bps"], 4_294_967_295)
            self.assertEqual((above["user_sats"], above["hp_sats"]),
                             (cap["user_sats"], cap["hp_sats"]))


class VaultIdAndAnnouncements(unittest.TestCase):
    def test_vault_id_vectors_and_dlc_mirror(self):
        want = {
            ("2x", "USD", 9_000_000):
                "e1772c5771d20a7160e677db8ecafc8bb372753c32f587c2987c34c9abb3ece7",
            ("1.5x", "USD", 9_000_000):
                "6100492e8db70016b3386e81e48d0684d4c2b3c04aca307683b79528f02b4e8b",
            ("1.5x", "EUR", 8_333_333):
                "03093fab305f98ac934c5c9d36c749c06439990bd67f39f472c3e9ddd6ea21d8",
        }
        ids = set()
        for (cls, cur, p0), hexid in want.items():
            got = lifecycle.vault_id_hex(LF.USER_PK, LF.HP_PK, cur, p0,
                                         10_000, 1_700_000_000, cls, 2)
            self.assertEqual(got, hexid)
            self.assertEqual(dlc.vault_id(
                LF.USER_PK, LF.HP_PK, cur, p0, 10_000, 1_700_000_000,
                cls, 2).hex(), hexid)
            ids.add(got)
            ids.add(lifecycle.vault_id_hex(LF.USER_PK, LF.HP_PK, cur,
                                           p0, 10_000, 1_700_000_000,
                                           cls, 1))
        self.assertEqual(len(ids), 6)  # no version/class collision

    def test_announcement_descriptors_and_hostile_hybrids(self):
        self.assertEqual(dlc.GRIDS, td.GRIDS)
        self.assertEqual(dlc.GRIDS_V2, td.GRIDS_V2)
        for mod in (dlc, td):
            for cls in ("2x", "1.5x"):
                good = mod.grid_descriptor(cls, 2)
                self.assertEqual(mod.announcement_grid(
                    {"grid": good}), (cls, 2))
                hybrids = [
                    {**good, "step_bps": 50},
                    {**good, "grid_table_sha256":
                        grid_v2.GRID_V2_TABLE_SHA256[
                            "1.5x" if cls == "2x" else "2x"]},
                    {**good, "grid_version": 2.0},
                    {**good, "grid_version": True},
                    {k: v for k, v in good.items()
                     if k != "grid_table_sha256"},
                    {**mod.grid_descriptor(cls, 1), "grid_version": 2},
                ]
                for hybrid in hybrids:
                    self.assertIsNone(mod.announcement_grid(
                        {"grid": hybrid}), hybrid)
        # Labels agree with lifecycle, every step, both versions.
        for cls in ("2x", "1.5x"):
            for version in (1, 2):
                for step in range(303):
                    self.assertEqual(
                        dlc.price_bps_for_step(step, cls, version),
                        lifecycle.cet_price_bps(step, cls, version))
                    self.assertEqual(
                        td.price_bps_for_step(step, cls, version),
                        lifecycle.cet_price_bps(step, cls, version))

    def test_single_oracle_v2_announcement_attests_only_v2_rows(self):
        oracle_secret = (7).to_bytes(32, "big")
        nonce_secret = (9).to_bytes(32, "big")
        vid = lifecycle.vault_id_hex(LF.USER_PK, LF.HP_PK, "USD", P0,
                                     10_000, 1_700_000_000, "1.5x", 2)
        ann = dlc.make_announcement(
            oracle_secret, nonce_secret, event_id="grid-v2-test",
            vault_id_hex=vid, currency="USD",
            maturity=1_700_604_800, now=1_700_000_000,
            leverage_class="1.5x", grid_version=2)
        self.assertEqual(dlc.verify_announcement(ann), [])
        row = lifecycle.cet_payout(P0, 10_000, 333_333, 1, "1.5x", 2)
        with tempfile.TemporaryDirectory() as tmp:
            registry = str(Path(tmp) / "used.json")
            # The v1 label for the same step is a different,
            # unannounced outcome: refused before the burn.
            with self.assertRaises(ValueError):
                dlc.attest(ann, oracle_secret, nonce_secret, step=1,
                           price_bps=lifecycle.cet_price_bps(
                               1, "1.5x", 1),
                           user_sats=row["user_sats"],
                           hp_sats=row["hp_sats"],
                           registry_path=registry)
            att = dlc.attest(ann, oracle_secret, nonce_secret, step=1,
                             price_bps=row["price_bps"],
                             user_sats=row["user_sats"],
                             hp_sats=row["hp_sats"],
                             registry_path=registry)
            self.assertEqual(att["price_bps"], 3_353)
            # Recovery re-releases the v2 outcome, re-verified.
            again = dlc.attest(ann, oracle_secret, nonce_secret, step=1,
                               price_bps=row["price_bps"],
                               user_sats=row["user_sats"],
                               hp_sats=row["hp_sats"],
                               registry_path=registry)
            self.assertEqual(again["secret"], att["secret"])

    def test_threshold_outcome_message_uses_announced_version(self):
        base = {"vault_id": "ab" * 32}
        messages = {}
        for version in (1, 2):
            ann = {**base, "grid": td.grid_descriptor("1.5x", version)}
            row = lifecycle.cet_payout(P0, 10_000, 333_333, 1,
                                       "1.5x", version)
            messages[version] = td._outcome_message(
                ann, 1, row["user_sats"], row["hp_sats"])
            self.assertEqual(messages[version], td.cet_message(
                bytes.fromhex("ab" * 32), 1, row["price_bps"],
                row["user_sats"], row["hp_sats"]))
        self.assertNotEqual(messages[1], messages[2])
        with self.assertRaises(td.ThresholdDlcError):
            td._outcome_message({**base, "grid": {"steps": 301}},
                                1, 1, 1)


class LedgerEngineWp5(unittest.TestCase):
    def test_ledger_v2_mint_settle_replay_and_hostile_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = lifecycle.Ledger(Path(tmp) / "ledger.jsonl")
            ledger.pin_oracle(LF.PUBKEY)
            mint = lifecycle.mint(
                ledger, currency="USD", p0_cents=P0, mint_cents=10_000,
                user_pubkey=LF.USER_PK, hp_pubkey=LF.HP_PK,
                created_at=LF.NOW - 86_400, leverage_class="1.5x",
                grid_version=2)
            self.assertEqual(mint["grid_version"], 2)
            legacy = lifecycle.mint(
                ledger, currency="EUR", p0_cents=8_333_333,
                mint_cents=10_000, user_pubkey=LF.USER_PK,
                hp_pubkey=LF.HP_PK, created_at=LF.NOW - 86_400)
            self.assertNotIn("grid_version", legacy)
            # Near the 1.5x floor, the council's v1-worst price:
            # v1 step 0 at +83.0 bp, v2 step 1 inside 30 bp.
            close = lifecycle.settle(
                ledger, vault_id=mint["vault_id"],
                attestation=LF.signed_round(30_249.0),
                oracle_pubkey=LF.PUBKEY, now=LF.NOW)
            s = close["settlement"]
            self.assertEqual(s["cet_step"], 1)
            self.assertEqual(s["cet_price_cents"], 3_017_970)
            self.assertEqual(s["user_sats"] + s["hp_sats"], 333_333)
            self.assertEqual(ledger.mint_record_mismatches(), [])
            self.assertEqual(ledger.close_record_mismatches(), [])
            replayed = lifecycle.Ledger(Path(tmp) / "ledger.jsonl")
            self.assertEqual(
                replayed.vaults()[mint["vault_id"]]["grid_version"], 2)
            self.assertEqual(replayed.close_record_mismatches(), [])
            # Hostile records: explicit 1, bool, string, 3, and a
            # v2 close rewritten onto the v1 row all mismatch.
            for bad in (1, True, "2", 3, 2.0):
                forged = copy.deepcopy(ledger)
                for entry in forged.entries:
                    if entry.get("vault_id") == mint["vault_id"] \
                            and entry["kind"] == "mint":
                        entry["grid_version"] = bad
                self.assertIn(mint["vault_id"],
                              forged.mint_record_mismatches(), bad)
            forged = copy.deepcopy(ledger)
            for entry in forged.entries:
                if entry["kind"] == "settle":
                    entry["settlement"]["cet_step"] = 0
            self.assertIn(mint["vault_id"],
                          forged.close_record_mismatches())

    def test_engine_v2_open_reload_and_version_conflict(self):
        eng = engine.Engine()
        eng.open_vault("vault-v2", currency="USD",
                       mint_cents=E.MINT_CENTS, user_pubkey=E.USER_KEY,
                       hp_pubkey=E.HP_KEY,
                       oracle_set_id=E.ORACLE_SET_ID,
                       tier_pubkeys=E.TIER_PUBKEYS, grid_version=2)
        result = eng.mint("vault-v2", E.signed(), stress_fired=False,
                          breaker_active=False, now=E.NOW)
        self.assertTrue(result.applied, result.failures)
        self.assertEqual(eng.vault("vault-v2")["grid_version"], 2)
        reloaded = engine.Engine.from_dict(copy.deepcopy(eng.to_dict()))
        self.assertEqual(reloaded.vault("vault-v2")["grid_version"], 2)
        with self.assertRaises(engine.EngineError):
            eng.open_vault("vault-v2", currency="USD",
                           mint_cents=E.MINT_CENTS,
                           user_pubkey=E.USER_KEY, hp_pubkey=E.HP_KEY,
                           oracle_set_id=E.ORACLE_SET_ID,
                           tier_pubkeys=E.TIER_PUBKEYS, grid_version=1)
        with self.assertRaises(engine.EngineError):
            engine.Engine().open_vault(
                "x", currency="USD", mint_cents=E.MINT_CENTS,
                user_pubkey=E.USER_KEY, hp_pubkey=E.HP_KEY,
                oracle_set_id=E.ORACLE_SET_ID,
                tier_pubkeys=E.TIER_PUBKEYS, grid_version=3)

    def test_wp5_record_version_rules(self):
        self.assertEqual(wp5._record_grid_version({}), 1)
        self.assertEqual(wp5._record_grid_version(
            {"grid_version": 2}), 2)
        for bad in (1, True, "2", 3):
            with self.assertRaises(wp5.Wp5Error):
                wp5._record_grid_version({"grid_version": bad})
        record = {"p0_cents": P0, "mint_cents": 10_000,
                  "collateral_sats_per_side": 111_111,
                  "grid_version": 2,
                  "payout": lifecycle.cet_payout(P0, 10_000, 222_222,
                                                 53, "2x", 2)}
        self.assertEqual(wp5._validated_payout(record)["step"], 53)
        # The v1 row of the same step under a v2 record refuses.
        record["payout"] = lifecycle.cet_payout(P0, 10_000, 222_222,
                                                53, "2x", 1)
        with self.assertRaises(wp5.Wp5Error):
            wp5._validated_payout(record)


if __name__ == "__main__":
    unittest.main()
