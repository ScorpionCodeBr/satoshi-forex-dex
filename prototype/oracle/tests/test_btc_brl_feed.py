# Offline tests for the SFD Phase 2 live BTC/BRL spot
# feed (prototype/oracle/btc_brl_feed.py), the PTAX
# walk-back (ptax_feed.fetch_latest_ptax) and the attest
# CLI's BRL collector (attest.collect_brl_inputs). No
# network, no key: every payload is a literal in the
# live-verified 2026-12-17 venue shape and every expected
# value is a hand literal at the section 3.5 design
# rates (BTC/USD 90,000, PTAX buy 5.679660 / sell
# 5.680340, derived BTC/BRL R$ 511,200 = 51,120,000
# centavos), never a formula run backwards.

import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import attest  # noqa: E402
import btc_brl_feed  # noqa: E402
import oracle  # noqa: E402
import ptax_feed  # noqa: E402

# 2026-12-11 11:53:20 UTC, the design-round clock of
# test_brl_round_wiring.py (a Friday); PTAX dated
# 2026-12-11 is same-day fresh.
NOW = 1_796_990_000

MB_ROW = ('{"pair": "BTC-BRL", "last": "511200.00000000", '
          '"high": "520000.00000000", "low": "500000.00000000"}')
BINANCE_BODY = '{"symbol": "BTCBRL", "price": "511200.00"}'
OKX_ROW = ('{"instType": "SPOT", "instId": "BTC-BRL", '
           '"last": "511200.00"}')
OKX_BODY = '{"code": "0", "data": [' + OKX_ROW + '], "msg": ""}'
FOXBIT_ROW = ('{"market_symbol": "btcbrl", '
              '"last_trade": {"price": "511200.00", '
              '"amount": "0.01"}}')
FOXBIT_BODY = '{"data": [' + FOXBIT_ROW + ']}'


class MercadoBitcoinParserTest(unittest.TestCase):
    def test_pair_row_happy_path(self):
        self.assertEqual(
            btc_brl_feed.parse_mercado_bitcoin_ticker(
                "[" + MB_ROW + "]"),
            511200.0)

    def test_symbol_field_and_other_markets_ignored(self):
        body = ('[{"pair": "ETH-BRL", "last": "18000.00"}, '
                '{"symbol": "BTC-BRL", "last": "511000.50"}]')
        self.assertEqual(
            btc_brl_feed.parse_mercado_bitcoin_ticker(
                body.encode("utf-8")),
            511000.50)

    def test_duplicate_matching_rows_refuse(self):
        # Even identical duplicates: two rows claiming one
        # market is not the researched contract.
        with self.assertRaisesRegex(ValueError, "exactly 1"):
            btc_brl_feed.parse_mercado_bitcoin_ticker(
                "[" + MB_ROW + ", " + MB_ROW + "]")

    def test_no_matching_row_and_ambiguous_row_refuse(self):
        with self.assertRaisesRegex(ValueError, "exactly 1"):
            btc_brl_feed.parse_mercado_bitcoin_ticker(
                '[{"pair": "BTC-USD", "last": "90000.00"}]')
        with self.assertRaisesRegex(ValueError, "exactly 1"):
            btc_brl_feed.parse_mercado_bitcoin_ticker("[]")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            btc_brl_feed.parse_mercado_bitcoin_ticker(
                '[{"pair": "BTC-BRL", "symbol": "ETH-BRL", '
                '"last": "511200.00"}]')

    def test_malformed_payloads_refuse(self):
        cases = [
            ('{"pair": "BTC-BRL"}', "not a ticker list"),
            ("[511200]", "not an object"),
            ('[{"pair": "BTC-BRL"}]', "missing last"),
            ('[{"pair": "BTC-BRL", "last": "511200.00", '
             '"last": "1.00"}]', "duplicate key"),
            ("not json", "not valid JSON"),
        ]
        for body, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    btc_brl_feed.parse_mercado_bitcoin_ticker(body)


class BinanceParserTest(unittest.TestCase):
    def test_happy_path(self):
        self.assertEqual(
            btc_brl_feed.parse_binance_ticker(BINANCE_BODY),
            511200.0)

    def test_wrong_symbol_refuses(self):
        # A BTC/USDT print must never settle as BRL.
        with self.assertRaisesRegex(ValueError, "not BTCBRL"):
            btc_brl_feed.parse_binance_ticker(
                '{"symbol": "BTCUSDT", "price": "90000.00"}')
        with self.assertRaisesRegex(ValueError, "not BTCBRL"):
            btc_brl_feed.parse_binance_ticker(
                '{"price": "511200.00"}')

    def test_malformed_payloads_refuse(self):
        cases = [
            ('[{"symbol": "BTCBRL"}]', "not an object"),
            ('{"symbol": "BTCBRL"}', "missing price"),
            ('{"symbol": "BTCBRL", "price": "511200.00", '
             '"price": "1.00"}', "duplicate key"),
        ]
        for body, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    btc_brl_feed.parse_binance_ticker(body)


class OkxParserTest(unittest.TestCase):
    def test_happy_path(self):
        self.assertEqual(
            btc_brl_feed.parse_okx_ticker(OKX_BODY),
            511200.0)
        self.assertEqual(
            btc_brl_feed.parse_okx_ticker(
                OKX_BODY.encode("utf-8")),
            511200.0)

    def test_code_must_be_exactly_string_zero(self):
        # An error envelope refuses by name even with a
        # well-formed data row inside, and a numeric 0
        # is a different (unverified) schema.
        for code in ('"1"', '"50011"', "0", "null", "true"):
            body = OKX_BODY.replace('"0"', code)
            with self.subTest(code=code):
                with self.assertRaisesRegex(
                        ValueError, 'not the string "0"'):
                    btc_brl_feed.parse_okx_ticker(body)
        with self.assertRaisesRegex(
                ValueError, 'not the string "0"'):
            btc_brl_feed.parse_okx_ticker(
                '{"data": [' + OKX_ROW + ']}')

    def test_data_envelope_shape_refuses(self):
        cases = [
            ('[]', "not an object"),
            ('{"code": "0"}', "missing data"),
            ('{"code": "0", "data": {"instId": "BTC-BRL"}}',
             "data field is not a list"),
            ('{"code": "0", "data": []}', "exactly 1"),
            # Even identical duplicates: two rows claiming
            # one market is not the verified contract.
            ('{"code": "0", "data": [' + OKX_ROW + ', '
             + OKX_ROW + ']}', "exactly 1"),
            ('{"code": "0", "data": [511200]}',
             "not an object"),
        ]
        for body, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    btc_brl_feed.parse_okx_ticker(body)

    def test_wrong_instrument_or_type_refuses(self):
        # A BTC/USDT print must never settle as BRL, and
        # a swap/futures print is not a spot source.
        cases = [
            (OKX_BODY.replace('"BTC-BRL"', '"BTC-USDT"'),
             "not BTC-BRL"),
            ('{"code": "0", "data": [{"instType": "SPOT", '
             '"last": "511200.00"}]}', "not BTC-BRL"),
            (OKX_BODY.replace('"SPOT"', '"SWAP"'),
             "not SPOT"),
            (OKX_BODY.replace('"SPOT"', '"FUTURES"'),
             "not SPOT"),
            ('{"code": "0", "data": [{"instId": "BTC-BRL", '
             '"last": "511200.00"}]}', "not SPOT"),
        ]
        for body, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    btc_brl_feed.parse_okx_ticker(body)

    def test_missing_or_bad_last_refuses(self):
        cases = [
            ('{"code": "0", "data": [{"instType": "SPOT", '
             '"instId": "BTC-BRL"}]}', "missing last"),
            (OKX_BODY.replace('"511200.00"', "511200.00"),
             "not a decimal string"),
            (OKX_BODY.replace('"511200.00"', "true"),
             "not a decimal string"),
            (OKX_BODY.replace('"511200.00"', '"5.112e5"'),
             "not a plain decimal"),
            (OKX_BODY.replace('"511200.00"', '"0"'),
             "not a positive price"),
        ]
        for body, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    btc_brl_feed.parse_okx_ticker(body)
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            btc_brl_feed.parse_okx_ticker(
                '{"code": "0", "data": [{"instType": "SPOT", '
                '"instId": "BTC-BRL", "last": "511200.00", '
                '"last": "1.00"}]}')


class FoxbitParserTest(unittest.TestCase):
    def test_happy_path(self):
        self.assertEqual(
            btc_brl_feed.parse_foxbit_ticker(FOXBIT_BODY),
            511200.0)
        self.assertEqual(
            btc_brl_feed.parse_foxbit_ticker(
                FOXBIT_BODY.encode("utf-8")),
            511200.0)

    def test_wrong_market_symbol_refuses(self):
        # A BTC/USDT print must never settle as BRL.
        with self.assertRaisesRegex(ValueError, "not btcbrl"):
            btc_brl_feed.parse_foxbit_ticker(
                FOXBIT_BODY.replace('"btcbrl"', '"btcusdt"'))
        with self.assertRaisesRegex(ValueError, "not btcbrl"):
            btc_brl_feed.parse_foxbit_ticker(
                '{"data": [{"last_trade": '
                '{"price": "511200.00"}}]}')

    def test_data_envelope_shape_refuses(self):
        cases = [
            ('[]', "not an object"),
            ('{}', "missing data"),
            ('{"data": {"market_symbol": "btcbrl"}}',
             "data field is not a list"),
            ('{"data": "btcbrl"}',
             "data field is not a list"),
            ('{"data": []}', "exactly 1"),
            # Even identical duplicates: two rows claiming
            # one market is not the researched contract.
            ('{"data": [' + FOXBIT_ROW + ', ' + FOXBIT_ROW
             + ']}', "exactly 1"),
            ('{"data": [511200]}', "not an object"),
        ]
        for body, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    btc_brl_feed.parse_foxbit_ticker(body)

    def test_missing_last_trade_or_price_refuses(self):
        cases = [
            ('{"data": [{"market_symbol": "btcbrl"}]}',
             "missing last_trade"),
            ('{"data": [{"market_symbol": "btcbrl", '
             '"last_trade": "511200.00"}]}',
             "last_trade field is not an object"),
            ('{"data": [{"market_symbol": "btcbrl", '
             '"last_trade": {}}]}',
             "last_trade is missing price"),
        ]
        for body, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(ValueError, reason):
                    btc_brl_feed.parse_foxbit_ticker(body)

    def test_bad_prices_and_duplicate_keys_refuse(self):
        cases = [
            ('511200.00', "not a decimal string"),
            ('true', "not a decimal string"),
            ('"5.112e5"', "not a plain decimal"),
            ('"+511200.00"', "not a plain decimal"),
            ('"-511200.00"', "not a plain decimal"),
            ('"0"', "not a positive price"),
            ('"0.00"', "not a positive price"),
            ('"1000000000.00"', "plausible-price bound"),
        ]
        for price, reason in cases:
            body = ('{"data": [{"market_symbol": "btcbrl", '
                    '"last_trade": {"price": %s}}]}' % price)
            with self.subTest(price=price):
                with self.assertRaisesRegex(ValueError, reason):
                    btc_brl_feed.parse_foxbit_ticker(body)
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            btc_brl_feed.parse_foxbit_ticker(
                '{"data": [{"market_symbol": "btcbrl", '
                '"last_trade": {"price": "511200.00", '
                '"price": "1.00"}}]}')


class PriceStrictnessTest(unittest.TestCase):
    # The same price-field rule on every venue: plain
    # unsigned decimal string, positive, below the
    # plausible bound. Exercised through Binance; the
    # other parsers share the helper.
    def test_bad_prices_refuse(self):
        cases = [
            ('"0"', "not a positive price"),
            ('"0.00"', "not a positive price"),
            ('"-511200.00"', "not a plain decimal"),
            ('"garbage"', "not a plain decimal"),
            ('""', "not a plain decimal"),
            ('" 511200.00"', "not a plain decimal"),
            ('"511200.00 "', "not a plain decimal"),
            ('"5.112e5"', "not a plain decimal"),
            ('"511_200.00"', "not a plain decimal"),
            ('"511200."', "not a plain decimal"),
            ('".5"', "not a plain decimal"),
            ('"NaN"', "not a plain decimal"),
            ('511200.00', "not a decimal string"),
            ('true', "not a decimal string"),
            ('null', "not a decimal string"),
            ('"1000000000.00"', "plausible-price bound"),
            ('"999999999999"', "plausible-price bound"),
        ]
        for price, reason in cases:
            body = ('{"symbol": "BTCBRL", "price": %s}' % price)
            with self.subTest(price=price):
                with self.assertRaisesRegex(ValueError, reason):
                    btc_brl_feed.parse_binance_ticker(body)

    def test_just_below_bound_parses(self):
        self.assertEqual(
            btc_brl_feed.parse_binance_ticker(
                '{"symbol": "BTCBRL", '
                '"price": "999999999.99"}'),
            999999999.99)


class FetchAggregationTest(unittest.TestCase):
    def test_all_venues_answer(self):
        calls = []
        bodies = {
            "mercadobitcoin": '[{"pair": "BTC-BRL", '
                              '"last": "511000.00"}]',
            "binance": '{"symbol": "BTCBRL", '
                       '"price": "511200.00"}',
            "okx": '{"code": "0", "data": '
                   '[{"instType": "SPOT", '
                   '"instId": "BTC-BRL", '
                   '"last": "511400.00"}], "msg": ""}',
            "foxbit": '{"data": [{"market_symbol": "btcbrl", '
                      '"last_trade": '
                      '{"price": "511600.00"}}]}',
        }

        def fake_opener(url, timeout):
            calls.append((url, timeout))
            for key, body in bodies.items():
                if key in url:
                    return body
            raise AssertionError(url)

        prices, errors = btc_brl_feed.fetch_btc_brl_spot(
            opener=fake_opener, timeout=7)
        self.assertEqual(prices, {"mercado_bitcoin": 511000.0,
                                  "binance": 511200.0,
                                  "okx": 511400.0,
                                  "foxbit": 511600.0})
        self.assertEqual(errors, {})
        self.assertEqual(
            [url for url, _ in calls],
            ["https://api.mercadobitcoin.net/api/v4/tickers"
             "?symbols=BTC-BRL",
             "https://data-api.binance.vision/api/v3/ticker"
             "/price?symbol=BTCBRL",
             "https://www.okx.com/api/v5/market/ticker"
             "?instId=BTC-BRL",
             "https://api.foxbit.com.br/rest/v3/markets"
             "/btcbrl/ticker/24hr"])
        self.assertEqual([t for _, t in calls], [7, 7, 7, 7])

    def test_foxbit_down_still_leaves_three_prices(self):
        # Four venues against the leg minimum of three:
        # one failure (here foxbit) still meets it; two
        # would leave build_round to halt.
        def fake_opener(url, timeout):
            if "foxbit" in url:
                raise OSError("connection refused")
            if "mercadobitcoin" in url:
                return "[" + MB_ROW + "]"
            if "binance" in url:
                return BINANCE_BODY
            return OKX_BODY.encode("utf-8")

        prices, errors = btc_brl_feed.fetch_btc_brl_spot(
            opener=fake_opener)
        self.assertEqual(prices, {"mercado_bitcoin": 511200.0,
                                  "binance": 511200.0,
                                  "okx": 511200.0})
        self.assertEqual(list(errors), ["foxbit"])
        self.assertIn("connection refused", errors["foxbit"])

    def test_bad_timeout_refuses_before_any_fetch(self):
        with self.assertRaisesRegex(ValueError, "timeout"):
            btc_brl_feed.fetch_btc_brl_spot(
                opener=lambda url, timeout: OKX_BODY,
                timeout=0)


def ptax_body(day):
    return ('{"value": [{"cotacaoCompra": 5.679660, '
            '"cotacaoVenda": 5.680340, '
            '"dataHoraCotacao": "%s 13:04:25"}]}'
            % day.isoformat())


class PtaxWalkBackTest(unittest.TestCase):
    # 2026-12-11 is a Friday, 12 Saturday, 13 Sunday.
    def test_weekend_walk_back_to_friday_fix(self):
        calls = []

        def fake_opener(url, timeout):
            calls.append(url)
            if "12-11-2026" in url:
                return ptax_body(datetime.date(2026, 12, 11))
            return '{"value": []}'

        fix = ptax_feed.fetch_latest_ptax(
            datetime.date(2026, 12, 13), opener=fake_opener)
        self.assertEqual(fix, {"ptax_buy_usd_brl_micro": 5_679_660,
                               "ptax_sell_usd_brl_micro": 5_680_340,
                               "ptax_date": "2026-12-11"})
        self.assertEqual(len(calls), 3)
        self.assertIn("12-13-2026", calls[0])
        self.assertIn("12-12-2026", calls[1])
        self.assertIn("12-11-2026", calls[2])

    def test_empty_value_is_no_fix_subclass(self):
        with self.assertRaises(ptax_feed.NoFix):
            ptax_feed.parse_ptax_response('{"value": []}')
        self.assertTrue(
            issubclass(ptax_feed.NoFix, ValueError))

    def test_non_nofix_error_propagates_without_walking(self):
        # A payload with no closing bulletin is a broken
        # feed, not a weekend: one call, error out, and
        # it is not a NoFix.
        calls = []

        def fake_opener(url, timeout):
            calls.append(url)
            return ('{"value": [{"cotacaoCompra": 5.60, '
                    '"cotacaoVenda": 5.6010, '
                    '"dataHoraCotacao": "2026-12-13 10:00:00", '
                    '"tipoBoletim": "Abertura"}]}')

        with self.assertRaisesRegex(
                ValueError, "Fechamento") as caught:
            ptax_feed.fetch_latest_ptax(
                "2026-12-13", opener=fake_opener)
        self.assertNotIsInstance(caught.exception,
                                 ptax_feed.NoFix)
        self.assertEqual(len(calls), 1)

    def test_transport_error_propagates_without_walking(self):
        calls = []

        def fake_opener(url, timeout):
            calls.append(url)
            raise OSError("connection refused")

        with self.assertRaisesRegex(OSError, "refused"):
            ptax_feed.fetch_latest_ptax(
                "2026-12-13", opener=fake_opener)
        self.assertEqual(len(calls), 1)

    def test_all_no_fix_raises_naming_range(self):
        calls = []

        def fake_opener(url, timeout):
            calls.append(url)
            return '{"value": []}'

        with self.assertRaisesRegex(
                ptax_feed.NoFix,
                r"2026-12-06\.\.2026-12-13") as caught:
            ptax_feed.fetch_latest_ptax(
                "2026-12-13", opener=fake_opener)
        self.assertIn("8 days tried", str(caught.exception))
        self.assertEqual(len(calls), 8)

    def test_fix_exactly_max_age_back_is_found(self):
        def fake_opener(url, timeout):
            if "12-06-2026" in url:
                return ptax_body(datetime.date(2026, 12, 6))
            return '{"value": []}'

        fix = ptax_feed.fetch_latest_ptax(
            "2026-12-13", opener=fake_opener)
        self.assertEqual(fix["ptax_date"], "2026-12-06")


DESIGN_FIX = {"ptax_buy_usd_brl_micro": 5_679_660,
              "ptax_sell_usd_brl_micro": 5_680_340,
              "ptax_date": "2026-12-11"}


class CollectBrlInputsTest(unittest.TestCase):
    def test_helper_feeds_build_round_at_design_rates(self):
        asked = []

        def fake_ptax(today):
            asked.append(today)
            return dict(DESIGN_FIX)

        kwargs, spot, errors, halts = attest.collect_brl_inputs(
            today=datetime.date(2026, 12, 13),
            spot_fetcher=lambda: (
                {"mercado_bitcoin": 511000.0,
                 "binance": 511200.0,
                 "okx": 511400.0}, {}),
            ptax_fetcher=fake_ptax)
        self.assertEqual(halts, [])
        self.assertEqual(errors, {})
        self.assertEqual(asked, [datetime.date(2026, 12, 13)])
        self.assertEqual(spot["binance"], 511200.0)

        rnd, round_halts = oracle.build_round(
            btc_usd_twap=90_000.0, twap_start=NOW - 3600,
            twap_end=NOW,
            btc_usd_spot_prices={"coinbase": 90_010.0,
                                 "kraken": 89_990.0,
                                 "bitstamp": 90_000.0},
            btc_eur_spot_prices={"coinbase": 83_340.0,
                                 "kraken": 83_330.0,
                                 "bitstamp": 83_333.33},
            eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                            "bitstamp": 1.0801},
            ecb_date="2026-12-10", now=NOW, **kwargs)
        self.assertEqual(round_halts, [])
        leg = rnd["brl_leg"]
        # Hand literals: settlement 90,000 x 5.68 =
        # R$ 511,200 = 51,120,000 centavos; live median
        # of 511,000/511,200/511,400 is R$ 511,200 too.
        self.assertEqual(leg["settlement_btc_brl_cents"],
                         51_120_000)
        self.assertEqual(leg["mint_redeem_btc_brl_cents"],
                         51_120_000)
        self.assertEqual(leg["cross_divergence_bps"], 0.0)
        self.assertEqual(
            leg["sources"],
            {"btc_brl_spot": ["binance",
                              "mercado_bitcoin", "okx"]})

    def test_ptax_failure_is_halt_with_no_kwargs(self):
        def failing_ptax(today):
            raise ptax_feed.NoFix(
                "no PTAX fix in range 2026-12-06..2026-12-13")

        kwargs, spot, errors, halts = attest.collect_brl_inputs(
            today=datetime.date(2026, 12, 13),
            spot_fetcher=lambda: ({"binance": 511200.0},
                                  {"okx": "down"}),
            ptax_fetcher=failing_ptax)
        self.assertIsNone(kwargs)
        self.assertEqual(spot, {"binance": 511200.0})
        self.assertEqual(errors, {"okx": "down"})
        self.assertEqual(len(halts), 1)
        self.assertIn("PTAX fetch failed", halts[0])
        self.assertIn("2026-12-06..2026-12-13", halts[0])

    def test_malformed_fix_is_halt_not_crash(self):
        kwargs, _, _, halts = attest.collect_brl_inputs(
            today=datetime.date(2026, 12, 13),
            spot_fetcher=lambda: ({}, {}),
            ptax_fetcher=lambda today: {"ptax_date": "x"})
        self.assertIsNone(kwargs)
        self.assertIn("PTAX fetch failed", halts[0])

    def test_spot_fetcher_failure_flows_to_round_halt(self):
        def failing_spot():
            raise OSError("all venues unreachable")

        kwargs, spot, errors, halts = attest.collect_brl_inputs(
            today=datetime.date(2026, 12, 11),
            spot_fetcher=failing_spot,
            ptax_fetcher=lambda today: dict(DESIGN_FIX))
        self.assertEqual(halts, [])
        self.assertEqual(spot, {})
        self.assertIn("unreachable",
                      errors["btc_brl_spot"])
        rnd, round_halts = oracle.build_round(
            btc_usd_twap=90_000.0, twap_start=NOW - 3600,
            twap_end=NOW,
            btc_usd_spot_prices={"coinbase": 90_010.0,
                                 "kraken": 89_990.0,
                                 "bitstamp": 90_000.0},
            btc_eur_spot_prices={"coinbase": 83_340.0,
                                 "kraken": 83_330.0,
                                 "bitstamp": 83_333.33},
            eur_usd_prices={"ecb": 1.0855, "kraken": 1.0800,
                            "bitstamp": 1.0801},
            ecb_date="2026-12-10", now=NOW, **kwargs)
        self.assertIsNone(rnd)
        self.assertTrue(
            any("btc_brl spot: 0 sources, need 3" in h
                for h in round_halts), round_halts)


if __name__ == "__main__":
    unittest.main()
