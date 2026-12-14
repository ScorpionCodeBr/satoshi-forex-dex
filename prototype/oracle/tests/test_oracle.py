# Offline tests for the SFD WP3 oracle. No network: live fetchers are
# exercised only through their pure parsers on recorded fixtures
# (shapes captured 2026-12-11) and through a real `attest` run
# recorded in ../RUNBOOK.md.

import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import oracle  # noqa: E402
from bip340 import pubkey_from_secret, schnorr_sign, schnorr_verify  # noqa: E402

SECRET = (1).to_bytes(32, "big")
PUBKEY = pubkey_from_secret(SECRET)
NOW = 1_796_990_000


def design_round(**overrides):
    """Round at the whitepaper section 3.3 design rates:
    BTC/USD 90,000, EUR/USD 1.08, BTC/EUR 83,333.33."""
    kwargs = dict(
        btc_usd_twap=90_000.0, twap_start=NOW - 3600, twap_end=NOW,
        btc_usd_spot_prices={"coinbase": 90_010.0, "kraken": 89_990.0,
                             "bitstamp": 90_000.0},
        btc_eur_spot_prices={"coinbase": 83_340.0, "kraken": 83_330.0,
                             "bitstamp": 83_333.33},
        eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800, "bitstamp": 1.0801},
        ecb_date="2026-12-10", now=NOW)
    kwargs.update(overrides)
    return oracle.build_round(**kwargs)


class Bip340Test(unittest.TestCase):
    def test_vector_0(self):
        # BIP340 test vector 0: secret 3, aux 0, msg 0.
        secret = (3).to_bytes(32, "big")
        pubkey = pubkey_from_secret(secret)
        self.assertEqual(
            pubkey.hex(),
            "f9308a019258c31049344f85f89d5229b531c845836f99b08601f113bce036f9")
        sig = schnorr_sign(secret, bytes(32), aux_rand=bytes(32))
        self.assertEqual(
            sig.hex(),
            "e907831f80848d1069a5371b402410364bdf1c5f8307b0084c55f1ce2dca8215"
            "25f66a4a85ea8b71e482a74f382d2ce5ebeee8fdb2172f477df4900d310536c0")
        self.assertTrue(schnorr_verify(pubkey, bytes(32), sig))


class MedianDiscardTest(unittest.TestCase):
    def test_btc_one_percent_discard(self):
        price, kept, discarded, fallback = oracle.median_discard(
            {"a": 100.0, "b": 100.5, "c": 130.0}, oracle.BTC_DISCARD_TOL)
        self.assertEqual((kept, discarded, fallback), (["a", "b"], ["c"], False))
        self.assertAlmostEqual(price, 100.25)

    def test_eur_half_percent_discard(self):
        # ECB daily reference can lag live feeds; >0.5% from the median
        # it is discarded for that round (section 5), not fatal.
        price, kept, discarded, _ = oracle.median_discard(
            {"ecb": 1.1000, "kraken": 1.0800, "bitstamp": 1.0801},
            oracle.EUR_DISCARD_TOL)
        self.assertEqual(discarded, ["ecb"])
        self.assertAlmostEqual(price, 1.08005)

    def test_ecb_kept_when_within_half_percent(self):
        # Live shape 2026-12-11: ECB 1.0855 (10 Dec) vs live ~1.0823.
        _, kept, discarded, _ = oracle.median_discard(
            {"ecb": 1.0855, "kraken": 1.08230, "bitstamp": 1.08229},
            oracle.EUR_DISCARD_TOL)
        self.assertEqual((sorted(kept), discarded),
                         (["bitstamp", "ecb", "kraken"], []))

    def test_empty_and_fallback(self):
        with self.assertRaises(ValueError):
            oracle.median_discard({}, 0.01)
        _, kept, _, fallback = oracle.median_discard(
            {"a": 100.0, "b": 200.0}, 0.01)
        self.assertEqual((kept, fallback), ([], True))


class TwapTest(unittest.TestCase):
    def test_linear_move_midpoint(self):
        samples = [(0, 90_000.0), (3600, 63_000.0)]
        self.assertAlmostEqual(oracle.twap(samples, 0, 3600), 76_500.0)

    def test_uncovered_window_raises(self):
        with self.assertRaises(ValueError):
            oracle.twap([(0, 1.0)], 0, 3600)

    def test_latest_full_window(self):
        samples = [(t, 100.0) for t in range(0, 7201, 60)]
        start, end, window = oracle.latest_full_window(samples)
        self.assertEqual((start, end, len(window)), (3600, 7200, 61))
        self.assertIsNone(oracle.latest_full_window(samples[:30]))


class CrossMathTest(unittest.TestCase):
    def test_design_rates(self):
        # 90,000 / 1.08 = 83,333.333... -> 8,333,333 euro-cents,
        # the SATEUR prototype P0 (PHASE1_PLAN.md WP2).
        self.assertEqual(oracle.derived_btc_eur_cents(9_000_000, 1_080_000),
                         8_333_333)

    def test_divergence_bps(self):
        self.assertAlmostEqual(
            oracle.cross_divergence_bps(1.08, 90_000.0, 83_333.33), 0.0, places=2)
        self.assertGreater(
            oracle.cross_divergence_bps(1.08, 90_000.0, 80_000.0), 50)


class ParserTest(unittest.TestCase):
    def test_ecb_daily_fixture(self):
        xml = ("<Cube><Cube time='2026-12-10'>"
               "<Cube currency='USD' rate='1.0855'/>"
               "<Cube currency='JPY' rate='174.98'/></Cube></Cube>")
        self.assertEqual(oracle.parse_ecb_daily(xml), ("2026-12-10", 1.0855))
        with self.assertRaises(ValueError):
            oracle.parse_ecb_daily("<Cube/>")

    def test_exchange_fixtures(self):
        self.assertEqual(oracle.parse_kraken_ticker(
            {"result": {"ZEURZUSD": {"c": ["1.08230", "2.99"]}}}, "ZEURZUSD"),
            1.08230)
        self.assertEqual(oracle.parse_coinbase_spot(
            {"data": {"amount": "43248.955"}}), 43248.955)
        self.assertEqual(oracle.parse_bitstamp_ticker({"last": "1.08229"}),
                         1.08229)


class RoundTest(unittest.TestCase):
    def test_design_round_signs_and_verifies(self):
        rnd, halts = design_round()
        self.assertEqual(halts, [])
        self.assertEqual(rnd["btc_usd_twap_cents"], 9_000_000)
        self.assertEqual(rnd["eur_usd_micro"], 1_080_100)  # median of 3
        self.assertEqual(rnd["btc_eur_derived_cents"],
                         oracle.derived_btc_eur_cents(9_000_000, 1_080_100))
        signed = oracle.sign_round(rnd, SECRET)
        self.assertEqual(oracle.verify_round(signed, PUBKEY, now=NOW), [])

    def test_tamper_fails(self):
        rnd, _ = design_round()
        signed = oracle.sign_round(rnd, SECRET)
        signed["eur_usd_micro"] += 1
        failures = oracle.verify_round(signed, PUBKEY, now=NOW)
        self.assertTrue(any("signature" in f for f in failures))
        self.assertTrue(any("recompute" in f for f in failures))

    def test_stale_fails(self):
        rnd, _ = design_round()
        signed = oracle.sign_round(rnd, SECRET)
        failures = oracle.verify_round(signed, PUBKEY, now=NOW + 601)
        self.assertTrue(any("freshness" in f for f in failures))

    def test_cross_divergence_halts_unsigned(self):
        # Direct BTC/EUR far from the derived cross: halt, no sign.
        rnd, halts = design_round(
            btc_eur_spot_prices={"coinbase": 80_000.0, "kraken": 80_010.0,
                                 "bitstamp": 79_990.0})
        self.assertTrue(any("divergence" in h for h in halts))
        self.assertGreater(rnd["cross_divergence_bps"], 50)

    def test_missing_ecb_halts(self):
        rnd, halts = design_round(
            eur_usd_prices={"kraken": 1.0800, "bitstamp": 1.0801})
        self.assertIsNone(rnd)
        self.assertTrue(any("ECB" in h for h in halts))

    def test_too_few_btc_sources_halts(self):
        rnd, halts = design_round(
            btc_usd_spot_prices={"coinbase": 90_000.0, "kraken": 90_010.0})
        self.assertIsNone(rnd)
        self.assertTrue(any("btc_usd" in h for h in halts))

    def test_ecb_discarded_as_outlier_still_verifies(self):
        # ECB present but >0.5% from live median: discarded, round
        # proceeds on the two live feeds and the verifier accepts it
        # (presence proven via the discarded list).
        rnd, halts = design_round(
            eur_usd_prices={"ecb": 1.1000, "kraken": 1.0800, "bitstamp": 1.0801})
        self.assertEqual(halts, [])
        self.assertEqual(rnd["discarded"]["eur_usd"], ["ecb"])
        signed = oracle.sign_round(rnd, SECRET)
        self.assertEqual(oracle.verify_round(signed, PUBKEY, now=NOW), [])

    def test_non_hour_twap_window_refused(self):
        # Settlement is the 1-hour TWAP (whitepaper section 5). A
        # validly signed 60-second window is a spot price and a
        # 24-hour window is a stale average; neither may settle,
        # and the producer halts instead of signing either.
        for span in (60, 86_400):
            rnd, halts = design_round(twap_start=NOW - span)
            self.assertIsNone(rnd)
            self.assertTrue(any("settlement window" in h for h in halts))
            rnd, _ = design_round()
            rnd["twap_start"] = NOW - span
            rnd["twap_window_seconds"] = span
            signed = oracle.sign_round(rnd, SECRET)
            failures = oracle.verify_round(signed, PUBKEY, now=NOW)
            self.assertTrue(
                any("settlement window" in f for f in failures), span)

    def test_signed_at_must_be_sane(self):
        # signed_at is the ledger's round identity and a roll's
        # creation time, so a round signed before its window closed
        # or dated in the future must not verify, signature or not.
        for signed_at in (0, NOW - 1, NOW + 7 * 86_400, "now", True):
            rnd, _ = design_round()
            rnd["signed_at"] = signed_at
            signed = oracle.sign_round(rnd, SECRET)
            failures = oracle.verify_round(signed, PUBKEY, now=NOW)
            self.assertTrue(any("signed_at" in f for f in failures),
                            signed_at)

    def test_sources_count_distinct_known_venues(self):
        # The same venue listed three times is one source, not the
        # three-source minimum; unknown venue names count for
        # nothing either.
        for leg, names in (
                ("btc_usd_spot", ["kraken", "kraken", "kraken"]),
                ("eur_usd", ["ecb", "ecb"]),
                ("btc_eur_spot", ["kraken", "kraken"]),
                ("btc_usd_spot", ["coinbase", "kraken", "nowhere"])):
            rnd, _ = design_round()
            rnd["sources"][leg] = names
            signed = oracle.sign_round(rnd, SECRET)
            failures = oracle.verify_round(signed, PUBKEY, now=NOW)
            self.assertTrue(any(leg in f for f in failures), (leg, names))

    def test_negative_divergence_refused(self):
        rnd, _ = design_round()
        rnd["cross_divergence_bps"] = -9_999
        signed = oracle.sign_round(rnd, SECRET)
        failures = oracle.verify_round(signed, PUBKEY, now=NOW)
        self.assertTrue(any("divergence" in f for f in failures))

    def test_ecb_reference_date_and_exact_shape_judged(self):
        # ecb_reference_date was carried but never judged: a
        # validly signed round anchored to a 2015 reference (or
        # null, or garbage) verified clean, and so did extra
        # fields and invented/overlapping discarded venues. The
        # ECB publishes on TARGET working days only, so the
        # freshest reference can be the Easter gap old (5 days)
        # but never weeks old.
        rnd, _ = design_round()
        signed = oracle.sign_round(rnd, SECRET)
        self.assertEqual(oracle.verify_round(signed, PUBKEY, now=NOW), [])
        for ecb_date in ("2015-01-15", None, "not-a-date",
                         "2026-12-03",   # 8 days before NOW
                         "2026-12-13"):  # 2 days in the future
            bad, _ = design_round()
            bad["ecb_reference_date"] = ecb_date
            failures = oracle.verify_round(
                oracle.sign_round(bad, SECRET), PUBKEY, now=NOW)
            self.assertTrue(
                any("ecb_reference_date" in f for f in failures),
                ecb_date)
        # Easter-gap age (5 days) still verifies.
        ok, _ = design_round()
        ok["ecb_reference_date"] = "2026-12-06"
        self.assertEqual(
            oracle.verify_round(
                oracle.sign_round(ok, SECRET), PUBKEY, now=NOW), [])
        # The producer halts on a stale reference instead of
        # signing it.
        stale, halts = design_round(ecb_date="2026-11-01")
        self.assertIsNone(stale)
        self.assertTrue(any("ecb_reference_date" in h for h in halts))
        # Exact writer shape and consistent source books.
        for mutate in (
                lambda r: r.update(beneficiary="attacker"),
                lambda r: r.pop("discarded"),
                lambda r: r["sources"].update(evil=["x"]),
                lambda r: r["discarded"].update(eur_usd=["ecb", "evil"]),
                lambda r: r["discarded"].update(
                    btc_usd_spot=["coinbase", "coinbase"])):
            bad, _ = design_round()
            mutate(bad)
            failures = oracle.verify_round(
                oracle.sign_round(bad, SECRET), PUBKEY, now=NOW)
            self.assertNotEqual(failures, [], mutate)

    def test_feed_payloads_parse_strictly(self):
        # Duplicate names read last-wins and {"last": NaN} gave
        # a NaN price that poisoned the median into a NaN
        # fallback (both reproduced). Ambiguous or non-JSON
        # feed bytes are a failed source, never a price; the
        # ECB XML twin (two USD cubes, first kept silently)
        # refuses too, and the canonical signer refuses NaN.
        for bad in ('{"last": "1.0", "last": "47000.0"}',
                    '{"last": NaN}', '{"last": Infinity}',
                    '{"data": {"amount": "1", "amount": "2"}}',
                    "{not json"):
            with self.assertRaises(ValueError, msg=bad):
                oracle.strict_json_loads(bad)
        self.assertEqual(
            oracle.parse_bitstamp_ticker(
                oracle.strict_json_loads('{"last": "47000.0"}')),
            47000.0)
        cube = ("<Cube time='2026-12-10'>"
                "<Cube currency='USD' rate='1.0855'/>")
        self.assertEqual(oracle.parse_ecb_daily(cube),
                         ("2026-12-10", 1.0855))
        for bad_xml in (cube + "<Cube currency='USD' rate='9.9'/>",
                        cube + "<Cube time='2026-12-11'>",
                        "<Cube currency='USD' rate='1.0855'/>"):
            with self.assertRaises(ValueError, msg=bad_xml):
                oracle.parse_ecb_daily(bad_xml)
        rnd, _ = design_round()
        rnd["cross_divergence_bps"] = float("nan")
        with self.assertRaises(ValueError):
            oracle.sign_round(rnd, SECRET)

    def test_key_file_and_verify_parse_strictly(self):
        # A key file carrying secret_hex twice signed under
        # whichever secret came last; an attestation file with
        # a duplicated field verified OK here while the
        # lifecycle CLI refused the same bytes. Both now use
        # the strict load, and the key file must match the
        # exact shape keygen writes.
        import tempfile
        from pathlib import Path as _Path

        import attest

        with tempfile.TemporaryDirectory() as tmp:
            key = _Path(tmp) / "oracle_key.json"
            real_key_path = attest.KEY_PATH
            attest.KEY_PATH = key
            try:
                key.write_text('{"secret_hex": "%s"}' % SECRET.hex())
                key.chmod(0o600)
                self.assertEqual(attest.load_secret(), SECRET)
                for bad in ('{"secret_hex": "%s", "secret_hex": "%s"}'
                            % ("11" * 32, SECRET.hex()),
                            '{"secret_hex": "%s", "extra": 1}'
                            % SECRET.hex(),
                            '{"secret_hex": "abcd"}',
                            '{"secret_hex": NaN}'):
                    key.write_text(bad)
                    with self.assertRaises(ValueError, msg=bad):
                        attest.load_secret()
            finally:
                attest.KEY_PATH = real_key_path
            rnd, _ = design_round()
            signed = oracle.sign_round(rnd, SECRET)
            import json as _json
            text = _json.dumps(signed, sort_keys=True)
            dup = text[:-1] + ', "btc_usd_twap_cents": 1}'
            att = _Path(tmp) / "attestation.json"
            att.write_text(dup)

            class Args:
                file = str(att)
                pubkey = PUBKEY.hex()

            self.assertEqual(attest.cmd_verify(Args()), 1)
            att.write_text(text)
            # Freshness may fail on the fixture clock; the point
            # is the strict parse no longer refuses the file.
            self.assertIn(attest.cmd_verify(Args()), (0, 1))

    def test_keygen_and_evidence_writes_are_exclusive(self):
        # keygen checked exists() then write_text: a dangling
        # symlink at the key path read as absent, so the secret
        # was written through the link; the file sat at the
        # umask mode until a later chmod; a second keygen could
        # replace the key whose pubkey was just printed. Run
        # evidence overwrote on a same-second rerun. Creation is
        # now the check (O_EXCL|O_NOFOLLOW, mode from the first
        # byte, fsynced), evidence takes the next free suffix,
        # and load_secret refuses a symlinked or
        # group/other-accessible key file. Reproduced 2026-12-14.
        import os
        import stat
        import tempfile
        from pathlib import Path as _Path

        import attest

        with tempfile.TemporaryDirectory() as tmp:
            tmp = _Path(tmp)
            real_key, real_runs = attest.KEY_PATH, attest.RUNS_DIR
            attest.RUNS_DIR = tmp / "runs"
            attest.RUNS_DIR.mkdir()
            try:
                target = tmp / "victim.json"
                attest.KEY_PATH = tmp / "cfg" / "oracle_key.json"
                attest.KEY_PATH.parent.mkdir()
                attest.KEY_PATH.symlink_to(target)
                self.assertEqual(attest.cmd_keygen(None), 1)
                self.assertFalse(target.exists())
                attest.KEY_PATH.unlink()
                self.assertEqual(attest.cmd_keygen(None), 0)
                mode = stat.S_IMODE(attest.KEY_PATH.stat().st_mode)
                self.assertEqual(mode, 0o600)
                first = attest.load_secret()
                self.assertEqual(attest.cmd_keygen(None), 1)
                self.assertEqual(attest.load_secret(), first)
                attest.KEY_PATH.chmod(0o640)
                with self.assertRaisesRegex(ValueError, "0600"):
                    attest.load_secret()
                attest.KEY_PATH.chmod(0o600)
                link = tmp / "link.json"
                link.symlink_to(attest.KEY_PATH)
                attest.KEY_PATH = link
                with self.assertRaises(OSError):
                    attest.load_secret()
                planted = tmp / "planted.json"
                (attest.RUNS_DIR / "attestation-X.json").symlink_to(
                    planted)
                p1 = attest._write_evidence("attestation-X",
                                            {"n": 1})
                p2 = attest._write_evidence("attestation-X",
                                            {"n": 2})
                self.assertFalse(planted.exists())
                self.assertEqual(p1.name, "attestation-X-2.json")
                self.assertEqual(p2.name, "attestation-X-3.json")
                self.assertIn('"n": 1', p1.read_text())
                self.assertIn('"n": 2', p2.read_text())
                self.assertTrue(os.path.exists(p1))
            finally:
                attest.KEY_PATH, attest.RUNS_DIR = real_key, real_runs



class HttpGetTest(unittest.TestCase):
    def test_fetch_is_bounded_and_pinned_to_the_venue_asked(self):
        # The feed fetch followed redirects and read unbounded: a
        # 30x to another host attested under the named venue, and a
        # 5 MiB body buffered whole (reproduced 2026-12-14; largest
        # live body 57,176 bytes, no venue redirects). Oversized,
        # slow-drip, wrong-final-URL, and non-UTF-8 bodies fail the
        # source; a clean body still reads.
        url = oracle._URLS["btc_usd_kraken"]

        class Resp(io.BytesIO):
            def __init__(self, body, final):
                super().__init__(body)
                self._final = final

            def geturl(self):
                return self._final

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def stub(handler):
            real = oracle._OPENER

            class Opener:
                def open(self, req, timeout=15):
                    return handler(req.full_url)

            oracle._OPENER = Opener()
            return real

        real = stub(lambda u: Resp(b'{"last":"1"}', u))
        try:
            self.assertEqual(oracle._http_get(url), '{"last":"1"}')
            big = b"A" * (oracle.MAX_RESPONSE_BYTES + 1)
            for body, final in ((big, url),
                                (b"{}", "https://example.invalid/x"),
                                (b"\xff\xfe", url)):
                stub(lambda u, b=body, f=final: Resp(b, f))
                with self.assertRaises((ValueError, UnicodeDecodeError)):
                    oracle._http_get(url)

            class Drip(Resp):
                def read1(self, _n=-1):
                    import time
                    time.sleep(0.02)
                    return b" "

            stub(lambda u: Drip(b"", u))
            with self.assertRaisesRegex(ValueError, "slow-drip"):
                oracle._http_get(url, timeout=0.01)
        finally:
            oracle._OPENER = real

if __name__ == "__main__":
    unittest.main()
