# Offline tests for the SFD WP4 lifecycle driver (first slice).
# No network, no chain: signed oracle rounds are built with the WP3
# code and a fixed test key, and every payout is checked against
# the section 3.3 rows / PHASE1_PLAN.md WP6 numbers.

import hashlib
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "oracle"))

import lifecycle  # noqa: E402
import oracle  # noqa: E402
from bip340 import pubkey_from_secret  # noqa: E402

SECRET = (9).to_bytes(32, "big")  # fixed test key, never a real one
PUBKEY = pubkey_from_secret(SECRET)
NOW = 1_796_990_000
# Compressed pubkeys of secrets 1 and 2 (same fixtures as sfd-vault).
USER_PK = bytes.fromhex(
    "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798")
HP_PK = bytes.fromhex(
    "02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5")


def signed_round(btc_usd_twap, eur_usd=1.08):
    """A clean signed round at the given BTC/USD TWAP and EUR/USD."""
    btc_eur = btc_usd_twap / eur_usd
    rnd, halts = oracle.build_round(
        btc_usd_twap=btc_usd_twap, twap_start=NOW - 3600, twap_end=NOW,
        btc_usd_spot_prices={"coinbase": btc_usd_twap,
                             "kraken": btc_usd_twap,
                             "bitstamp": btc_usd_twap},
        btc_eur_spot_prices={"coinbase": btc_eur, "kraken": btc_eur,
                             "bitstamp": btc_eur},
        eur_usd_prices={"ecb": eur_usd, "kraken": eur_usd,
                        "bitstamp": eur_usd},
        ecb_date="2026-12-10", now=NOW)
    assert not halts, halts
    return oracle.sign_round(rnd, SECRET)


def signed_round_as(secret, btc_usd_twap):
    rnd = signed_round(btc_usd_twap)
    return oracle.sign_round(rnd, secret)


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.jsonl"
        self.ledger = lifecycle.Ledger(self.path)
        self.ledger.pin_oracle(PUBKEY)

    def tearDown(self):
        self.tmp.cleanup()

    def mint_eur(self):
        return lifecycle.mint(
            self.ledger, currency="EUR", p0_cents=8_333_333,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW - 86_400)

    def mint_usd(self):
        return lifecycle.mint(
            self.ledger, currency="USD", p0_cents=9_000_000,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW - 86_400)

    def test_prototype_collateral_matches_rust_terms(self):
        eur, usd = self.mint_eur(), self.mint_usd()
        self.assertEqual(eur["collateral_sats_per_side"], 120_000)
        self.assertEqual(usd["collateral_sats_per_side"], 111_111)
        self.assertEqual(eur["mode"], "dry-run")
        self.assertIsNone(eur["funding_txid"])
        self.assertNotEqual(eur["vault_id"], usd["vault_id"])

    def test_duplicate_mint_and_zero_collateral_refused(self):
        self.mint_eur()
        with self.assertRaises(lifecycle.LifecycleError):
            self.mint_eur()
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.mint(self.ledger, currency="USD",
                           p0_cents=9_000_000_000, mint_cents=1,
                           user_pubkey=USER_PK, hp_pubkey=HP_PK,
                           created_at=NOW)

    def test_settle_usd_plus_10pct_matches_section_3_3(self):
        vault = self.mint_usd()
        entry = lifecycle.settle(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(99_000.0), oracle_pubkey=PUBKEY,
            now=NOW)
        s = entry["settlement"]
        self.assertEqual((s["user_sats"], s["hp_sats"]), (101_010, 121_212))
        self.assertEqual(s["user_sats"] + s["hp_sats"], 222_222)
        self.assertIsNone(s["settlement_txid"])
        state = self.ledger.vaults()[vault["vault_id"]]
        self.assertEqual(state["status"], "settled")

    def test_roll_eur_minus_30pct_top_up_matches_wp6(self):
        vault = self.mint_eur()
        # BTC/USD 63,000 at EUR/USD 1.08 -> derived BTC/EUR
        # 58,333.33, the -30% early-roll trigger (WP6).
        entry = lifecycle.roll(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(63_000.0), oracle_pubkey=PUBKEY,
            now=NOW)
        s = entry["settlement"]
        self.assertEqual(s["attested_price_cents"], 5_833_333)
        self.assertEqual((s["user_sats"], s["hp_sats"]), (171_429, 68_571))
        # PHASE1_PLAN.md WP6: HP tops up 0.00102857 BTC.
        self.assertEqual(entry["hp_top_up_sats"], 102_857)
        self.assertEqual(entry["new_collateral_sats_per_side"], 171_428)
        # The 1-sat user excess is recorded, not silently dropped.
        self.assertEqual(entry["user_excess_sats"], 1)
        vaults = self.ledger.vaults()
        self.assertEqual(vaults[vault["vault_id"]]["status"], "rolled")
        new = vaults[entry["new_vault_id"]]
        self.assertEqual(new["status"], "open")
        self.assertEqual(new["p0_cents"], 5_833_333)
        self.assertEqual(new["rolled_from"], vault["vault_id"])

    def test_double_close_refused(self):
        vault = self.mint_usd()
        lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                         attestation=signed_round(99_000.0),
                         oracle_pubkey=PUBKEY, now=NOW)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                             attestation=signed_round(99_000.0),
                             oracle_pubkey=PUBKEY, now=NOW)

    def test_forged_and_stale_rounds_settle_nothing(self):
        vault = self.mint_usd()
        forged = signed_round(99_000.0)
        forged["btc_usd_twap_cents"] = 45_000_00  # tamper after signing
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                             attestation=forged, oracle_pubkey=PUBKEY,
                             now=NOW)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                             attestation=signed_round(99_000.0),
                             oracle_pubkey=PUBKEY, now=NOW + 3600)
        self.assertEqual(
            self.ledger.vaults()[vault["vault_id"]]["status"], "open")
        self.assertEqual(len(self.ledger.entries), 2)  # pin + mint

    def test_price_outside_grid_settles_tail_never_rolls(self):
        vault = self.mint_usd()
        # BTC/USD 30,000 is below the 0.5x floor of P0 90,000.
        # Pre-tail this refused ("no CET exists", refund cliff);
        # now a roll from the tail refuses by name (no real
        # reopening price) and the settle pays tail 301, the
        # whole vault, and re-derives on replay.
        with self.assertRaisesRegex(lifecycle.LifecycleError,
                                    "roll from a tail"):
            lifecycle.roll(self.ledger, vault_id=vault["vault_id"],
                           attestation=signed_round(30_000.0),
                           oracle_pubkey=PUBKEY, now=NOW)
        entry = lifecycle.settle(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(30_000.0),
            oracle_pubkey=PUBKEY, now=NOW)
        settlement = entry["settlement"]
        self.assertEqual(settlement["cet_step"], 301)
        self.assertEqual(settlement["user_sats"], vault["total_sats"])
        self.assertEqual(settlement["hp_sats"], 0)
        self.assertEqual(self.ledger.close_record_mismatches(), [])

    def test_ledger_replay_and_tamper_detection(self):
        self.ledger.pin_oracle(PUBKEY)
        vault = lifecycle.mint(
            self.ledger, currency="EUR", p0_cents=8_333_333,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW - 86_400)
        lifecycle.roll(self.ledger, vault_id=vault["vault_id"],
                       attestation=signed_round(63_000.0),
                       oracle_pubkey=PUBKEY, now=NOW)
        reloaded = lifecycle.Ledger(self.path)
        self.assertEqual(reloaded.vaults(), self.ledger.vaults())
        lines = self.path.read_text().splitlines()
        entry = json.loads(lines[0])
        entry["collateral_sats_per_side"] = 1  # rewrite history
        lines[0] = json.dumps(entry, sort_keys=True)
        self.path.write_text("\n".join(lines) + "\n")
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.Ledger(self.path)

    def test_ledger_refuses_secret_material(self):
        with self.assertRaises(lifecycle.LifecycleError):
            self.ledger.append({"kind": "mint", "secret_hex": "00"})

    def test_ledger_load_refuses_ambiguous_json(self):
        # The hash chain judges the parsed record, but Python's
        # parser is last-wins on duplicate names: a line carrying
        # "kind": "transfer" before the real pin loaded as the pin
        # with no flag (reproduced), while a first-wins reader
        # audits a transfer -- the file bytes did not determine
        # one record. Duplicate names at any depth, the non-JSON
        # constants Python accepts (NaN/Infinity), and malformed
        # lines now refuse at load as LifecycleError; the writer
        # refuses to emit a NaN entry in the first place.
        line = self.path.read_text().strip()
        cases = [
            '{"kind": "transfer", ' + line[1:],
            line[:-1] + ', "settlement": {"user_sats": 1, '
                        '"user_sats": 2}}',
            line[:-1] + ', "oracle_signed_at": NaN}',
            line[:-1] + ', "oracle_signed_at": Infinity}',
            "{not json",
        ]
        for i, text in enumerate(cases):
            bad = Path(self.tmp.name) / f"ambiguous-{i}.jsonl"
            bad.write_text(text + "\n")
            with self.assertRaises(lifecycle.LifecycleError,
                                   msg=text):
                lifecycle.Ledger(bad)
        before = self.path.read_text()
        with self.assertRaises(lifecycle.LifecycleError):
            self.ledger.append({"kind": "mint",
                                "p0_cents": float("nan")})
        self.assertEqual(self.path.read_text(), before)
        # The attestation-file reader the CLI uses is the same
        # strict parser.
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.strict_json_loads(
                '{"signed_at": 1, "signed_at": 2}',
                "attestation file")

    def test_cet_grid_deviation_is_recorded(self):
        vault = self.mint_usd()
        # 91,000 is between CET steps; payout is the nearest CET's,
        # and the deviation from the exact split is in the record.
        entry = lifecycle.settle(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(91_000.0), oracle_pubkey=PUBKEY,
            now=NOW)
        s = entry["settlement"]
        self.assertEqual(s["user_sats"] + s["hp_sats"], 222_222)
        self.assertEqual(s["grid_deviation_sats"],
                         s["user_sats"] - s["exact_user_sats"])
        self.assertNotEqual(s["cet_price_cents"],
                            s["attested_price_cents"])


class AttestedMintFeeCrossTest(unittest.TestCase):
    """WP4 second slice: attested mint, fee accounting, WP6 cross."""

    setUp = LifecycleTest.setUp
    tearDown = LifecycleTest.tearDown
    mint_eur = LifecycleTest.mint_eur
    mint_usd = LifecycleTest.mint_usd

    def test_attested_mint_binds_p0_to_round(self):
        # Round at BTC/USD 90,000, EUR/USD 1.08 -> BTC/EUR 83,333.33.
        entry = lifecycle.mint(
            self.ledger, currency="EUR", p0_cents=8_333_333,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW, attestation=signed_round(90_000.0),
            oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(entry["p0_source"], "oracle-attestation")
        self.assertEqual(entry["oracle_signed_at"], NOW)
        self.assertEqual(entry["mint_fee_sats"], 120)  # 0.10% of 120,000

    def test_mint_at_unattested_or_forged_price_refused(self):
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.mint(
                self.ledger, currency="EUR", p0_cents=8_000_000,
                mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
                created_at=NOW, attestation=signed_round(90_000.0),
                oracle_pubkey=PUBKEY, now=NOW)
        forged = signed_round(90_000.0)
        forged["btc_eur_derived_cents"] = 8_000_000
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.mint(
                self.ledger, currency="EUR", p0_cents=8_000_000,
                mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
                created_at=NOW, attestation=forged,
                oracle_pubkey=PUBKEY, now=NOW)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.mint(
                self.ledger, currency="EUR", p0_cents=8_333_333,
                mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
                created_at=NOW, attestation=signed_round(90_000.0),
                now=NOW)  # pubkey missing
        self.assertEqual(len(self.ledger.entries), 1)  # pin only

    def test_fixture_mint_is_labelled_never_attested(self):
        entry = self.mint_usd()
        self.assertEqual(entry["p0_source"],
                         "operator-asserted-fixture")
        self.assertIsNone(entry["oracle_signed_at"])
        self.assertEqual(entry["mint_fee_sats"], 111)  # floor(111.111)

    def test_redeem_fee_recorded_gross_cet_unchanged(self):
        vault = self.mint_usd()
        entry = lifecycle.settle(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(99_000.0), oracle_pubkey=PUBKEY,
            now=NOW)
        s = entry["settlement"]
        self.assertEqual(s["user_sats"], 101_010)  # section 3.3 gross
        self.assertEqual(s["redeem_fee_sats"], 101)  # floor(101.01)
        self.assertEqual(s["user_net_sats"], 100_909)

    def test_roll_up_withdraws_hp_excess(self):
        vault = self.mint_eur()
        # BTC/USD 117,000 at 1.08 -> BTC/EUR 108,333.33 (+30% trigger).
        entry = lifecycle.roll(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(117_000.0), oracle_pubkey=PUBKEY,
            now=NOW)
        s = entry["settlement"]
        self.assertEqual((s["user_sats"], s["hp_sats"]),
                         (92_308, 147_692))
        self.assertEqual(entry["new_collateral_sats_per_side"], 92_307)
        self.assertEqual(entry["hp_top_up_sats"], 0)
        self.assertEqual(entry["hp_excess_sats"], 55_385)  # withdraw
        self.assertEqual(entry["user_top_up_sats"], 0)
        self.assertEqual(entry["user_excess_sats"], 1)
        new = self.ledger.vaults()[entry["new_vault_id"]]
        self.assertEqual(new["p0_source"],
                         "oracle-attestation (roll)")

    def test_cross_check_same_round_within_tolerance(self):
        usd, eur = self.mint_usd(), self.mint_eur()
        rnd = signed_round(99_000.0)
        for vault in (usd, eur):
            lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                             attestation=rnd, oracle_pubkey=PUBKEY,
                             now=NOW)
        result = lifecycle.cross_check(self.ledger)
        self.assertEqual(result["btc_usd_cents"], 9_900_000)
        self.assertEqual(result["btc_eur_cents"], 9_166_667)
        self.assertEqual(result["eur_usd_micro"], 1_080_000)
        self.assertLessEqual(result["deviation_bps"], 1)
        self.assertTrue(result["within_tolerance"])

    def test_cross_check_refuses_missing_or_mismatched_rounds(self):
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.cross_check(self.ledger)
        usd, eur = self.mint_usd(), self.mint_eur()
        lifecycle.settle(self.ledger, vault_id=usd["vault_id"],
                         attestation=signed_round(99_000.0),
                         oracle_pubkey=PUBKEY, now=NOW)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.cross_check(self.ledger)  # EUR still open
        # EUR closes on a round signed 60 s later: different round.
        rnd = signed_round(99_000.0)
        rnd["signed_at"] = NOW + 60
        rnd = oracle.sign_round(rnd, SECRET)
        lifecycle.settle(self.ledger, vault_id=eur["vault_id"],
                         attestation=rnd, oracle_pubkey=PUBKEY,
                         now=NOW + 60)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.cross_check(self.ledger)




class OraclePinningTest(unittest.TestCase):
    """A per-call oracle key pins itself; the ledger pin must rule."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.jsonl"
        self.ledger = lifecycle.Ledger(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def mint_usd(self):
        return lifecycle.mint(
            self.ledger, currency="USD", p0_cents=9_000_000,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW - 86_400)

    def test_unpinned_attested_mint_and_settle_refused(self):
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.mint(
                self.ledger, currency="USD", p0_cents=9_000_000,
                mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
                created_at=NOW, attestation=signed_round(90_000.0),
                oracle_pubkey=PUBKEY, now=NOW)
        vault = self.mint_usd()  # fixture mint stays possible
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                             attestation=signed_round(99_000.0),
                             oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(
            self.ledger.vaults()[vault["vault_id"]]["status"], "open")

    def test_fresh_signer_refused_despite_valid_signature(self):
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        other_secret = (11).to_bytes(32, "big")
        other_pub = pubkey_from_secret(other_secret)
        # Validly signed by the fresh key at a fake +10% price.
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(
                self.ledger, vault_id=vault["vault_id"],
                attestation=signed_round_as(other_secret, 99_000.0),
                oracle_pubkey=other_pub, now=NOW)
        entry = lifecycle.settle(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(99_000.0),
            oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(entry["settlement"]["oracle_pubkey"],
                         PUBKEY.hex())
        status = self.ledger.status()
        self.assertEqual(status["pinned_oracle_pubkey"], PUBKEY.hex())
        self.assertEqual(status["oracle_unpinned_vaults"], [])
        self.assertEqual(status["oracle_key_mismatch_vaults"], [])

    def test_repin_different_key_refused_same_key_idempotent(self):
        first = self.ledger.pin_oracle(PUBKEY)
        again = self.ledger.pin_oracle(PUBKEY)
        self.assertTrue(again["already_pinned"])
        self.assertEqual(len(self.ledger.entries), 1)
        with self.assertRaises(lifecycle.LifecycleError):
            self.ledger.pin_oracle(pubkey_from_secret(
                (11).to_bytes(32, "big")))
        with self.assertRaises(lifecycle.LifecycleError):
            self.ledger.pin_oracle(b"\x02" * 33)  # not x-only
        self.assertEqual(first["oracle_pubkey"], PUBKEY.hex())

    def test_spot_window_round_settles_nothing(self):
        # A validly signed round over a 60-second window is a spot
        # price wearing the 1-hour TWAP label (whitepaper section
        # 5); settle must refuse it and leave the vault open.
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        rnd = signed_round(99_000.0)
        rnd["twap_start"] = NOW - 60
        rnd["twap_window_seconds"] = 60
        rnd = oracle.sign_round(rnd, SECRET)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                             attestation=rnd, oracle_pubkey=PUBKEY,
                             now=NOW)
        self.assertEqual(
            self.ledger.vaults()[vault["vault_id"]]["status"], "open")

    def test_status_flags_legacy_unpinned_settlement(self):
        vault = self.mint_usd()
        # Hand-append a pre-pinning style settlement (no signer).
        self.ledger.append({
            "kind": "settle", "mode": "dry-run",
            "vault_id": vault["vault_id"], "currency": "USD",
            "settlement": {"oracle_signed_at": NOW}})
        status = self.ledger.status()
        self.assertEqual(status["oracle_unpinned_vaults"],
                         [vault["vault_id"]])

    def test_party_keys_must_be_real_distinct_points(self):
        # Same key both sides collapses the 2-of-2 to one party;
        # garbage 33-byte strings, a bad prefix, x >= p, and an x
        # with x^3+7 a non-residue (x=5) are not curve points -- no
        # MuSig2 aggregate exists for any of them. All refused
        # state-unchanged; the real fixture keys still mint.
        bad = [
            (USER_PK, USER_PK),
            (b"\x02" + b"\xff" * 32, HP_PK),
            (b"\x04" + USER_PK[1:], HP_PK),
            (bytes.fromhex("02" + "00" * 31 + "05"), HP_PK),
            (USER_PK, b"\x03" + b"\xff" * 32),
        ]
        before = len(self.ledger.entries)
        for user, hp in bad:
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.mint(
                    self.ledger, currency="USD", p0_cents=9_000_000,
                    mint_cents=10_000, user_pubkey=user, hp_pubkey=hp,
                    created_at=NOW)
        self.assertEqual(len(self.ledger.entries), before)
        self.assertTrue(lifecycle.valid_compressed_pubkey(USER_PK))
        self.assertTrue(lifecycle.valid_compressed_pubkey(HP_PK))
        vault = self.mint_usd()
        self.assertEqual(
            self.ledger.status()["invalid_party_key_vaults"], [])
        # A pre-guard/hand-edited mint with identical party keys is
        # flagged, not silently trusted.
        self.ledger.append({
            "kind": "mint", "mode": "dry-run", "vault_id": "ab" * 32,
            "currency": "USD", "p0_cents": 9_000_000,
            "mint_cents": 10_000, "collateral_sats_per_side": 111_111,
            "total_sats": 222_222, "user_pubkey": USER_PK.hex(),
            "hp_pubkey": USER_PK.hex(), "created_at": NOW,
            "maturity": NOW + 604_800})
        self.assertEqual(
            self.ledger.status()["invalid_party_key_vaults"],
            ["ab" * 32])
        self.assertNotIn(vault["vault_id"],
                         self.ledger.status()["invalid_party_key_vaults"])

    def rewrite_ledger(self, mutate):
        """Edit entries and recompute the hash chain, as a hand
        edit that knows the format would; returns a fresh Ledger."""
        entries = [json.loads(line)
                   for line in self.path.read_text().splitlines()]
        mutate(entries)
        prev = None
        for entry in entries:
            entry["prev_hash"] = prev
            body = {k: v for k, v in entry.items() if k != "entry_hash"}
            entry["entry_hash"] = hashlib.sha256(
                lifecycle._canonical(body)).hexdigest()
            prev = entry["entry_hash"]
        self.path.write_text(
            "\n".join(json.dumps(e, sort_keys=True) for e in entries)
            + "\n")
        return lifecycle.Ledger(self.path)

    def test_inflated_mint_total_flagged_and_never_settles(self):
        # The hash chain does not make a mint record true: inflate
        # collateral/total 10x and recompute the chain, and before
        # this guard settlement paid the HP 2,121,210 sats out of a
        # 222,222-sat vault with no status flag. Now the record is
        # re-derived, flagged, and settle/roll refuse unchanged.
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        self.assertEqual(
            self.ledger.status()["mint_record_mismatch_vaults"], [])

        def inflate(entries):
            mint = next(e for e in entries if e["kind"] == "mint")
            mint["collateral_sats_per_side"] *= 10
            mint["total_sats"] *= 10

        ledger = self.rewrite_ledger(inflate)
        self.assertEqual(ledger.status()["mint_record_mismatch_vaults"],
                         [vault["vault_id"]])
        before = len(ledger.entries)
        for close in (lifecycle.settle, lifecycle.roll):
            with self.assertRaises(lifecycle.LifecycleError):
                close(ledger, vault_id=vault["vault_id"],
                      attestation=signed_round(99_000.0),
                      oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(len(ledger.entries), before)
        self.assertEqual(ledger.vaults()[vault["vault_id"]]["status"],
                         "open")

    def test_mint_record_fields_rederive(self):
        # Each recorded field must recompute from the terms: a
        # swapped vault id, a moved maturity, a shaved mint fee, a
        # bool P0, and a rolled_from naming no earlier mint all
        # mismatch; the honest ledger (incl. a roll's second mint)
        # stays clean, and a duplicate mint (replay would silently
        # overwrite the first vault) is flagged too.
        self.ledger.pin_oracle(PUBKEY)
        vault = lifecycle.mint(
            self.ledger, currency="EUR", p0_cents=8_333_333,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW - 86_400)
        lifecycle.roll(self.ledger, vault_id=vault["vault_id"],
                       attestation=signed_round(63_000.0),
                       oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(
            self.ledger.status()["mint_record_mismatch_vaults"], [])
        honest = self.path.read_text()
        edits = [
            lambda m: m.update(vault_id="cd" * 32),
            lambda m: m.update(maturity=m["maturity"] + 86_400),
            lambda m: m.update(mint_fee_sats=0),
            lambda m: m.update(p0_cents=True),
            lambda m: m.update(rolled_from="ef" * 32),
        ]
        for edit in edits:
            def mutate(entries, edit=edit):
                edit(next(e for e in entries if e["kind"] == "mint"))

            ledger = self.rewrite_ledger(mutate)
            self.assertTrue(
                ledger.status()["mint_record_mismatch_vaults"],
                "mint edit not flagged")
            self.path.write_text(honest)
        ledger = lifecycle.Ledger(self.path)
        duplicate = dict(next(e for e in ledger.entries
                              if e["kind"] == "mint"))
        for key in ("seq", "prev_hash", "entry_hash"):
            duplicate.pop(key)
        ledger.append(duplicate)
        self.assertIn(vault["vault_id"],
                      ledger.status()["mint_record_mismatch_vaults"])

    def test_tampered_settlement_payout_flagged_cross_refused(self):
        # The mint guard left the close record trusted: rewriting
        # the SATUSD payout to user 222,222 / HP 0 and recomputing
        # the chain replayed cleanly, no status flag, and the WP6
        # cross-check still passed. Now the close re-derives from
        # the mint terms + attested price, is flagged, and the
        # cross-check refuses the comparison.
        self.ledger.pin_oracle(PUBKEY)
        usd = self.mint_usd()
        eur = lifecycle.mint(
            self.ledger, currency="EUR", p0_cents=8_333_333,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW - 86_400)
        rnd = signed_round(99_000.0)
        for vault in (usd, eur):
            lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                             attestation=rnd, oracle_pubkey=PUBKEY,
                             now=NOW)
        self.assertEqual(
            self.ledger.status()["close_record_mismatch_vaults"], [])
        self.assertTrue(lifecycle.cross_check(self.ledger)
                        ["within_tolerance"])

        def steal(entries):
            settle = next(e for e in entries
                          if e["kind"] == "settle"
                          and e["currency"] == "USD")
            settle["settlement"].update(
                user_sats=222_222, hp_sats=0,
                redeem_fee_sats=0, user_net_sats=222_222)

        ledger = self.rewrite_ledger(steal)
        self.assertEqual(
            ledger.status()["close_record_mismatch_vaults"],
            [usd["vault_id"]])
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.cross_check(ledger)

    def test_close_record_fields_rederive(self):
        # Each recorded close field must recompute: a shaved HP
        # top-up, a swapped successor id, a moved CET step, and a
        # signer that is not the pinned oracle all mismatch; so do
        # a second hand-appended close (replay would silently
        # overwrite the first) and a close naming no minted vault.
        # The successor of a mismatched roll cannot close either.
        self.ledger.pin_oracle(PUBKEY)
        vault = lifecycle.mint(
            self.ledger, currency="EUR", p0_cents=8_333_333,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW - 86_400)
        roll = lifecycle.roll(self.ledger, vault_id=vault["vault_id"],
                              attestation=signed_round(63_000.0),
                              oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(
            self.ledger.status()["close_record_mismatch_vaults"], [])
        honest = self.path.read_text()
        edits = [
            lambda e: e.update(hp_top_up_sats=0),
            lambda e: e.update(new_vault_id="cd" * 32),
            lambda e: e["settlement"].update(
                cet_step=e["settlement"]["cet_step"] + 1),
            lambda e: e["settlement"].update(
                oracle_pubkey="ab" * 32),
            lambda e: e["settlement"].update(
                settlement_txid="ef" * 32),
        ]
        for edit in edits:
            def mutate(entries, edit=edit):
                edit(next(e for e in entries if e["kind"] == "roll"))

            ledger = self.rewrite_ledger(mutate)
            self.assertEqual(
                ledger.status()["close_record_mismatch_vaults"],
                [vault["vault_id"]], "roll edit not flagged")
            self.path.write_text(honest)
        # Successor of a mismatched roll refuses to close.
        ledger = self.rewrite_ledger(
            lambda entries: next(
                e for e in entries if e["kind"] == "roll"
            ).update(hp_top_up_sats=0))
        before = len(ledger.entries)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(ledger, vault_id=roll["new_vault_id"],
                             attestation=signed_round(63_000.0),
                             oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(len(ledger.entries), before)
        # Second close and unknown-vault close, hand-appended.
        self.path.write_text(honest)
        ledger = lifecycle.Ledger(self.path)
        duplicate = dict(next(e for e in ledger.entries
                              if e["kind"] == "roll"))
        for key in ("seq", "prev_hash", "entry_hash"):
            duplicate.pop(key)
        ledger.append(duplicate)
        ledger.append({"kind": "settle", "mode": "dry-run",
                       "vault_id": "12" * 32, "currency": "USD",
                       "settlement": {"oracle_signed_at": NOW}})
        self.assertEqual(
            ledger.status()["close_record_mismatch_vaults"],
            sorted([vault["vault_id"], "12" * 32]))

    def test_second_pin_cannot_replace_trust_root(self):
        # pinned_oracle_pubkey returned the LAST pin entry, so a
        # hand-appended second pin-oracle (chain recomputed by
        # append, as a hand edit would) silently replaced the
        # trust root: an attacker's attested mint and settle were
        # accepted with no status flag on the mint. Now the first
        # pin is the pin, the second flags
        # oracle_pin_mismatch_entries, and every transition
        # refuses state-unchanged while it exists. A garbage
        # (non-point) key cannot be pinned either.
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        atk_secret = (10).to_bytes(32, "big")
        atk_pub = pubkey_from_secret(atk_secret)
        self.ledger.append({"kind": "pin-oracle", "mode": "dry-run",
                            "oracle_pubkey": atk_pub.hex()})
        self.assertEqual(self.ledger.pinned_oracle_pubkey(),
                         PUBKEY.hex())
        self.assertEqual(
            self.ledger.status()["oracle_pin_mismatch_entries"], [2])
        before = len(self.ledger.entries)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.mint(
                self.ledger, currency="USD", p0_cents=9_900_000,
                mint_cents=10_000, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW,
                attestation=signed_round_as(atk_secret, 99_000.0),
                oracle_pubkey=atk_pub, now=NOW)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(
                self.ledger, vault_id=vault["vault_id"],
                attestation=signed_round_as(atk_secret, 99_000.0),
                oracle_pubkey=atk_pub, now=NOW)
        with self.assertRaises(lifecycle.LifecycleError):
            self.ledger.pin_oracle(PUBKEY)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.cross_check(self.ledger)
        self.assertEqual(len(self.ledger.entries), before)
        fresh = lifecycle.Ledger(Path(self.tmp.name) / "fresh.jsonl")
        with self.assertRaises(lifecycle.LifecycleError):
            fresh.pin_oracle(b"\xff" * 32)  # x >= p, not a point
        self.assertEqual(fresh.entries, [])

    def test_mint_provenance_rederives(self):
        # A fixture mint relabelled "oracle-attestation" (signed
        # after its creation) with an invented funding txid
        # replayed clean: provenance was trusted. Each forged
        # shape now mismatches; the honest
        # fixture/attested/roll-successor shapes stay clean.
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        eur = lifecycle.mint(
            self.ledger, currency="EUR", p0_cents=8_333_333,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW - 86_400)
        lifecycle.roll(self.ledger, vault_id=eur["vault_id"],
                       attestation=signed_round(63_000.0),
                       oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(
            self.ledger.status()["mint_record_mismatch_vaults"], [])
        honest = self.path.read_text()
        edits = [
            lambda m: m.update(p0_source="oracle-attestation",
                               oracle_pubkey=PUBKEY.hex(),
                               oracle_signed_at=NOW),
            lambda m: m.update(funding_txid="ab" * 32),
            lambda m: m.update(mode="signet"),
            lambda m: m.update(p0_source="oracle-attestation (roll)",
                               oracle_pubkey=PUBKEY.hex()),
            lambda m: m.update(oracle_pubkey=PUBKEY.hex()),
        ]
        for edit in edits:
            def mutate(entries, edit=edit):
                edit(next(e for e in entries
                          if e["kind"] == "mint"
                          and e["vault_id"] == vault["vault_id"]))

            ledger = self.rewrite_ledger(mutate)
            self.assertEqual(
                ledger.status()["mint_record_mismatch_vaults"],
                [vault["vault_id"]], "provenance edit not flagged")
            self.path.write_text(honest)

    def test_unknown_record_kind_flagged_and_refused(self):
        # A hand-appended record of a kind no writer emits (a
        # "transfer" in "live" mode) replayed with no status
        # flag at all: no re-derivation judges it, so it sat
        # invisibly next to the audited records. It now flags
        # unknown_record_entries and every transition refuses
        # state-unchanged while it exists.
        vault = self.mint_usd()
        self.assertEqual(
            self.ledger.status()["unknown_record_entries"], [])
        self.ledger.append({"kind": "transfer", "mode": "live",
                            "vault_id": vault["vault_id"],
                            "amount_sats": 222_222})
        self.assertEqual(
            self.ledger.status()["unknown_record_entries"],
            [len(self.ledger.entries) - 1])
        before = len(self.ledger.entries)
        with self.assertRaises(lifecycle.LifecycleError):
            self.mint_usd()
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(
                self.ledger, vault_id=vault["vault_id"],
                attestation=signed_round(99_000.0),
                oracle_pubkey=PUBKEY, now=NOW)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.cross_check(self.ledger)
        with self.assertRaises(lifecycle.LifecycleError):
            self.ledger.pin_oracle(PUBKEY)
        self.assertEqual(len(self.ledger.entries), before)

    def test_malformed_record_shapes_flag_not_crash(self):
        # status() crashed with AttributeError on a settle whose
        # settlement was a string, and KeyError on records
        # missing vault_id: a hand-edited ledger must flag, not
        # crash the audit. A non-object entry refuses at load.
        vault = self.mint_usd()
        self.ledger.append({"kind": "settle", "mode": "dry-run",
                            "currency": "USD",
                            "settlement": "forged"})
        self.ledger.append({"kind": "mint", "mode": "dry-run",
                            "user_pubkey": "zz"})
        status = self.ledger.status()
        self.assertEqual(status["oracle_unpinned_vaults"], ["None"])
        self.assertIn("None", status["invalid_party_key_vaults"])
        self.assertIn("None", status["close_record_mismatch_vaults"])
        self.assertEqual(status["vaults"][vault["vault_id"]]["status"],
                         "open")
        bad = Path(self.tmp.name) / "bad.jsonl"
        bad.write_text('["not", "an", "object"]\n')
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.Ledger(bad)

    def test_extra_fields_on_known_record_flagged_and_refused(self):
        # Extra fields on a known kind were unaudited claims: a
        # hand-edited mint carrying "beneficiary" /
        # "live_payout_address" -- or "private_key", which
        # append() refuses but a chain-recomputing hand edit
        # bypasses -- replayed with no status flag at all
        # (reproduced). Exact writer shape now flags
        # unaudited_field_entries and every transition refuses.
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        self.assertEqual(
            self.ledger.status()["unaudited_field_entries"], [])

        def smuggle(entries):
            mint = next(e for e in entries if e["kind"] == "mint")
            mint["beneficiary"] = "attacker-wallet"
            mint["live_payout_address"] = "tb1qattacker"
            mint["private_key"] = "deadbeef"

        ledger = self.rewrite_ledger(smuggle)
        self.assertEqual(ledger.status()["unaudited_field_entries"],
                         [1])
        before = len(ledger.entries)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(
                ledger, vault_id=vault["vault_id"],
                attestation=signed_round(99_000.0),
                oracle_pubkey=PUBKEY, now=NOW)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.cross_check(ledger)
        self.assertEqual(len(ledger.entries), before)

    def test_extra_settlement_field_and_missing_field_flagged(self):
        # The settlement sub-record gets the same exact shape,
        # and a record missing a required field is a shape no
        # writer emits. Legacy fee fields may be absent.
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                         attestation=signed_round(99_000.0),
                         oracle_pubkey=PUBKEY, now=NOW)
        honest = self.path.read_text()

        def extra(entries):
            close = next(e for e in entries if e["kind"] == "settle")
            close["settlement"]["payout_address"] = "tb1qattacker"

        ledger = self.rewrite_ledger(extra)
        self.assertEqual(ledger.status()["unaudited_field_entries"],
                         [2])
        self.path.write_text(honest)

        def missing_and_legacy(entries):
            mint = next(e for e in entries if e["kind"] == "mint")
            del mint["mint_fee_bps"], mint["mint_fee_sats"]
            close = next(e for e in entries if e["kind"] == "settle")
            del close["settlement"]["redeem_fee_sats"]
            del close["currency"]

        ledger = self.rewrite_ledger(missing_and_legacy)
        self.assertEqual(ledger.status()["unaudited_field_entries"],
                         [2])

    def test_roll_only_at_trigger_or_maturity(self):
        # Whitepaper sections 3.2/9: roll every 7 days, early
        # roll at +-30%. Before the gate a +1% roll one day after
        # minting reopened at a fresh P0/maturity (fee legs
        # recorded, uncharged) and its successor could be
        # backdated before the attestation (reproduced).
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()  # created NOW-1d, matures NOW+6d
        before = len(self.ledger.entries)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.roll(self.ledger, vault_id=vault["vault_id"],
                           attestation=signed_round(90_900.0),
                           oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(len(self.ledger.entries), before)
        # Settle (redeem) stays available anytime, section 4.1.
        lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                         attestation=signed_round(90_900.0),
                         oracle_pubkey=PUBKEY, now=NOW)
        # At maturity the same +1% price rolls fine; a successor
        # backdated before the attestation does not.
        mature = lifecycle.mint(
            self.ledger, currency="USD", p0_cents=9_000_000,
            mint_cents=10_000, user_pubkey=USER_PK, hp_pubkey=HP_PK,
            created_at=NOW - lifecycle.MATURITY_SECONDS)
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.roll(self.ledger, vault_id=mature["vault_id"],
                           attestation=signed_round(90_900.0),
                           oracle_pubkey=PUBKEY, now=NOW,
                           created_at=NOW - 1)
        entry = lifecycle.roll(
            self.ledger, vault_id=mature["vault_id"],
            attestation=signed_round(90_900.0),
            oracle_pubkey=PUBKEY, now=NOW)
        self.assertEqual(entry["new_p0_cents"], 9_090_000)
        self.assertEqual(
            self.ledger.status()["close_record_mismatch_vaults"], [])

    def test_hand_appended_early_roll_flagged(self):
        # A pre-gate/hand-appended early roll (chain recomputed)
        # must flag on replay, and its successor cannot close.
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        state = self.ledger.vaults()[vault["vault_id"]]
        settlement = lifecycle._settlement(
            self.ledger, state, signed_round(90_900.0), PUBKEY, NOW)
        p1 = settlement["attested_price_cents"]
        new_coll = lifecycle.collateral_sats(p1, state["mint_cents"])
        new_id = lifecycle.vault_id_hex(USER_PK, HP_PK, "USD", p1,
                                        state["mint_cents"], NOW)
        self.ledger.append({
            "kind": "roll", "mode": "dry-run",
            "vault_id": vault["vault_id"], "currency": "USD",
            "settlement": settlement, "new_vault_id": new_id,
            "new_p0_cents": p1,
            "new_collateral_sats_per_side": new_coll,
            "hp_top_up_sats": max(0, new_coll - settlement["hp_sats"]),
            "hp_excess_sats": max(0, settlement["hp_sats"] - new_coll),
            "user_top_up_sats":
                max(0, new_coll - settlement["user_sats"]),
            "user_excess_sats":
                max(0, settlement["user_sats"] - new_coll)})
        lifecycle.mint(self.ledger, currency="USD", p0_cents=p1,
                       mint_cents=state["mint_cents"],
                       user_pubkey=USER_PK, hp_pubkey=HP_PK,
                       created_at=NOW, rolled_from=vault["vault_id"],
                       p0_source="oracle-attestation (roll)")
        self.assertEqual(
            self.ledger.status()["close_record_mismatch_vaults"],
            [vault["vault_id"]])
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.settle(self.ledger, vault_id=new_id,
                             attestation=signed_round(99_000.0),
                             oracle_pubkey=PUBKEY, now=NOW)

    def test_equal_valued_type_flips_flagged(self):
        # Phase 3 preparation, eleventh part
        # (scripts/verify_lifecycle_properties.py): a rechained
        # record whose integer fields were flipped to
        # equal-valued floats (111111.0 for 111111) replayed
        # with no flag, because re-derivation compared with
        # ==; a seq of 1.0/true passed the chain check; and an
        # uppercase party-key hex replayed clean although no
        # writer emits it. Stored types are part of the shape.
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                         attestation=signed_round(99_000.0),
                         oracle_pubkey=PUBKEY, now=NOW)
        honest = self.path.read_text()
        flips = [
            lambda e: e[1].update(
                collateral_sats_per_side=float(
                    e[1]["collateral_sats_per_side"])),
            lambda e: e[1].update(
                total_sats=float(e[1]["total_sats"])),
            lambda e: e[1].update(mint_fee_bps=10.0),
            lambda e: e[1].update(
                user_pubkey=e[1]["user_pubkey"].upper()),
            lambda e: e[2]["settlement"].update(
                user_sats=float(e[2]["settlement"]["user_sats"])),
            lambda e: e[2]["settlement"].update(
                cet_step=float(e[2]["settlement"]["cet_step"])),
            lambda e: e[2]["settlement"].update(
                grid_deviation_sats=False),
        ]
        for flip in flips:
            ledger = self.rewrite_ledger(flip)
            status = ledger.status()
            self.assertTrue(
                status["mint_record_mismatch_vaults"]
                or status["close_record_mismatch_vaults"],
                "type flip replayed clean")
            self.path.write_text(honest)
        for bad_seq in (1.0, True, "1"):
            with self.assertRaises(lifecycle.LifecycleError):
                self.rewrite_ledger(
                    lambda e, s=bad_seq: e[1].update(seq=s))
            self.path.write_text(honest)

    def test_malformed_calls_refuse_atomically(self):
        # Same round: the direct API accepted float/bool/string
        # terms -- mint(p0_cents=9000000.0) journaled a record
        # its own replay then flagged, a caller-asserted
        # p0_source/rolled_from did the same -- and other
        # malformed inputs leaked TypeError/AttributeError/
        # OverflowError instead of LifecycleError. Every
        # malformed call now refuses before journaling.
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        before = self.path.read_bytes()
        calls = [
            lambda: lifecycle.mint(
                self.ledger, currency="USD", p0_cents=9_000_000.0,
                mint_cents=10_000, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW),
            lambda: lifecycle.mint(
                self.ledger, currency="USD", p0_cents=9_000_000,
                mint_cents=10_000, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=float(NOW)),
            lambda: lifecycle.mint(
                self.ledger, currency=["USD"], p0_cents=9_000_000,
                mint_cents=10_000, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW),
            lambda: lifecycle.mint(
                self.ledger, currency="USD", p0_cents=9_000_000,
                mint_cents=9_999, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW,
                p0_source="oracle-attestation"),
            lambda: lifecycle.mint(
                self.ledger, currency="USD", p0_cents=9_000_000,
                mint_cents=9_999, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW,
                rolled_from=vault["vault_id"]),
            lambda: lifecycle.settle(
                self.ledger, vault_id=["x"],
                attestation=signed_round(99_000.0),
                oracle_pubkey=PUBKEY, now=NOW),
            lambda: lifecycle.settle(
                self.ledger, vault_id=vault["vault_id"],
                attestation=signed_round(99_000.0),
                oracle_pubkey="x" * 32, now=NOW),
            lambda: lifecycle.settle(
                self.ledger, vault_id=vault["vault_id"],
                attestation=signed_round(99_000.0),
                oracle_pubkey=PUBKEY, now="now"),
            lambda: lifecycle.collateral_sats("9000000", 10_000),
            lambda: lifecycle.cet_payout(9_000_000, 10_000,
                                         222_222, 160.0),
            lambda: lifecycle.fee_sats(1_000.5, 10),
            lambda: lifecycle.vault_id_hex(
                USER_PK, HP_PK, "USD", 2 ** 64, 10_000, NOW),
            lambda: self.ledger.append([1, 2]),
            lambda: self.ledger.append({1: "x"}),
            lambda: self.ledger.pin_oracle(None),
        ]
        for call in calls:
            with self.assertRaises(lifecycle.LifecycleError):
                call()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(
            self.ledger.status()["mint_record_mismatch_vaults"],
            [])
        self.assertFalse(lifecycle.valid_compressed_pubkey(None))
        self.assertFalse(lifecycle.valid_xonly_pubkey("x" * 32))
        # Mutating a returned entry corrupts neither the
        # in-memory ledger nor the file.
        entry = lifecycle.settle(
            self.ledger, vault_id=vault["vault_id"],
            attestation=signed_round(99_000.0),
            oracle_pubkey=PUBKEY, now=NOW)
        entry["settlement"]["user_sats"] = 1
        self.assertEqual(
            self.ledger.vaults()[vault["vault_id"]]["settlement"]
            ["user_sats"], 101_010)
        self.assertEqual(
            self.ledger.status()["close_record_mismatch_vaults"],
            [])

    def test_unhashable_record_shapes_flag_not_crash(self):
        # Unhashable kind/vault_id shapes crashed status()
        # with TypeError instead of flagging (same round).
        self.ledger.pin_oracle(PUBKEY)
        vault = self.mint_usd()
        lifecycle.settle(self.ledger, vault_id=vault["vault_id"],
                         attestation=signed_round(99_000.0),
                         oracle_pubkey=PUBKEY, now=NOW)
        honest = self.path.read_text()
        shapes = [
            lambda e: e[1].update(kind=["mint"]),
            lambda e: e[2].update(vault_id=["x"]),
            lambda e: e[2].update(settlement="paid"),
            lambda e: e[1].update(p0_source=["x"]),
        ]
        for shape in shapes:
            ledger = self.rewrite_ledger(shape)
            status = ledger.status()  # must not crash
            self.assertTrue(
                any(status[key] for key in (
                    "mint_record_mismatch_vaults",
                    "close_record_mismatch_vaults",
                    "unknown_record_entries",
                    "unaudited_field_entries")),
                "malformed shape replayed clean")
            self.path.write_text(honest)


class LedgerAppendGateTest(unittest.TestCase):
    """Append must not fork the chain, follow a symlink, or claim
    an entry it has not durably written (2026-12-14)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_stale_instance_refuses_instead_of_forking_chain(self):
        # Two instances loaded from the same snapshot both used to
        # append seq 0 chained to prev_hash None; the file then
        # failed to load at all (seq gap at entry 1).
        first = lifecycle.Ledger(self.path)
        stale = lifecycle.Ledger(self.path)
        first.pin_oracle(PUBKEY)
        before = self.path.read_bytes()
        with self.assertRaises(lifecycle.LifecycleError):
            stale.append({"kind": "pin-oracle", "mode": "dry-run",
                          "oracle_pubkey": "02" + "22" * 32})
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(stale.entries, [])
        reloaded = lifecycle.Ledger(self.path)
        self.assertEqual(len(reloaded.entries), 1)
        # A fresh instance appends against current state fine.
        reloaded.append({"kind": "note", "mode": "dry-run"})
        self.assertEqual(len(lifecycle.Ledger(self.path).entries), 2)

    def test_symlink_ledger_refused_at_load_and_append(self):
        target = Path(self.tmp.name) / "elsewhere.jsonl"
        self.path.symlink_to(target)  # dangling: used to be followed
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.Ledger(self.path)
        self.assertFalse(target.exists())
        # Planted after a clean load of a not-yet-existing ledger.
        self.path.unlink()
        ledger = lifecycle.Ledger(self.path)
        self.path.symlink_to(target)
        with self.assertRaises(lifecycle.LifecycleError):
            ledger.append({"kind": "note", "mode": "dry-run"})
        self.assertFalse(target.exists())
        self.assertEqual(ledger.entries, [])

    def test_new_ledger_created_0600_and_reloads(self):
        ledger = lifecycle.Ledger(self.path)
        ledger.pin_oracle(PUBKEY)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode),
                         0o600)
        self.assertEqual(lifecycle.Ledger(self.path).entries,
                         ledger.entries)


class SpeedRound20261218Test(unittest.TestCase):
    """Deep nesting refuses (never RecursionError), the mint
    audit's rolled_from test keeps its exact outcomes without
    the quadratic tuple, and cli._short truncating first is
    byte-identical to sanitizing first."""

    DEEP = "[" * 10_000 + "]" * 10_000

    def test_deeply_nested_json_is_a_named_refusal(self):
        import wp5
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.strict_json_loads(self.DEEP, "ledger entry")
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            state.write_text(self.DEEP)
            with self.assertRaises(wp5.Wp5Error):
                wp5._load_state(state)
        with self.assertRaises(wp5.Wp5Error):
            wp5._json_loads(self.DEEP, "announcement file")

    def test_rolled_from_outcomes_unchanged_incl_unhashable(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = lifecycle.Ledger(Path(tmp) / "l.jsonl")
            ledger.pin_oracle(PUBKEY)
            vault = lifecycle.mint(
                ledger, currency="EUR", p0_cents=8_333_333,
                mint_cents=10_000, user_pubkey=USER_PK,
                hp_pubkey=HP_PK, created_at=NOW - 86_400)
            self.assertEqual(ledger.mint_record_mismatches(), [])
            mint = next(e for e in ledger.entries
                        if e["kind"] == "mint")
            for bad in (["x"], {"x": 1}, "ef" * 32, 7, True):
                mint["rolled_from"] = bad
                self.assertEqual(ledger.mint_record_mismatches(),
                                 [vault["vault_id"]], repr(bad))
            mint["rolled_from"] = None
            self.assertEqual(ledger.mint_record_mismatches(), [])

    def test_short_truncate_first_is_identical(self):
        import cli

        def old(value, limit=80):
            text = "".join(c if c >= " " else "?"
                           for c in str(value))
            return (text if len(text) <= limit
                    else text[:limit - 3] + "...")

        cases = ["", "a", "x" * 79, "x" * 80, "x" * 81,
                 "\x00\x1f\n\tabc" * 40, "é\x01" * 300,
                 "y" * 100_000, 12345, None]
        for case in cases:
            for limit in (80, 500, 4, 3):
                self.assertEqual(cli._short(case, limit),
                                 old(case, limit))


class LedgerStreamingLoadTest(unittest.TestCase):
    """Load parses and chain-verifies line by line, with a
    declared per-line ceiling and no total ceiling (speed round
    queue, 2026-12-18: 50,000 lines used to be parsed in full
    even with the chain broken at entry 0).

    Error precedence changes on purpose: the first defect in
    file order is the one reported, so an early chain break now
    wins over a later malformed or non-UTF-8 line. Every defect
    still refuses when it is the first one; no earlier test
    pinned the old parse-everything-first precedence, only the
    refusals themselves."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ledger.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def chained(events):
        """Writer-shaped lines for events, hash chain recomputed
        the way rewrite_ledger above does it."""
        lines, prev = [], None
        for i, event in enumerate(events):
            entry = dict(event, seq=i, prev_hash=prev)
            entry["entry_hash"] = hashlib.sha256(
                lifecycle._canonical(entry)).hexdigest()
            prev = entry["entry_hash"]
            lines.append(json.dumps(entry, sort_keys=True))
        return lines

    def notes(self, count):
        return self.chained([{"kind": "note", "mode": "dry-run",
                              "n": i} for i in range(count)])

    def padded_line(self, total_bytes):
        """One valid chained entry whose line is exactly
        total_bytes of ASCII (hash length is fixed, so one
        measurement sizes the pad)."""
        base = self.chained([{"kind": "note", "mode": "dry-run",
                              "pad": ""}])[0]
        line = self.chained([{"kind": "note", "mode": "dry-run",
                              "pad": "x" * (total_bytes - len(base))}])[0]
        self.assertEqual(len(line.encode()), total_bytes)
        return line

    def test_early_chain_break_wins_over_every_later_defect(self):
        # Deterministic fail-fast proof, no timing: each tail
        # would raise a DIFFERENT error if it were ever parsed,
        # decoded or measured, so the chain message proves the
        # load stopped at entry 0. The old load reported the
        # tail's error in every case.
        broken = json.loads(self.notes(1)[0])
        broken["prev_hash"] = "00" * 32
        head = (json.dumps(broken, sort_keys=True) + "\n").encode()
        tails = [b"{not json\n",
                 b'{"kind": "\xff"}\n',  # invalid UTF-8
                 b'{"a": 1, "a": 2}\n',  # duplicate key
                 b"x" * (lifecycle.MAX_LEDGER_LINE_BYTES * 4) + b"\n",
                 b"{not json\n" * 5000]
        for tail in tails:
            self.path.write_bytes(head + tail)
            with self.assertRaises(lifecycle.LifecycleError) as ctx:
                lifecycle.Ledger(self.path)
            self.assertEqual(str(ctx.exception),
                             "ledger hash chain broken at entry 0")

    def test_break_mid_chain_wins_over_later_malformed_line(self):
        lines = self.notes(3)
        tampered = json.loads(lines[2])
        tampered["n"] = 999  # hash no longer recomputes
        lines[2] = json.dumps(tampered, sort_keys=True)
        self.path.write_text("\n".join(lines) + "\n{not json\n")
        with self.assertRaises(lifecycle.LifecycleError) as ctx:
            lifecycle.Ledger(self.path)
        self.assertEqual(
            str(ctx.exception),
            "ledger entry 2 hash mismatch (tampered or corrupted)")

    def test_later_defect_still_refuses_when_it_is_the_first(self):
        # Streaming masks nothing: behind a sound chain the
        # malformed, non-UTF-8 and non-object lines refuse with
        # the same messages as before, line numbers included
        # (blank lines still count and are still skipped).
        sound = "\n".join(self.notes(2)) + "\n"
        self.path.write_text(sound + "\n{not json\n")
        with self.assertRaises(lifecycle.LifecycleError) as ctx:
            lifecycle.Ledger(self.path)
        self.assertIn("ledger line 4 is not valid JSON",
                      str(ctx.exception))
        self.path.write_bytes(sound.encode() + b'{"kind": "\xff"}\n')
        with self.assertRaises(lifecycle.LifecycleError) as ctx:
            lifecycle.Ledger(self.path)
        self.assertIn("cannot be read as UTF-8 JSONL",
                      str(ctx.exception))
        self.path.write_text(sound + '["not", "an", "object"]\n')
        with self.assertRaises(lifecycle.LifecycleError) as ctx:
            lifecycle.Ledger(self.path)
        self.assertEqual(str(ctx.exception),
                         "ledger entry 2 is not an object")

    def test_crlf_and_blank_lines_load_as_before(self):
        lines = self.notes(3)
        self.path.write_bytes(
            ("\r\n" + "\r\n\r\n".join(lines) + "\r\n").encode())
        self.assertEqual(len(lifecycle.Ledger(self.path).entries), 3)

    def test_legitimate_long_ledger_loads_and_appends(self):
        # No total ceiling: a long ledger is the legitimate
        # shape. 2,000 entries here (the 50,000-line figure is
        # measured, not re-run in the suite), then one append
        # through the flock re-read and a reload, unchanged.
        self.path.write_text("\n".join(self.notes(2000)) + "\n")
        ledger = lifecycle.Ledger(self.path)
        self.assertEqual(len(ledger.entries), 2000)
        entry = ledger.append({"kind": "note", "mode": "dry-run",
                               "n": 2000})
        self.assertEqual(entry["seq"], 2000)
        self.assertEqual(lifecycle.Ledger(self.path).entries,
                         ledger.entries)

    def test_per_line_ceiling_boundary_at_load(self):
        cap = lifecycle.MAX_LEDGER_LINE_BYTES
        self.path.write_text(self.padded_line(cap) + "\n")
        self.assertEqual(len(lifecycle.Ledger(self.path).entries), 1)
        # One byte over, and a far-over line that is not even
        # JSON: the ceiling refuses both before parsing, so the
        # hostile line is never held or decoded in full.
        for data in ((self.padded_line(cap + 1) + "\n").encode(),
                     b"x" * (cap * 8) + b"\n",
                     b"x" * (cap * 8)):  # no trailing newline either
            self.path.write_bytes(data)
            with self.assertRaises(lifecycle.LifecycleError) as ctx:
                lifecycle.Ledger(self.path)
            self.assertIn("per-line ceiling", str(ctx.exception))

    def test_append_never_writes_what_load_refuses(self):
        cap = lifecycle.MAX_LEDGER_LINE_BYTES
        ledger = lifecycle.Ledger(self.path)
        with self.assertRaises(lifecycle.LifecycleError) as ctx:
            ledger.append({"kind": "note", "mode": "dry-run",
                           "pad": "x" * cap})
        self.assertIn("per-line ceiling", str(ctx.exception))
        self.assertEqual(ledger.entries, [])
        self.assertFalse(self.path.exists())
        # Exactly at the ceiling appends and reloads: seq 0,
        # prev_hash null and a 64-hex hash, as padded_line sized.
        base = len(self.chained([{"kind": "note", "mode": "dry-run",
                                  "pad": ""}])[0])
        ledger.append({"kind": "note", "mode": "dry-run",
                       "pad": "x" * (cap - base)})
        self.assertEqual(len(self.path.read_bytes()), cap + 1)
        self.assertEqual(lifecycle.Ledger(self.path).entries,
                         ledger.entries)


if __name__ == "__main__":
    unittest.main()
